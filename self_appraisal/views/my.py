"""A faculty member's own self-appraisal forms."""
import json

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import schema as sc
from core.models import User
from core.services.access import employee_required
from core.services.notify import admins_of, notify
from self_appraisal.forms import AttachmentForm
from self_appraisal.models import Attachment, Submission

CLOSED = "This form can no longer be changed. Reload the page to see its present state."


def _cycle(request, pk):
    return get_object_or_404(request.user.organization.cycles.for_person(request.user).exclude(status="draft").select_related("organization"), pk=pk)


def _editable(request, pk):
    """The person's form for a year, created on first save, or None when it cannot be edited."""
    cycle = _cycle(request, pk)
    form = Submission.objects.select_for_update().filter(cycle=cycle, user=request.user).first()
    if form is None:
        if not cycle.is_open or not request.user.fills_appraisal or not cycle.reaches(request.user):
            return None
        form, _ = Submission.objects.get_or_create(cycle=cycle, user=request.user)
    form.cycle = cycle
    return form if form.can_edit else None


def _body(request):
    try:
        body = json.loads(request.body)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


@employee_required
def history(request):
    forms = {s.cycle_id: s for s in request.user.submissions.select_related("cycle", "user").prefetch_related("reviews")}
    rows = [{"cycle": c, "form": forms.get(c.pk)} for c in request.user.organization.cycles.for_person(request.user).exclude(status="draft")
            if c.pk in forms or request.user.fills_appraisal]
    return render(request, "self_appraisal/my/history.html", {"rows": rows})


@employee_required
def fill(request, pk):
    cycle = _cycle(request, pk)
    form = Submission.objects.filter(cycle=cycle, user=request.user).prefetch_related("attachments").first()
    if form and not form.can_edit:
        if form.is_viewable:
            return redirect(form)
        messages.info(request, f"The {cycle.academic_year} form was not submitted in time and is now closed.")
        return redirect("my_forms")
    if not form and not (cycle.is_open and request.user.fills_appraisal):
        if cycle.is_scheduled:
            messages.info(request, f"The {cycle.academic_year} form opens on {cycle.opens_on:%d %b %Y}.")
        else:
            messages.info(request, f"The {cycle.academic_year} form is not open.")
        return redirect("my_forms")
    return render(request, "self_appraisal/my/fill.html", {
        "cycle": cycle, "submission": form, "profile": request.user.profile_snapshot(),
        "data": {
            "schema": cycle.schema, "answers": form.answers if form else {},
            "files": [a.as_dict() for a in form.attachments.all()] if form else [],
            "saveUrl": reverse("my_save", args=[pk]), "submitUrl": reverse("my_submit", args=[pk]),
            "uploadUrl": reverse("my_upload", args=[pk]), "deleteUrl": reverse("my_file_delete", args=[0]),
            "extensions": settings.ATTACHMENT_EXTENSIONS, "maxMb": settings.MAX_ATTACHMENT_MB,
        },
    })


@employee_required
@require_POST
@transaction.atomic
def save(request, pk):
    form = _editable(request, pk)
    if form is None:
        return JsonResponse({"error": CLOSED}, status=409)
    form.answers, errors = sc.clean_answers(form.cycle.schema, _body(request).get("answers"))
    form.completion = sc.completion(form.cycle.schema, form.answers)
    form.saved_at = timezone.now()
    form.save(update_fields=["answers", "completion", "saved_at"])
    return JsonResponse({"savedAt": f"{timezone.localtime(form.saved_at):%I:%M %p}".lstrip("0"),
                         "completion": form.completion, "errors": errors})


@employee_required
@require_POST
@transaction.atomic
def submit(request, pk):
    form = _editable(request, pk)
    if form is None:
        return JsonResponse({"error": CLOSED}, status=409)
    cycle, body = form.cycle, _body(request)
    answers, errors = sc.clean_answers(cycle.schema, body.get("answers"))
    errors = {**sc.missing_required(cycle.schema, answers), **errors}
    if errors:
        return JsonResponse({"error": "Some answers need your attention.", "errors": errors}, status=422)
    if body.get("declaration") is not True:
        return JsonResponse({"error": "Tick the declaration before submitting."}, status=422)
    first_time = form.revision == 0
    now = timezone.now()
    form.answers, form.completion = answers, sc.completion(cycle.schema, answers)
    form.schema_snapshot, form.profile_snapshot = cycle.schema, request.user.profile_snapshot()
    form.status, form.submitted_at, form.saved_at = Submission.Status.SUBMITTED, now, now
    form.return_reason, form.revision = "", form.revision + 1
    if first_time:
        form.is_late = cycle.is_past_last_date
    form.save()
    # Tell the administrator and the first person who signs it.
    person, colleagues = request.user, User.objects.filter(is_active=True, organization=request.user.organization)
    first = next((s["key"] for s in form.stage_rows()), "")
    signers = {"hod": colleagues.filter(authority="hod", department_id=person.department_id) if person.department_id else [],
               "hoi": colleagues.filter(authority="hoi", institute_id=person.institute_id)}.get(first, colleagues.filter(role=first))
    notify([*admins_of(cycle.organization), *signers],
           f"{request.user.full_name} {'submitted' if first_time else 'resubmitted'} the {cycle.academic_year} form",
           url=form.get_absolute_url(), icon="inbox", email=False)
    messages.success(request, f"Your {cycle.academic_year} self-appraisal is submitted.")
    return JsonResponse({"next": form.get_absolute_url()})


@employee_required
@require_POST
@transaction.atomic
def recall(request, pk):
    form = get_object_or_404(Submission.objects.select_for_update(), cycle=_cycle(request, pk), user=request.user)
    if form.can_recall:
        form.status = Submission.Status.DRAFT
        form.save(update_fields=["status"])
        messages.success(request, "Your form is open for editing. Submit it again when you finish.")
        return redirect("my_fill", pk)
    messages.error(request, "This form is already under review or the last date has passed, so it cannot be taken back.")
    return redirect(form)


@employee_required
@require_POST
@transaction.atomic
def upload(request, pk):
    form = _editable(request, pk)
    if form is None:
        return JsonResponse({"error": CLOSED}, status=409)
    section = next((s for s in form.cycle.schema["sections"] if s["id"] == request.POST.get("section")), None)
    if not section or not section["attachments"]:
        return JsonResponse({"error": "This section does not take extra sheets."}, status=400)
    if form.attachments.filter(section_id=section["id"]).count() >= settings.MAX_ATTACHMENTS_PER_SECTION:
        return JsonResponse({"error": f"A section can hold up to {settings.MAX_ATTACHMENTS_PER_SECTION} files."}, status=400)
    check = AttachmentForm(request.POST, request.FILES)
    if not check.is_valid():
        return JsonResponse({"error": " ".join(check.errors["file"])}, status=400)
    file = check.cleaned_data["file"]
    item = Attachment.objects.create(submission=form, section_id=section["id"], file=file, name=file.name[-200:], size=file.size)
    return JsonResponse(item.as_dict())


@employee_required
@require_POST
@transaction.atomic
def delete_file(request, pk):
    item = get_object_or_404(Attachment.objects.select_related("submission__cycle"), pk=pk, submission__user=request.user)
    if not item.submission.can_edit:
        return JsonResponse({"error": CLOSED}, status=409)
    storage, name = item.file.storage, item.file.name
    item.delete()
    transaction.on_commit(lambda: storage.delete(name))
    return JsonResponse({"deleted": pk})
