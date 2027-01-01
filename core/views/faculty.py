"""The faculty list and the departments. services/people_access.py says who sees and who changes what."""
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, ProtectedError, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.forms import DepartmentForm, FacultyForm, ResetPasswordForm
from core.models import Department, User
from core.services import faculty_excel
from core.services.access import admin_required, institute_required, member_required
from core.services.notify import record
from core.services.pdf import safe_name
from core.services.people_access import (departments_of, institutes_of, keeper_required, keeps_people, may_change_faculty, may_see_performance, people_of,
                                         reader_required)
from core.views.common import XLSX, paginate, send_file


def _people(request):
    """Faculty in this person's reach."""
    return people_of(request.user, User.Role.EMPLOYEE)


def _institutes(request):
    return institutes_of(request.user)


def _to_change(request, pk):
    """Someone this person may change."""
    person = get_object_or_404(_people(request), pk=pk)
    if not may_change_faculty(request.user, person):
        raise PermissionDenied
    return person


def _log(request, text, icon, department=None):
    """The Head of Institute and the administrator each have an activity page. A change goes to the page of its maker."""
    user = request.user
    record(user, text, icon, "appraisal" if user.is_admin else "feedback", department or (user.department if user.is_hod else None))


def _need_institute(request):
    messages.info(request, "Add an institute first. Faculty and departments belong to an institute.")
    return redirect("institute_add")


def _filtered(request):
    people, get = _people(request), request.GET
    if text := get.get("q", "").strip():
        people = people.filter(Q(full_name__icontains=text) | Q(email__icontains=text) | Q(employee_code__icontains=text)
                               | Q(designation__icontains=text) | Q(contact_no__icontains=text))
    if get.get("institute", "").isdigit():
        people = people.filter(institute_id=get["institute"])
    if get.get("department", "").isdigit():
        people = people.filter(department_id=get["department"])
    if get.get("status") in ("active", "deactivated"):
        people = people.filter(is_active=get["status"] == "active")
    if get.get("role") in ("hod", "hoi"):
        people = people.filter(authority=get["role"])
    return people


@reader_required
def faculty_list(request):
    user, people, everyone = request.user, _filtered(request), _people(request)
    page, keeps = paginate(request, people), keeps_people(user)
    if keeps:
        from teaching_feedback.performance import averages
        seen = [p for p in page.object_list if may_see_performance(user, p) and p.pk != user.pk]
        found = averages(seen)
        page.object_list = list(page.object_list)
        for person in page.object_list:
            person.average, person.changeable = found.get(person.pk), may_change_faculty(user, person)
    return render(request, "faculty/list.html", {
        "page": page, "count": people.count(), "everyone": everyone.count(), "keeps": keeps,
        "institutes": _institutes(request), "departments": departments_of(user),
        "filtering": any(request.GET.get(k) for k in ("q", "institute", "department", "status", "role")),
    })


@keeper_required
def edit(request, pk=None):
    user, person = request.user, _to_change(request, pk) if pk else None
    own = {"department": user.department} if user.is_hod else {}
    if person:
        form = FacultyForm(request.POST or None, instance=person, institute=person.institute, **own)
    elif user.is_admin:
        choices = _institutes(request)
        if not choices:
            return _need_institute(request)
        chosen = request.GET.get("institute") or (choices[0].pk if len(choices) == 1 else None)
        form = FacultyForm(request.POST or None, institutes=choices, initial={"institute": chosen})
    else:
        form = FacultyForm(request.POST or None, institute=user.institute, **own)
    if request.method == "POST" and form.is_valid():
        if not person:
            form.instance.added_by = user
        saved = form.save()
        _log(request, f"{'Updated' if person else 'Added'} {saved.full_name} ({saved.employee_code})",
             "user-pen" if person else "user-plus", saved.department)
        messages.success(request, f"{saved.full_name} is {'updated' if person else 'added'}.")
        if "another" in request.POST:
            return redirect(f"{reverse('faculty_add')}?institute={saved.institute_id}")
        return redirect("faculty_detail", saved.pk)
    values = lambda name: _people(request).exclude(**{name: ""}).order_by(name).values_list(name, flat=True).distinct()
    return render(request, "faculty/form.html", {
        "form": form, "person": person, "designations": values("designation"), "qualifications": values("qualification"),
    })


