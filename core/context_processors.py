from django.conf import settings

from core.features import FACULTY_READ, all_features
from core.services import push


def portal(request):
    from core import tour
    user = getattr(request, "user", None)
    data = {"ALLOW_REGISTRATION": settings.ALLOW_REGISTRATION, "institute": None,
            "platform": settings.PLATFORM_NAME, "tagline": settings.PLATFORM_TAGLINE}
    if user is not None and user.is_authenticated:
        data["org"], data["institute"] = user.belongs_to, user.institute
        data["unread_count"] = user.notifications.filter(is_read=False).count()
        data["latest_notice"] = user.notifications.values_list("pk", flat=True).first() or 0
        data["push_key"] = push.public_key()
        data["feedback_menu"] = feedback_menu(user)
        data["tour_auto"] = user.tour_done != tour.kind_of(user)
        if not user.is_alumni:
            from grievance.access import waiting_count
            data["grievances_waiting"] = waiting_count(user)
    return data


def feedback_menu(user):
    """The feedback apps in this person's side menu."""
    features = [f for f in all_features() if f.key not in ("self_appraisal", "grievance")]
    if user.manages_feedback or user.is_admin:
        return features
    if user.is_student or user.is_alumni:
        return [f for f in features if f.sign_in == user.role]
    if user.is_employee:  # the own courses in teaching feedback, and every course exit and program exit result
        return [f for f in features if f.key in FACULTY_READ]
    return []
