"""Reading, signing, returning and printing a submitted form."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from core import schema as sc
from core.services.access import admin_required, reviewer_required
from core.services.notify import notify, record
from core.views.common import send_file
from self_appraisal.models import Attachment, Review, Submission
from self_appraisal.services import pdf as pdf_service
from self_appraisal.services import reports
from self_appraisal.services.access import can_see_remarks, can_view, signable_stages, visible_submissions
from self_appraisal.views.appraisals import people_rows


def _submission(request, pk):
    submission = get_object_or_404(
        Submission.objects.select_related("cycle__organization", "user__institute", "user__department").prefetch_related("reviews", "attachments"),
        pk=pk, cycle__organization=request.user.organization)
    if not can_view(request.user, submission):
        raise PermissionDenied
    return submission


@login_required
def detail(request, pk):
    submission = _submission(request, pk)
    user, own = request.user, submission.user_id == request.user.pk
    if own and submission.can_edit:
        return redirect("my_fill", submission.cycle_id)
    remarks = can_see_remarks(user, submission)
    neighbours = {}
    if not own:
        order = list(visible_submissions(user).filter(cycle=submission.cycle).order_by("user__full_name", "pk").values_list("pk", flat=True))
        at = order.index(submission.pk)
        neighbours = {"previous": order[at - 1] if at else None, "next": order[at + 1] if at + 1 < len(order) else None,
                      "position": at + 1, "of": len(order)}
    stages = submission.stage_rows()
    signable = signable_stages(user, submission)
    for stage in stages:
        stage["can_sign"] = stage["key"] in signable
        stage["on_paper"] = user.is_admin and stage["key"] != user.signs_as
        if not remarks:  # the faculty member may know a stage is done, but not what was written
            stage["review"] = None
    return render(request, "self_appraisal/submissions/detail.html", {
        "submission": submission, "cycle": submission.cycle, "profile": submission.profile, "own": own,
        "sections": sc.readable(submission.schema, submission.answers, submission.attachments.all()),
        "stages": stages, "remarks": remarks, "neighbours": neighbours, "data": reports.individual(submission, user),
        "today": timezone.localdate(),
        "other_years": Submission.objects.filter(user=submission.user, status__in=Submission.VIEWABLE)
        .exclude(pk=pk).select_related("cycle") if own or user.is_admin or user.is_reviewer else [],
    })


@login_required
@require_GET
def pdf(request, pk):
    submission = _submission(request, pk)
    content = pdf_service.submission_pdf(submission, with_remarks=can_see_remarks(request.user, submission))
    return send_file(content, pdf_service.file_name(submission), "application/pdf")


@login_required
@require_GET
def attachment(request, pk):
    item = get_object_or_404(Attachment.objects.select_related("submission__cycle"), pk=pk,
                             submission__cycle__organization=request.user.organization)
    if not can_view(request.user, item.submission):
        raise PermissionDenied
    try:
        handle = item.file.open("rb")
    except FileNotFoundError:
        raise Http404
    # PDFs and pictures open in the browser, everything else downloads.
    inline = item.name.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
    return FileResponse(handle, as_attachment=not inline, filename=item.name)


@reviewer_required
def review_list(request):
    user = request.user
    cycles = list(user.organization.cycles.for_person(user).exclude(status="draft").prefetch_related("institutes"))
    chosen = request.GET.get("cycle")
    cycle = next((c for c in cycles if str(c.pk) == chosen), cycles[0] if cycles else None)
    rows = people_rows(cycle, list(reports.scope_people(user, cycle))) if cycle else []
    for row in rows:
        mine = next((s for s in row["stages"] if s["key"] == user.signs_as), None)
        row["mine"] = mine
        row["waiting"] = bool(row["status"] == "submitted" and mine and not mine["done"])
    rows.sort(key=lambda r: not r["waiting"])
    return render(request, "self_appraisal/submissions/reviews.html", {
        "cycles": cycles, "cycle": cycle, "rows": rows, "waiting": sum(r["waiting"] for r in rows),
        "departments": sorted({r["person"].department.name for r in rows if r["person"].department}), "institutes": reports.institutes_of([r["person"] for r in rows]),
    })


def _finish(submission, actor):
    submission.status = Submission.Status.COMPLETED
    submission.completed_at = timezone.now()
    submission.save(update_fields=["status", "completed_at"])
    text = "All reviews are complete."
    if submission.cycle.share_remarks:
        text += " You can now read the remarks."
    notify([submission.user], f"Self-appraisal {submission.cycle.academic_year} is completed", text,
           submission.get_absolute_url(), "circle-check")
    record(actor, f"{submission.user.full_name}'s {submission.cycle.academic_year} appraisal is completed", "circle-check")


@login_required
@require_POST
@transaction.atomic
def review(request, pk):
    submission, user = _submission(request, pk), request.user
    stage = request.POST.get("stage")
    if stage not in signable_stages(user, submission):
        raise PermissionDenied
    remark = request.POST.get("remark", "").strip()[:5000]
    name, day = user.full_name, timezone.localdate()
    on_paper = user.is_admin and stage != user.signs_as
    if on_paper:
        name = request.POST.get("signed_name", "").strip()[:150]
        try:
            day = parse_date(request.POST.get("signed_on", "")) or day
        except ValueError:
            pass
        day = min(day, timezone.localdate())
    if not remark or not name:
        messages.error(request, "Write the remark" + (" and the name of the person who gave it." if on_paper else "."))
        return redirect(f"{submission.get_absolute_url()}#remarks")
    Review.objects.update_or_create(submission=submission, stage=stage, defaults={
        "remark": remark, "signed_name": name, "signed_on": day, "recorded_by": user, "on_behalf": on_paper,
        "revision": submission.revision})
    label = next(s["short"] for s in submission.cycle.stages if s["key"] == stage)
    record(user, f"{label} remark recorded for {submission.user.full_name} ({submission.cycle.academic_year})", "signature")
    submission = _submission(request, pk)
    active = [r for r in submission.stage_rows() if r.get("enabled", True)]
    if all(r["done"] for r in active):
        _finish(submission, user)
        messages.success(request, "The remark is saved. All reviews are done, so this appraisal is completed.")
    else:
        messages.success(request, "The remark is saved.")
    return redirect(f"{submission.get_absolute_url()}#remarks")


@login_required
@require_POST
@transaction.atomic
def send_back(request, pk):
    """Return the form to the faculty member. Open to the administrator and to whoever may still sign it."""
    submission = _submission(request, pk)
    if not signable_stages(request.user, submission) and not (
            request.user.is_admin and submission.status == Submission.Status.SUBMITTED):
        raise PermissionDenied
    reason = request.POST.get("reason", "").strip()[:2000]
    if not reason:
        messages.error(request, "Write what needs to be corrected.")
        return redirect(submission)
    if not submission.cycle.is_published:
        messages.error(request, "This appraisal is closed. Reopen it before returning a form.")
        return redirect(submission)
    submission.status, submission.return_reason = Submission.Status.RETURNED, reason
    submission.returned_at = timezone.now()
    submission.save(update_fields=["status", "return_reason", "returned_at"])
    notify([submission.user], f"Self-appraisal {submission.cycle.academic_year} needs correction", reason,
           reverse("my_fill", args=[submission.cycle_id]), "rotate-left")
    record(request.user, f"Returned the {submission.cycle.academic_year} form of {submission.user.full_name} for correction", "rotate-left")
    messages.success(request, f"The form is returned to {submission.user.full_name}.")
    return redirect("cycle", submission.cycle_id) if request.user.is_admin and not request.user.is_officer else redirect("reviews")


@admin_required
@require_POST
def complete(request, pk):
    submission = _submission(request, pk)
    if submission.status == Submission.Status.SUBMITTED:
        _finish(submission, request.user)
        messages.success(request, "This appraisal is marked as completed.")
    return redirect(submission)


@admin_required
@require_POST
def reopen(request, pk):
    submission = _submission(request, pk)
    if submission.status == Submission.Status.COMPLETED:
        submission.status, submission.completed_at = Submission.Status.SUBMITTED, None
        submission.save(update_fields=["status", "completed_at"])
        record(request.user, f"Reopened the review of {submission.user.full_name} ({submission.cycle.academic_year})", "lock-open")
        messages.success(request, "The review is open again. Remarks can be changed.")
    return redirect(submission)
