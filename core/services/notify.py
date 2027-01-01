"""In-app notices with their browser alerts, optional email copies, and the activity record."""
import logging
import threading

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction

from core.models import ActivityLog, Notification, User
from core.services import push

log = logging.getLogger(__name__)


def _send(messages):
    try:
        with get_connection() as connection:
            for message in messages:
                try:
                    message.connection = connection
                    message.send()
                except Exception:
                    log.exception("Could not send email to %s", message.to)
    except Exception:
        log.exception("Could not connect to the email server")


def notify(users, title, body="", url="", icon="bell", email=True):
    """Tell people something happened. Email is sent in the background and only if a mail server is set."""
    users = [u for u in users if u.is_active]
    notices = Notification.objects.bulk_create(
        [Notification(user=u, title=title[:160], body=body[:400], url=url, icon=icon) for u in users]
    )
    transaction.on_commit(lambda: push.send(notices))
    if email and settings.EMAIL_HOST and users:
        link = f"\n\nOpen the portal: {settings.SITE_URL}{url}" if url else ""
        messages = [
            EmailMessage(title, f"Dear {u.full_name},\n\n{body}{link}\n\n{u.belongs_to.name}", to=[u.email])
            for u in users if u.email
        ]
        transaction.on_commit(lambda: threading.Thread(target=_send, args=(messages,), daemon=True).start())
    return len(users)


def admins_of(organization):
    return User.objects.filter(organization=organization, role=User.Role.ADMIN, is_active=True).select_related("organization")


def record(actor, text, icon="circle-info", area="appraisal", department=None):
    ActivityLog.objects.create(
        organization=actor.organization, institute=actor.institute, actor=actor, actor_name=actor.full_name, text=text[:400], icon=icon,
        area=area, department=department,
    )
