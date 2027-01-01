"""What the Head of Institute (HoI) and heads of department (HoD) may do with feedback forms.

HoI: every form, whoever made it.
HoD: forms of their department, whoever made them. Forms for all departments can be read, and show only the
     responses of their department.
Faculty: the results of every course exit and program exit form of the institute, without names and without changing
     anything (FeedbackSite.open_results). An HoD reads the other departments there.
Administrator, Director and Chairman: read the forms and results of every institute of the organisation, and change nothing.
"""
from collections import Counter
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q


def manager_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.manages_feedback:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def reader_required(view):
    """Pages that only show something. The administrator, the Director and the Chairman may open them too."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (request.user.manages_feedback or request.user.is_admin):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def sees_all(user):
    """Reads every department of a form. An HoD reads the own one."""
    return user.is_hoi or user.is_admin


def forms_for(user, Form):
    forms = Form.objects.select_related("department", "created_by", "updated_by", "institute")
    if user.is_admin:
        return forms.filter(institute__organization_id=user.organization_id, institute__is_active=True, removed_at=None)
    forms = forms.filter(institute_id=user.institute_id)
    if user.is_hoi:
        return forms
    if user.is_hod:
        return forms.filter(Q(department_id=user.department_id) | Q(department=None))
    return forms.none()


def may_edit(user, form):
    return not user.is_admin and form.institute_id == user.institute_id and (
        user.is_hoi or (user.is_hod and form.department_id == user.department_id))


def participations_for(user, form):
    rows = form.participations.filter(user__is_active=True) | form.participations.filter(submitted=True)
    return rows if sees_all(user) else rows.filter(user__department_id=user.department_id)


def readable_responses(user, form, faculty_only=False):
    """(responses, number held back). Small groups of anonymous responses are held back, see settings."""
    responses = list(form.responses.all() if sees_all(user) or faculty_only else form.responses.filter(department_id=user.department_id))
    groups = Counter((r.target, r.department_id) for r in responses if r.is_anonymous)
    small = {key for key, count in groups.items() if count < settings.MIN_ANONYMOUS_RESPONSES}
    shown = [r for r in responses if not (r.is_anonymous and (r.target, r.department_id) in small)]
    return shown, len(responses) - len(shown)
