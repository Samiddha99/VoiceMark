"""Who sees and who keeps the students, alumni and faculty.

Administrator, Director, Chairman:  everyone of every institute, and may change them.
Head of Institute:                  everyone of the institute, and may change them.
Head of department:                 everyone of the department, and may change them. Another head is only read.
Faculty:                            everyone of the department, without changing anything.

A faculty member's teaching performance is read by those above and by the person, never by colleagues.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from core.models import Department, User


def keeps_people(user):
    return user.is_admin or user.manages_feedback


def keeper_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not keeps_people(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def reader_required(view):
    """Those who keep the lists, and faculty, who only read them."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (keeps_people(request.user) or request.user.is_employee):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def institutes_of(user):
    everything = user.organization.institutes.filter(is_active=True)
    return everything if user.is_admin else everything.filter(pk=user.institute_id)


def departments_of(user):
    found = Department.objects.filter(institute__in=institutes_of(user)).select_related("institute")
    return found if user.is_admin or user.is_hoi else found.filter(pk=user.department_id)


def people_of(user, role):
    """Everyone with this role whom the person may see."""
    people = User.objects.filter(role=role, institute__in=institutes_of(user)).select_related("department", "institute", "added_by")
    if user.is_admin or user.is_hoi:
        return people
    people = people.filter(Q(department_id=user.department_id) & ~Q(department=None))
    return people if user.is_hod else people.filter(is_active=True)


def may_change_faculty(user, person):
    """Inside people_of. Nobody changes the own record here, that is done under My details."""
    if user.is_admin:
        return True
    if person.pk == user.pk or person.is_hoi:
        return False
    return user.is_hoi or (user.is_hod and person.authority == "" and person.department_id == user.department_id)


def may_see_performance(user, person):
    if person.pk == user.pk or user.is_admin or user.is_hoi:
        return True
    return user.is_hod and person.department_id == user.department_id and not person.is_hoi
