"""Yearly appraisals: dates, the form editor, publishing, progress, the year report and exports."""
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core import schema as sc
from core.services.access import admin_required
from core.services.notify import notify, record
from core.views.common import XLSX, send_file
from self_appraisal import sample_form
from self_appraisal.forms import CycleForm
from self_appraisal.models import AppraisalCycle, Submission
from self_appraisal.services import excel, pdf, reports


def _cycle(request, pk):
    return get_object_or_404(request.user.organization.cycles.for_person(request.user).select_related("organization"), pk=pk)


def people_rows(cycle, people):
    """Every participant beside their form for this year, if there is one."""
    forms = {s.user_id: s for s in Submission.objects.filter(cycle=cycle, user__in=people)
             .select_related("cycle", "user").prefetch_related("reviews")}
    rows = []
    for person in people:
        form = forms.get(person.pk)
        rows.append({"person": person, "form": form, "status": form.status if form else "none",
                     "stages": form.stage_rows() if form and form.is_viewable else []})
    return rows


def _announcement(cycle):
    """Title, text, address and icon of the notice that a form is there to fill in."""
    when = f"opens on {cycle.opens_on:%d %b %Y}" if cycle.is_scheduled else "is open"
    return (f"Self-appraisal {cycle.academic_year} {when}", f"Fill in and submit your self-appraisal form by {cycle.closes_on:%d %b %Y}.",
            reverse("my_fill", args=[cycle.pk]), "file-signature")


@admin_required
def cycle_list(request):
    cycles = []
    for cycle in request.user.organization.cycles.prefetch_related("institutes"):
        cycles.append((cycle, reports.progress(cycle, list(cycle.participants())) if cycle.status != "draft" else None))
    return render(request, "self_appraisal/appraisals/list.html", {"cycles": cycles})


@admin_required
def cycle_edit(request, pk=None):
    organization = request.user.organization
    if not organization.institutes.filter(is_active=True).exists():
        messages.info(request, "Add an institute first. The form goes to the faculty of the institutes you choose.")
        return redirect("institute_add")
    cycle = _cycle(request, pk) if pk else None
    before = set(cycle.institutes.values_list("pk", flat=True)) if cycle else set()
    form = CycleForm(request.POST or None, instance=cycle, organization=organization)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        if cycle is None:
            source = form.cleaned_data["start_from"]
            saved.created_by, saved.stages = request.user, sample_form.default_stages()
            if source == "standard":
                saved.schema = sample_form.default_schema()
            elif source == "blank":
                saved.schema = sc.blank_schema()
            else:
                earlier = get_object_or_404(organization.cycles, pk=source)
                saved.schema, saved.stages = sc.copy_schema(earlier.schema), sc.copy_schema(earlier.stages)
        saved.save()
        form.save_m2m()
        if saved.is_published and (new := set(saved.institutes.values_list("pk", flat=True)) - before):
            notify(saved.participants().filter(institute__in=new).select_related("organization", "institute"), *_announcement(saved))
        record(request.user, f"{'Changed the settings of' if cycle else 'Created'} the {saved.academic_year} appraisal ({saved.institutes_text})", "calendar")
        messages.success(request, "The settings are saved." if cycle else
                         f"The {saved.academic_year} appraisal is created as a draft. Check the form, then publish it.")
        return redirect("cycle" if cycle else "form_editor", saved.pk)
    return render(request, "self_appraisal/appraisals/edit.html", {"form": form, "cycle": cycle})


@admin_required
def cycle_detail(request, pk):
    cycle = _cycle(request, pk)
    people = list(cycle.participants().select_related("department", "institute"))
    rows = people_rows(cycle, people)
    return render(request, "self_appraisal/appraisals/detail.html", {
        "cycle": cycle, "chosen": cycle.institutes.filter(is_active=True), "rows": rows, "progress": reports.progress(cycle, people),
        "departments": sorted({p.department.name for p in people if p.department}), "institutes": reports.institutes_of(people),
        "sections": len(cycle.schema.get("sections", [])), "questions": sum(1 for _ in sc.iter_fields(cycle.schema)),
        "has_forms": cycle.submissions.exists(),
    })


@admin_required
def form_editor(request, pk):
    cycle = _cycle(request, pk)
    return render(request, "self_appraisal/appraisals/editor.html", {
        "cycle": cycle,
        "data": {
            "schema": cycle.schema, "stages": cycle.stages, "types": sc.FIELD_TYPES, "columnTypes": sc.COLUMN_TYPES,
            "saveUrl": reverse("form_save", args=[pk]), "standard": sample_form.default_schema(),
        },
        "started": cycle.submissions.filter(status__in=["draft", "returned"]).count(),
        "submitted": cycle.submissions.filter(status__in=Submission.VIEWABLE).count(),
    })


@admin_required
@require_POST
def form_save(request, pk):
    cycle = _cycle(request, pk)
    if cycle.status == AppraisalCycle.Status.CLOSED:
        return JsonResponse({"errors": ["This appraisal is closed. Reopen it to change the form."]}, status=400)
    try:
        body = json.loads(request.body)
        schema = sc.clean_schema(body.get("schema"))
    except (ValueError, AttributeError):
        return JsonResponse({"errors": ["The form could not be read. Reload the page and try again."]}, status=400)
    except ValidationError as error:
        return JsonResponse({"errors": error.messages}, status=400)
    cycle.schema, cycle.stages = schema, sample_form.clean_stages(body.get("stages"))
    cycle.save(update_fields=["schema", "stages", "updated_at"])
    record(request.user, f"Edited the {cycle.academic_year} form", "pen-ruler")
    return JsonResponse({"schema": cycle.schema, "stages": cycle.stages})


@login_required
@require_GET
def blank_form(request, pk):
    cycle = _cycle(request, pk)
    if cycle.status == "draft" and not request.user.is_admin:
        raise PermissionDenied
    wanted = request.GET.get("institute", "")
    institute = request.user.institute or cycle.institutes.filter(is_active=True, **({"pk": wanted} if wanted.isdigit() else {})).first()
    return send_file(pdf.blank_pdf(cycle, institute or request.user.organization), f"Self-Appraisal-Form-{cycle.academic_year}.pdf", "application/pdf")


@admin_required
@require_POST
def change_state(request, pk):
    cycle, action = _cycle(request, pk), request.POST.get("action")
    Status = AppraisalCycle.Status
    if action == "publish" and cycle.status == Status.DRAFT or action == "reopen" and cycle.status == Status.CLOSED:
        try:
            sc.clean_schema(cycle.schema)
        except ValidationError as error:
            messages.error(request, "The form is not ready. " + " ".join(error.messages))
            return redirect("form_editor", pk)
        if cycle.is_past_last_date and not cycle.allow_late:
            messages.error(request, "The last date has already passed. Choose a new last date first.")
            return redirect("cycle_edit", pk)
        cycle.status = Status.PUBLISHED
        cycle.published_at = cycle.published_at or timezone.now()
        cycle.save(update_fields=["status", "published_at", "updated_at"])
        told = notify(cycle.participants().select_related("organization", "institute"), *_announcement(cycle))
        record(request.user, f"{'Published' if action == 'publish' else 'Reopened'} the {cycle.academic_year} appraisal", "bullhorn")
        messages.success(request, f"The {cycle.academic_year} appraisal is published. {told} faculty are notified.")
    elif action == "close" and cycle.status == Status.PUBLISHED:
        cycle.status = Status.CLOSED
        cycle.save(update_fields=["status", "updated_at"])
        record(request.user, f"Closed the {cycle.academic_year} appraisal", "lock")
        messages.success(request, f"The {cycle.academic_year} appraisal is closed. Nobody can submit or edit forms now.")
    return redirect("cycle", pk)


