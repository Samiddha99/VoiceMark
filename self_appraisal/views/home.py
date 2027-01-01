from django.apps import apps
from django.shortcuts import render

from core.models import Department, User
from grievance.views import panel
from self_appraisal.models import Submission
from self_appraisal.services import reports
from self_appraisal.services.access import signable_stages, visible_submissions


def home(request):
    """The self-appraisal home page: progress for the administrator, own form and reviews for faculty."""
    user = request.user
    if not user.is_authenticated or not (user.is_admin or user.is_employee):
        return render(request, "feedback/intro.html", {"feature": apps.get_app_config("self_appraisal").feature})
    if user.is_admin:
        return _admin_home(request)
    cycles = [c for c in user.organization.cycles.for_person(user).exclude(status="draft")]
    mine = {s.cycle_id: s for s in user.submissions.select_related("cycle").prefetch_related("reviews")}
    current = None
    if user.fills_appraisal:
        current = next((c for c in cycles if c.is_open or c.is_scheduled), None)
        returned = next((s.cycle for s in mine.values() if s.status == "returned" and s.can_edit), None)
        current = returned or current
    waiting = _waiting(user)
    return render(request, "self_appraisal/home_faculty.html", {
        "current": current, "submission": mine.get(current.pk) if current else None,
        "past": [s for s in mine.values() if s.is_viewable and (not current or s.cycle_id != current.pk)],
        "waiting": waiting[:6], "waiting_count": len(waiting),
        "notices": user.notifications.all()[:5], "grievances": panel(user),
    })


def _waiting(user):
    """Submitted forms without the remark of this person."""
    if not user.is_reviewer:
        return []
    return [s for s in visible_submissions(user).filter(status="submitted").prefetch_related("reviews")
            if user.signs_as in signable_stages(user, s)
            and not any(r["done"] for r in s.stage_rows() if r["key"] == user.signs_as)]


def _admin_home(request):
    organization = request.user.organization
    cycles = organization.cycles.prefetch_related("institutes")
    running = list(cycles.filter(status="published")) or list(cycles.exclude(status="draft")[:1])
    cycle = running[0] if running else cycles.first()
    institutes = organization.institutes.filter(is_active=True)
    faculty = User.objects.faculty().filter(institute__in=institutes, is_active=True)
    departments = Department.objects.filter(institute__in=institutes)
    officers = {role: organization.officer(role) for role in (User.Role.DIRECTOR, User.Role.CHAIRMAN)}
    waiting = _waiting(request.user)  # for the Director and the Chairman
    context = {
        "grievances": panel(request.user), "waiting": waiting[:6], "waiting_count": len(waiting), "cycle": cycle, "faculty_count": faculty.count(), "department_count": departments.count(), "institute_count": institutes.count(),
        "activity": organization.activity.filter(area="appraisal")[:7],
        "without_head": [i for i in institutes if not i.head], "headless": departments.exclude(
            pk__in=faculty.filter(authority="hod").exclude(department=None).values("department")).count(),
        "unasked": [i for i in institutes if not any(i in c.institutes.all() for c in cycles.filter(academic_year=cycle.academic_year))] if cycle else [],
        "steps": [
            ("Register your organisation", True, "organisation"),
            ("Add the Director and the Chairman", all(officers.values()), "organisation"),
            ("Add your institutes, each with its Head of Institute", institutes.exists(), "institute_add"),
            ("Add your faculty", faculty.filter(authority="").exists(), "faculty_import"),
            ("Create this year's appraisal", cycles.exists(), "cycle_add"),
            ("Publish the form", cycles.exclude(status="draft").exists(), "cycles"),
        ],
    }
    context["setup_done"] = all(done for _, done, _ in context["steps"])
    context["running"] = []
    for each in running:
        people = list(each.participants().select_related("department", "institute"))
        context["running"].append({"cycle": each, "progress": reports.progress(each, people), "by_department": reports.department_progress(each, people)})
    if running:
        context["totals"] = {key: sum(row["progress"][key] for row in context["running"]) for key in ("submitted", "completed")}
        context["recent"] = (Submission.objects.filter(cycle__in=running, status__in=Submission.VIEWABLE)
                             .select_related("user", "user__department", "user__institute").order_by("-submitted_at")[:6])
    return render(request, "self_appraisal/home_admin.html", context)