def _forms_of(user, person):
    """Self-appraisal forms this person may open. None: the section is left out."""
    if user.is_admin or person.pk == user.pk:
        return person.submissions.select_related("cycle")
    if keeps_people(user) and not person.is_hoi:
        from self_appraisal.services.access import visible_submissions
        return visible_submissions(user).filter(user=person).order_by("-cycle__academic_year")
    return None


@reader_required
def detail(request, pk):
    """Details, and for those who may see it, how the students rated the teaching."""
    user, person = request.user, get_object_or_404(_people(request), pk=pk)
    performance = None
    if may_see_performance(user, person):
        from teaching_feedback.performance import analyse
        performance = analyse(person, user, request.GET.get("year", ""))
    return render(request, "faculty/detail.html", {
        "person": person, "password_form": ResetPasswordForm(), "forms": _forms_of(user, person), "performance": performance,
        "highlights": [("Rated highest", performance["strong"]), ("Rated lowest", performance["weak"])] if performance else [],
        "chart": {"courses": performance["chart"], "sections": performance["sections"], "years": performance["by_year"]} if performance else {}, "own": person.pk == user.pk,
        "changeable": may_change_faculty(user, person), "brief": not keeps_people(user) and person.pk != user.pk, "minimum": settings.MIN_ANONYMOUS_RESPONSES})


@reader_required
@require_GET
def performance_report(request, pk):
    person = get_object_or_404(_people(request), pk=pk)
    if not may_see_performance(request.user, person):
        raise PermissionDenied
    from teaching_feedback.performance import analyse
    from teaching_feedback.performance_pdf import performance_pdf
    data = analyse(person, request.user, request.GET.get("year", ""))
    return send_file(performance_pdf(person, data), safe_name("Performance", person.full_name, data["year"]) + ".pdf", "application/pdf")


@keeper_required
@require_POST
def reset_password(request, pk):
    person = _to_change(request, pk)
    form = ResetPasswordForm(request.POST)
    if form.is_valid():
        person.set_password(form.cleaned_data["new_password"])
        person.must_change_password = True
        person.save(update_fields=["password", "must_change_password"])
        _log(request, f"Reset the password of {person.full_name}", "key", person.department)
        messages.success(request, f"The password of {person.full_name} is reset. Give them the new one.")
    else:
        messages.error(request, " ".join(m for errors in form.errors.values() for m in errors))
    return redirect("faculty_detail", pk)


@keeper_required
@require_POST
def toggle_active(request, pk):
    person = _to_change(request, pk)
    person.is_active = not person.is_active
    person.save(update_fields=["is_active"])
    word = "activated" if person.is_active else "deactivated"
    _log(request, f"{word.title()} {person.full_name}", "user-check" if person.is_active else "user-slash", person.department)
    messages.success(request, f"{person.full_name} is {word}.")
    return redirect("faculty_detail", pk)


@keeper_required
@require_POST
def delete(request, pk):
    person = _to_change(request, pk)
    if person.submissions.exists():
        messages.error(request, f"{person.full_name} has appraisal forms, so the record is kept. Deactivate them instead.")
        return redirect("faculty_detail", pk)
    if person.grievances.exists() or person.grievances_about.exists():
        messages.error(request, f"{person.full_name} has submitted a grievance or is named in one, so the record is kept. Deactivate them instead.")
        return redirect("faculty_detail", pk)
    name = person.full_name
    try:
        person.delete()
    except ProtectedError:
        messages.error(request, f"{name} is named in feedback forms, so the record is kept. Deactivate them instead.")
        return redirect("faculty_detail", pk)
    _log(request, f"Deleted {name}", "trash", person.department)
    messages.success(request, f"{name} is deleted.")
    return redirect("faculty")


@keeper_required
def import_page(request):
    institutes = _institutes(request)
    if not institutes:
        return _need_institute(request)
    return render(request, "faculty/import.html", {"columns": faculty_excel.COLUMNS, "institutes": institutes, "department": request.user.department if request.user.is_hod else None})


@keeper_required
@require_GET
def import_format(request):
    institutes = _institutes(request)
    if not institutes:
        return _need_institute(request)
    return send_file(faculty_excel.build_template(institutes, request.user.department if request.user.is_hod else None), "Faculty-upload-format.xlsx", XLSX)


