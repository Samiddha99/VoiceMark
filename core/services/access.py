"""Who may open which kind of page."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def hoi_required(view):
    """The Head of Institute."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_hoi:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def institute_required(view):
    """Those who keep departments: the administrator in every institute, the Head of Institute in the own one."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_admin or request.user.is_hoi):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def member_required(view):
    """Everyone who may read about the organisation: the administrator, faculty of every post, and students."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_admin or request.user.is_employee or request.user.is_student):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def reviewer_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_reviewer:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def employee_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_employee:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper
