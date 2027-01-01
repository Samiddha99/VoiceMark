import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from core.features import FACULTY_READ, all_features, feedback_sites
from core.feedback.access import forms_for
from core.forms import ProfileForm
from core.institute import small_logo
from core.models import Institute, Organization, User


def error_403(request, exception=None):
    return render(request, "errors/error.html", {
        "code": 403, "heading": "You cannot open this page",
        "text": "Your account does not have permission for it."}, status=403)


def error_404(request, exception=None):
    return render(request, "errors/error.html", {
        "code": 404, "heading": "This page was not found",
        "text": "The address may be wrong, or the record was removed."}, status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)


def home(request):
    """The six options, open to everyone. Signed-in people also see what is waiting for them in each."""
    features = [{"feature": f, "waiting": 0, "allowed": _is_for(f, request.user)} for f in all_features()]
    if request.user.is_authenticated:
        waiting = {row["key"]: row["count"] for row in _waiting(request.user)}
        for row in features:
            row["waiting"] = waiting.get(row["feature"].key, 0)
    return render(request, "home.html", {"features": features, "public": True})


def _is_for(feature, user):
    if not user.is_authenticated:
        return True
    if feature.key == "grievance":
        return not user.is_alumni
    if feature.key == "self_appraisal":
        return user.is_admin or user.is_employee
    if user.manages_feedback or user.is_admin:
        return True
    return {"student": user.is_student, "alumni": user.is_alumni}.get(feature.sign_in, False) or (
        user.is_employee and feature.key in FACULTY_READ)


def _waiting(user):
    """How many things each option holds for this person: forms to answer, or self-appraisals to fill in or sign."""
    rows = [{"key": site.key, "count": sum(not r.about.optional and r.form.is_open for r in site.pending(user))}
            for site in feedback_sites() if user.role == site.respondent]
    if user.is_employee or user.is_officer:
        from self_appraisal.services.access import waiting_count
        rows.append({"key": "self_appraisal", "count": waiting_count(user)})
    if not user.is_alumni:
        from grievance.access import waiting_count as grievances
        rows.append({"key": "grievance", "count": grievances(user)})
    return [r for r in rows if r["count"]]


@login_required
def dashboard(request):
    """The page people land on after signing in."""
    user = request.user
    if user.is_admin:
        return redirect("appraisal_home")
    if user.is_employee and not user.manages_feedback:
        return redirect("appraisal_home")
    from grievance.views import panel
    notices = user.notifications.all()[:5]
    if user.manages_feedback:
        rows = []
        for site in feedback_sites():
            forms = [f for f in forms_for(user, site.Form).filter(removed_at=None, status="published") if not f.is_past_last_date]
            site.add_counts(user, forms)
            rows.append({"site": site, "feature": site.feature, "forms": forms})
        people = User.objects.filter(institute=user.institute, is_active=True)
        if user.is_hod:
            people = people.filter(department_id=user.department_id)
        from self_appraisal.services.access import waiting_count
        numbers = {"running": sum(len(r["forms"]) for r in rows), "students": people.filter(role="student").count(), "alumni": people.filter(role="alumni").count(),
                   "faculty": people.filter(role="employee").count()}
        if user.is_hoi:
            numbers["heads"] = people.filter(role="employee", authority="hod").count()
        return render(request, "dashboard/manager.html", {
            "rows": rows, **numbers, "grievances": panel(user), "start": not (numbers["students"] or numbers["alumni"]) or not numbers.get("heads", 1),
            "notices": notices, "appraisals": waiting_count(user),
            "activity": user.institute.activity.filter(area="feedback").filter(
                Q() if user.is_hoi else Q(department=None) | Q(department_id=user.department_id))[:6]})
    pending, past, actions = [], [], []
    for site in feedback_sites():
        pending += [{"site": site, "row": r} for r in site.pending(user)]
        past += [{"site": site, "row": r} for r in site.history(user)]
        asked = site.Participation.objects.filter(user=user, form__share_action=True, form__removed_at=None).values("form")
        actions += list(site.Form.objects.filter(pk__in=asked).exclude(action_taken="")[:3])
    pending.sort(key=lambda p: (p["row"].form.is_scheduled, p["row"].form.closes_on))
    return render(request, "dashboard/respondent.html", {"pending": pending, "past": past[:12], "past_count": len(past), "grievances": panel(user), "actions": actions, "notices": notices,
                                                         "must": sum(not p["row"].about.optional and p["row"].form.is_open for p in pending)})


def paginate(request, items, per_page=25):
    return Paginator(items, per_page).get_page(request.GET.get("page"))


def send_file(content, name, content_type):
    from io import BytesIO
    return FileResponse(BytesIO(content), as_attachment=True, filename=name, content_type=content_type)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Your details are saved.")
            return redirect("profile")
        request.user.refresh_from_db()
    return render(request, "accounts/profile.html", {"form": form, "person": request.user})


@login_required
def notifications(request):
    if request.method == "POST":
        request.user.notifications.filter(is_read=False).update(is_read=True)
        return redirect("notifications")
    return render(request, "accounts/notifications.html", {"page": paginate(request, request.user.notifications.all())})


@login_required
def open_notification(request, pk):
    notice = get_object_or_404(request.user.notifications, pk=pk)
    if not notice.is_read:
        notice.is_read = True
        notice.save(update_fields=["is_read"])
    return redirect(notice.url or "notifications")


def _picture(file):
    if not file:
        raise Http404
    try:
        handle = file.open("rb")
    except FileNotFoundError:
        raise Http404
    response = FileResponse(handle, content_type=mimetypes.guess_type(file.name)[0] or "application/octet-stream")
    response["Cache-Control"] = "private, max-age=300"
    return response


@login_required
def photo(request, pk):
    return _picture(get_object_or_404(User, pk=pk, organization=request.user.organization).photo)


def logo(request, kind, pk):
    """The logo of an institute or an organisation. Open to everyone, because institutes are shown before signing in."""
    owner = get_object_or_404({"institute": Institute, "organization": Organization}[kind], pk=pk)
    try:
        data = small_logo(owner)
    except (OSError, ValueError):  # no logo, or the file is missing or damaged
        raise Http404
    response = HttpResponse(data, content_type="image/png")
    response["Cache-Control"] = "public, max-age=604800"
    return response