@keeper_required
@require_POST
def import_check(request):
    """Check a filled format. The browser sends the same file again with save=1 to add the faculty."""
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose the filled Excel file first."}, status=400)
    institutes = _institutes(request)
    if not institutes:
        return JsonResponse({"error": "Add an institute first."}, status=400)
    save = request.POST.get("save") == "1"
    try:
        result = faculty_excel.run_import(
            institutes, upload, update_existing=request.POST.get("update") == "1", commit=save, by=request.user)
    except faculty_excel.ImportProblem as problem:
        return JsonResponse({"error": str(problem)}, status=400)
    if save:
        counts = result["counts"]
        parts = [f"{counts['new']} added"] + ([f"{counts['update']} updated"] if counts["update"] else [])
        _log(request, f"Excel upload of faculty: {', '.join(parts)}", "file-excel")
        messages.success(request, f"Excel upload finished: {', '.join(parts)}.")
        result["next"] = reverse("faculty")
    return JsonResponse(result)


@keeper_required
@require_GET
def export(request):
    return send_file(faculty_excel.export_faculty(_filtered(request)), "Faculty-list.xlsx", XLSX)


def _department_rows(choices, chosen):
    """(department, its heads) of one institute or of all of them."""
    rows = Department.objects.filter(institute__in=[chosen] if chosen else choices).select_related("institute").annotate(
        people=Count("members", filter=Q(members__is_active=True, members__role="employee")), linked=Count("members")).order_by("institute__name", "name")
    heads = {}
    for head in User.objects.filter(role="employee", department__in=rows, authority="hod", is_active=True):
        heads.setdefault(head.department_id, []).append(head)
    return [(d, heads.get(d.pk, [])) for d in rows]


@member_required
def departments(request):
    """The administrator keeps the departments of every institute, the Head of Institute those of the own one.

    Everyone else reads the list. All but the administrator see the own institute first.
    """
    user, asked = request.user, request.GET.get("institute")
    choices = list(user.organization.institutes.filter(is_active=True))
    chosen = next((i for i in choices if str(i.pk) == asked), None)
    if not choices:
        return _need_institute(request)
    if asked is None and not user.is_admin:
        chosen = user.institute
    context = {"chosen": chosen, "institutes": choices, "kept": [i.pk for i in choices if user.is_admin or (user.is_hoi and i == user.institute)]}
    if not context["kept"]:
        if request.method == "POST":
            raise PermissionDenied
        return render(request, "faculty/departments.html", {"rows": _department_rows(choices, chosen), **context})
    everything = Department.objects.filter(institute__in=context["kept"])
    editing = request.POST.get("id") or request.GET.get("edit")
    department = get_object_or_404(everything, pk=editing) if editing and editing.isdigit() else None
    only = choices[0] if len(choices) == 1 else None
    form = DepartmentForm(request.POST or None, instance=department, institutes=choices, own=None if user.is_admin else user.institute,
                          initial=None if department else {"institute": chosen or only})
    here = reverse("departments") + (f"?institute={chosen.pk if chosen else ''}")
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        where = "" if department else f" to {saved.institute.short_name}"
        _log(request, f"{'Changed' if department else 'Added'} department {saved.name}{where}", "sitemap")
        messages.success(request, f"{saved.name} is saved in {saved.institute.name}.")
        return redirect(here)
    return render(request, "faculty/departments.html", {
        "rows": _department_rows(choices, chosen), "form": form, "department": Department.objects.get(pk=department.pk) if department else None,
        "here": here, **context})


@institute_required
@require_POST
def department_delete(request, pk):
    department = get_object_or_404(Department, pk=pk, institute__in=_institutes(request))
    back = f"{reverse('departments')}?institute={department.institute_id}"
    if department.members.exists():
        messages.error(request, f"{department.name} still has people. Move them to another department first.")
        return redirect(back)
    try:
        department.delete()
    except ProtectedError:
        messages.error(request, f"{department.name} has feedback forms, so it is kept.")
    else:
        _log(request, f"Deleted department {department.name}", "trash")
        messages.success(request, f"{department.name} is deleted.")
    return redirect(back)


@admin_required
def activity(request):
    return render(request, "faculty/activity.html", {"page": paginate(request, request.user.organization.activity.filter(area="appraisal"), 40)})