@admin_required
@require_POST
def remind(request, pk):
    cycle = _cycle(request, pk)
    if not cycle.is_open:
        messages.error(request, "Reminders can be sent only while the appraisal is open.")
        return redirect("cycle", pk)
    done = cycle.submissions.filter(status__in=Submission.VIEWABLE).values("user_id")
    people = cycle.participants().exclude(pk__in=done).select_related("organization", "institute")
    only = request.POST.get("person", "")
    if only.isdigit():
        people = people.filter(pk=only)
    if cycle.is_past_last_date:
        text = f"The last date was {cycle.closes_on:%d %b %Y}. Your form is still pending, so please submit it now."
    else:
        text = f"Your form is still pending. The last date is {cycle.closes_on:%d %b %Y}."
    told = notify(people, f"Reminder: self-appraisal {cycle.academic_year}", text, reverse("my_fill", args=[pk]), "bell")
    if told:
        record(request.user, f"Sent a {cycle.academic_year} reminder to {told} faculty", "bell")
        messages.success(request, f"Reminder sent to {told} faculty.")
    else:
        messages.info(request, "Everyone has already submitted.")
    return redirect("cycle", pk)


@admin_required
@require_POST
def cycle_delete(request, pk):
    cycle = _cycle(request, pk)
    if cycle.submissions.exists():
        messages.error(request, "This appraisal has forms from faculty, so it cannot be deleted. Close it instead.")
        return redirect("cycle", pk)
    cycle.delete()
    record(request.user, f"Deleted the {cycle.academic_year} appraisal", "trash")
    messages.success(request, f"The {cycle.academic_year} appraisal is deleted.")
    return redirect("cycles")


def _reader(request, pk):
    """The year report is open to the administrator and to reviewers, each within their own reach."""
    cycle = _cycle(request, pk)
    if not (request.user.is_admin or request.user.is_reviewer) or (cycle.status == "draft" and not request.user.is_admin):
        raise PermissionDenied
    return cycle, list(reports.scope_people(request.user, cycle))


@login_required
def report(request, pk):
    cycle, people = _reader(request, pk)
    data = reports.whole_year(cycle, people)
    data["answersUrl"] = reverse("cycle_answers", args=[pk])
    return render(request, "self_appraisal/appraisals/report.html", {
        "cycle": cycle, "data": data, "progress": reports.progress(cycle, people),
        "cycles": request.user.organization.cycles.for_person(request.user).exclude(status="draft").prefetch_related("institutes"),
    })


@login_required
@require_GET
def answers(request, pk):
    """Everyone's answer to one question, for reading side by side."""
    cycle, people = _reader(request, pk)
    wanted = request.GET.get("question", "")
    forms = Submission.objects.filter(cycle=cycle, user__in=people, status__in=Submission.VIEWABLE)
    result = {}
    for form in forms:
        field = next((f for _, f in sc.iter_fields(form.schema_snapshot) if f["id"] == wanted), None)
        if field and (text := sc.as_text(field, form.answers.get(wanted))):
            result[form.user_id] = text
    return JsonResponse({"answers": result})


@login_required
@require_GET
def export_excel(request, pk):
    cycle, people = _reader(request, pk)
    forms = Submission.objects.filter(cycle=cycle, user__in=people).select_related(
        "cycle", "user", "user__department", "user__institute").prefetch_related("reviews")
    return send_file(excel.build(cycle, people, forms), f"Self-Appraisal-{cycle.academic_year}.xlsx", XLSX)


@login_required
@require_GET
def export_pdfs(request, pk):
    cycle, people = _reader(request, pk)
    forms = list(Submission.objects.filter(cycle=cycle, user__in=people, status__in=Submission.VIEWABLE).select_related(
        "cycle__organization", "user__institute", "user__department").prefetch_related("reviews", "attachments").order_by("user__full_name"))
    if not forms:
        messages.info(request, "No form has been submitted yet, so there is nothing to export.")
        return redirect("cycle_report", pk)
    return send_file(pdf.zip_of(forms), f"Self-Appraisal-{cycle.academic_year}-PDF.zip", "application/zip")
