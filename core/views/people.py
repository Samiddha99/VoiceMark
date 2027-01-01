"""Students and alumni. services/people_access.py says who sees them and who changes them."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.features import feedback_sites
from core.feedback.access import manager_required
from core.forms import AlumniForm, ResetPasswordForm, StudentForm
from core.models import User, clean_mobile
from core.services import people_excel
from core.services.faculty_excel import ImportProblem
from core.services.notify import record
from core.services.people_access import departments_of, institutes_of, keeper_required, keeps_people, people_of, reader_required
from core.views.common import XLSX, paginate, send_file

KINDS = {
    "students": {"role": User.Role.STUDENT, "form": StudentForm, "title": "Students", "one": "student", "many": "students", "icon": "user-graduate"},
    "alumni": {"role": User.Role.ALUMNI, "form": AlumniForm, "title": "Alumni", "one": "alumni member", "many": "alumni", "icon": "user-tie"},
}


def _kind(kind):
    if kind not in KINDS:
        raise Http404
    return KINDS[kind]


def _people(request, kind):
    return people_of(request.user, _kind(kind)["role"])


def _institute(request):
    """The institute new people go to. An administrator chooses it in the address."""
    if not request.user.is_admin:
        return request.user.institute
    choices = list(institutes_of(request.user))
    return choices[0] if len(choices) == 1 else next((i for i in choices if str(i.pk) == request.GET.get("institute")), None)


def _filtered(request, kind):
    people, get = _people(request, kind), request.GET
    if text := get.get("q", "").strip():
        people = people.filter(Q(full_name__icontains=text) | Q(email__icontains=text) | Q(roll_no__icontains=text) | Q(contact_no__icontains=text)
                               | Q(employer__icontains=text))
    if get.get("institute", "").isdigit():
        people = people.filter(institute_id=get["institute"])
    if get.get("department", "").isdigit():
        people = people.filter(department_id=get["department"])
    if get.get("batch"):
        people = people.filter(batch=get["batch"])
    if get.get("passing_year", "").isdigit():
        people = people.filter(passing_year=get["passing_year"])
    if get.get("status") in ("active", "deactivated"):
        people = people.filter(is_active=get["status"] == "active")
    return people.order_by("roll_no", "full_name") if kind == "students" else people.order_by("-passing_year", "full_name")


def _log(request, text, icon, department=None):
    if department is None and request.user.is_hod:
        department = request.user.department
    record(request.user, text, icon, "appraisal" if request.user.is_admin else "feedback", department)


@reader_required
def listing(request, kind):
    spec, everyone, people = _kind(kind), _people(request, kind), _filtered(request, kind)
    values = lambda field: sorted({v for v in everyone.values_list(field, flat=True).order_by().distinct() if v}, reverse=True)
    return render(request, "people/list.html", {
        "kind": kind, "spec": spec, "page": paginate(request, people, 50), "count": people.count(), "everyone": everyone.count(),
        "keeps": keeps_people(request.user), "institutes": institutes_of(request.user) if request.user.is_admin else [],
        "departments": departments_of(request.user) if request.user.is_admin or request.user.is_hoi else [],
        "batches": values("batch"), "years": values("passing_year"),
        "filtering": any(request.GET.get(k) for k in ("q", "institute", "department", "batch", "passing_year", "status")),
    })


@keeper_required
def edit(request, kind, pk=None):
    spec = _kind(kind)
    person = get_object_or_404(_people(request, kind), pk=pk) if pk else None
    where = {"institute": person.institute} if person else {}
    if request.user.is_admin and not person:
        where = {"institutes": institutes_of(request.user), "initial": {"institute": getattr(_institute(request), "pk", None)}}
        if not where["institutes"]:
            messages.info(request, "Add an institute first.")
            return redirect("institute_add")
    form = spec["form"](request.POST or None, instance=person, manager=request.user, **where)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        _log(request, f"{'Updated' if person else 'Added'} {spec['one']} {saved.full_name}", "user-pen" if person else "user-plus", saved.department)
        messages.success(request, f"{saved.full_name} is {'updated' if person else 'added'}.")
        if "another" in request.POST:
            return redirect(f"{reverse('people_add', args=[kind])}?institute={saved.institute_id}")
        return redirect("person", kind, saved.pk)
    known = lambda field: sorted(set(User.objects.filter(institute__in=[person.institute] if person else institutes_of(request.user)).exclude(**{field: ""}).order_by().values_list(field, flat=True)))
    return render(request, "people/form.html", {"kind": kind, "spec": spec, "form": form, "person": person, "programmes": known("programme"),
                                                "batches": known("batch")[::-1]})


@reader_required
def detail(request, kind, pk):
    person, keeps = get_object_or_404(_people(request, kind), pk=pk), keeps_people(request.user)
    asked = answered = 0
    for site in feedback_sites() if keeps else []:
        rows = list(site.Participation.objects.filter(user=person, form__removed_at=None).values_list("submitted", flat=True))
        asked, answered = asked + len(rows), answered + sum(rows)
    return render(request, "people/detail.html", {"kind": kind, "spec": _kind(kind), "person": person, "keeps": keeps, "password_form": ResetPasswordForm(),
                                                  "asked": asked, "answered": answered})


@keeper_required
@require_POST
def reset_password(request, kind, pk):
    person, form = get_object_or_404(_people(request, kind), pk=pk), ResetPasswordForm(request.POST)
    if form.is_valid():
        person.set_password(form.cleaned_data["new_password"])
        person.must_change_password = True
        person.save(update_fields=["password", "must_change_password"])
        _log(request, f"Reset the password of {person.full_name}", "key", person.department)
        messages.success(request, f"The password of {person.full_name} is reset. Give them the new one.")
    else:
        messages.error(request, " ".join(m for errors in form.errors.values() for m in errors))
    return redirect("person", kind, pk)


def _has_answered(person):
    return person.grievances.exists() or any(site.Participation.objects.filter(user=person, submitted=True).exists() for site in feedback_sites())


def _remove(people):
    """Delete people without feedback. Those who have answered are deactivated, so response counts stay right."""
    deleted = kept = 0
    for person in people:
        if _has_answered(person):
            person.is_active = False
            person.save(update_fields=["is_active"])
            kept += 1
        else:
            person.delete()
            deleted += 1
    return deleted, kept


@keeper_required
@require_POST
@transaction.atomic
def bulk(request, kind):
    """Do one thing for everyone ticked in the list, or for everyone the filters show."""
    spec, action = _kind(kind), request.POST.get("action")
    if request.POST.get("everyone") == "1":
        people = _filtered(request, kind)
    else:
        people = _people(request, kind).filter(pk__in=[v for v in request.POST.getlist("person") if v.isdigit()])
    people = list(people)
    back = redirect(f"{reverse('people', args=[kind])}?{request.GET.urlencode()}")
    if request.POST.get("person_page"):
        back = redirect("people", kind)
    if not people:
        messages.info(request, "Tick at least one person first.")
        return back
    names = people[0].full_name if len(people) == 1 else f"{len(people)} {spec['many']}"

    if action == "remove":
        deleted, kept = _remove(people)
        parts = [f"{deleted} removed"] if deleted else []
        if kept:
            parts.append(f"{kept} deactivated instead, because they have already given feedback or submitted a grievance")
        messages.success(request, ", ".join(parts) + ".")
        _log(request, f"Removed {names}", "user-slash")
    elif action in ("activate", "deactivate"):
        User.objects.filter(pk__in=[p.pk for p in people]).update(is_active=action == "activate")
        messages.success(request, f"{names}: {action}d.")
        _log(request, f"{action.title()}d {names}", "user-check" if action == "activate" else "user-slash")
    elif action == "alumni" and kind == "students":
        _to_alumni(request, people)
    return back


def _alumni_mobiles(institutes):
    """Mobile numbers alumni sign in with. Two alumni of one institute cannot share one."""
    return set(User.objects.alumni().filter(institute__in=institutes).exclude(contact_no="").values_list("institute_id", "contact_no"))


def _take_contact(person, text):
    """Put the email or mobile number typed for a student who has none on the record."""
    text = text.strip()
    if "@" in text:
        email = User.objects.normalize_email(text)
        try:
            validate_email(email)
        except ValidationError:
            return
        if not User.objects.filter(email=email).exists():
            person.email = email
    elif len(clean_mobile(text)) == 10:
        person.contact_no = text


def _to_alumni(request, people):
    """Students who passed out. Returns how many were moved."""
    year = request.POST.get("passing_year", "").strip()
    if not year.isdigit() or not 1950 <= int(year) <= 2100:
        messages.error(request, "Write the year of passing with four digits.")
        return 0
    taken = _alumni_mobiles(institutes_of(request.user))
    done, left = [], []
    for person in people:
        if typed := request.POST.get(f"contact_{person.pk}"):
            _take_contact(person, typed)
        mobile = clean_mobile(person.contact_no)
        if (person.institute_id, mobile) in taken:
            mobile = ""
        if not mobile and not person.email:
            left.append(person.full_name)
            continue
        if person.email and person.email in {p.email for p in done}:
            left.append(person.full_name)
            continue
        taken.add((person.institute_id, mobile))
        person.role, person.passing_year, person.contact_no = User.Role.ALUMNI, int(year), mobile
        person.save(update_fields=["role", "passing_year", "contact_no", "email"])
        done.append(person)
    if done:
        for site in feedback_sites():  # alumni cannot answer the forms of students that are still running
            if site.respondent == "student":
                site.Participation.objects.filter(user__in=done, submitted=False, form__status="published", form__closes_on__gte=timezone.localdate()).delete()
        who = f"{done[0].full_name} is" if len(done) == 1 else f"{len(done)} students are"
        messages.success(request, f"{who} now alumni. They sign in under Alumni with their email or mobile number and the same password.")
        _log(request, f"Moved {done[0].full_name if len(done) == 1 else f'{len(done)} students'} to alumni ({year})", "user-tie")
    if left:
        shown = ", ".join(left[:8]) + (f" and {len(left) - 8} more" if len(left) > 8 else "")
        messages.warning(request, f"Not moved, because they have neither an email nor a mobile number of their own: {shown}.")
    return len(done)


NO_BATCH = "none"


@keeper_required
def make_alumni(request):
    """On the Alumni page: choose a batch, tick its students one by one or all, and make them alumni."""
    user = request.user
    institutes = list(institutes_of(user))
    institute = _institute(request)
    students = people_of(user, User.Role.STUDENT).filter(is_active=True, institute=institute) if institute else User.objects.none()
    department = request.GET.get("department", "")
    departments = departments_of(user).filter(institute=institute) if institute and not user.is_hod else []
    if department not in {str(d.pk) for d in departments}:  # left over from another institute
        department = ""
    if department:
        students = students.filter(department_id=department)
    batches = [{"value": row["batch"] or NO_BATCH, "label": row["batch"] or "No batch written", "count": row["count"]}
               for row in students.order_by().values("batch").annotate(count=Count("pk")).order_by("batch")]
    batch = next((b["value"] for b in batches if b["value"] == request.GET.get("batch")), "")
    students = list(students.filter(batch="" if batch == NO_BATCH else batch).order_by("roll_no", "full_name")) if batch else []
    if request.method == "POST":
        ticked = set(request.POST.getlist("person"))
        chosen = [s for s in students if str(s.pk) in ticked]
        if not chosen:
            messages.info(request, "Tick at least one student first.")
        with transaction.atomic():
            moved = _to_alumni(request, chosen) if chosen else 0
        if moved and moved == len(chosen):
            return redirect(f"{reverse('people', args=['alumni'])}?passing_year={request.POST['passing_year'].strip()}" + (f"&institute={institute.pk}" if user.is_admin else ""))
        return redirect(f"{request.path}?{request.GET.urlencode()}")
    taken = _alumni_mobiles([institute]) if students else set()
    for student in students:
        mobile = clean_mobile(student.contact_no)
        student.mobile = mobile if mobile and (student.institute_id, mobile) not in taken else ""
    this_year = timezone.localdate().year
    return render(request, "people/make_alumni.html", {
        "institutes": institutes if user.is_admin and len(institutes) > 1 else [], "institute": institute, "departments": departments, "department": department,
        "batches": batches, "batch": batch, "students": students, "year": int(batch[:2] + batch[5:]) if batch and batch != NO_BATCH else this_year,
        "early": batch not in ("", NO_BATCH) and int(batch[:2] + batch[5:]) > this_year})


@keeper_required
def import_page(request, kind):
    return render(request, "people/import.html", {"institutes": institutes_of(request.user) if request.user.is_admin else [], "institute": _institute(request), "kind": kind, "spec": _kind(kind), "columns": [c[:5] for c in people_excel.KINDS[kind]["columns"]]})


@keeper_required
@require_GET
def import_format(request, kind):
    _kind(kind)
    institute = _institute(request)
    if institute is None:
        return redirect("people_import", kind)
    return send_file(people_excel.build_template(kind, request.user, institute), f"{kind.title()}-upload-format.xlsx", XLSX)


@keeper_required
@require_POST
def import_check(request, kind):
    spec, upload = _kind(kind), request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose the filled Excel file first."}, status=400)
    institute = _institute(request)
    if institute is None:
        return JsonResponse({"error": "Choose the institute first."}, status=400)
    save = request.POST.get("save") == "1"
    try:
        result = people_excel.run_import(kind, request.user, upload, request.POST.get("update") == "1", save, request.POST.get("password", ""), institute)
    except ImportProblem as problem:
        return JsonResponse({"error": str(problem)}, status=400)
    if save:
        counts = result["counts"]
        text = f"{counts['new']} added" + (f", {counts['update']} updated" if counts["update"] else "")
        _log(request, f"Excel upload of {spec['many']}: {text}", "file-excel")
        messages.success(request, f"Excel upload finished: {text}.")
        result["next"] = reverse("people", args=[kind])
    return JsonResponse(result)


@keeper_required
@require_GET
def export(request, kind):
    return send_file(people_excel.export(kind, _filtered(request, kind)), f"{kind.title()}-list.xlsx", XLSX)


@manager_required
def activity(request):
    rows = request.user.institute.activity.filter(area="feedback").select_related("department")
    if request.user.is_hod:
        rows = rows.filter(Q(department=None) | Q(department_id=request.user.department_id))
    return render(request, "faculty/activity.html", {"page": paginate(request, rows, 40), "feedback": True})
