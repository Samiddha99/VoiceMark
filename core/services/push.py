"""Alerts in the browser for every notice, also while the portal is closed (Web Push).

A browser that turned alerts on is a PushSubscription. The portal sends the notice, encrypted for that browser, to the push
service of the browser's maker, and static/js/sw.js shows it there. Without the pywebpush package, or without internet, the
portal works as before: an open page then asks for new notices itself (static/js/alerts.js).
"""
import base64
import binascii
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.db import connection
from django.urls import reverse

from core.models import PushSubscription

log = logging.getLogger(__name__)

# The portal sends only to the push services of the browsers, whatever address a page gives.
SERVICES = ("fcm.googleapis.com", "jmt17.google.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
KEEP_SECONDS = 24 * 60 * 60  # how long a push service holds an alert for a computer that is off
TIMEOUT = 10
MAX_BROWSERS = 10            # of one person


def _encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _decode(text):
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


@lru_cache(maxsize=1)
def keys():
    """(private, public) key of this portal, made once and kept beside manage.py. ("", "") when push cannot be used."""
    try:
        import pywebpush  # noqa: F401
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        log.warning("Browser alerts come only while the portal is open. For the rest run: pip install -r requirements.txt")
        return "", ""
    private = settings.PUSH_PRIVATE_KEY
    if not private:
        path = settings.PUSH_KEY_FILE
        if not path.exists():
            number = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
            try:
                with path.open("x", encoding="utf-8") as file:
                    file.write(_encode(number.to_bytes(32, "big")))
            except FileExistsError:
                pass  # another process was first, and its key counts
        private = path.read_text(encoding="utf-8").strip()
    key = ec.derive_private_key(int.from_bytes(_decode(private), "big"), ec.SECP256R1())
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return private, _encode(point)


def public_key():
    return keys()[1]


def clean(data):
    """(endpoint, p256dh, auth) of what a browser sent, or None when it is not a subscription of a known push service."""
    try:
        endpoint, p256dh, auth = data["endpoint"], data["keys"]["p256dh"], data["keys"]["auth"]
        parts = urlsplit(endpoint)
        host = parts.hostname or ""
        known = any(host.endswith(s) if s.startswith(".") else host == s for s in SERVICES)
        if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or not known or len(endpoint) > 1000:
            return None
        point, secret = _decode(p256dh), _decode(auth)
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error):
        return None
    return (endpoint, p256dh, auth) if len(point) == 65 and point[0] == 4 and len(secret) == 16 else None


def subscribe(user, endpoint, p256dh, auth):
    """A browser belongs to the person who turned alerts on last."""
    found, _ = PushSubscription.objects.update_or_create(
        fingerprint=PushSubscription.fingerprint_of(endpoint), defaults={"user": user, "endpoint": endpoint, "p256dh": p256dh, "auth": auth})
    old = user.push_subscriptions.order_by("-updated_at").values_list("pk", flat=True)[MAX_BROWSERS:]
    PushSubscription.objects.filter(pk__in=list(old)).delete()
    return found


def message_of(notice):
    return {"id": notice.pk, "title": notice.title, "body": notice.body, "url": reverse("open_notification", args=[notice.pk]) if notice.pk else reverse("notifications")}


def deliver(subscription, message):
    """"sent", "gone" when the browser does not want alerts any more, or "failed"."""
    from pywebpush import WebPushException, webpush
    try:
        webpush({"endpoint": subscription.endpoint, "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth}}, json.dumps(message),
                vapid_private_key=keys()[0], vapid_claims={"sub": settings.PUSH_CONTACT}, ttl=KEEP_SECONDS, timeout=TIMEOUT)
        return "sent"
    except WebPushException as error:
        if error.response is not None and error.response.status_code in (404, 410):
            return "gone"
        log.warning("A browser alert was refused: %s", error)
    except Exception as error:  # no internet, or an answer that makes no sense
        log.warning("A browser alert could not be sent: %s", error)
    return "failed"


def _deliver_all(jobs):
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda job: deliver(*job), jobs))
        gone = [job[0].pk for job, result in zip(jobs, results) if result == "gone"]
        if gone:
            PushSubscription.objects.filter(pk__in=gone).delete()
    except Exception:
        log.exception("Could not send the browser alerts")
    finally:
        connection.close()


def send(notices):
    """Show these notices in the browsers of their people. Runs in the background, so nobody waits for it."""
    by_user = {notice.user_id: notice for notice in notices}
    subscriptions = list(PushSubscription.objects.filter(user__in=by_user)) if by_user else []
    if subscriptions and public_key():
        jobs = [(s, message_of(by_user[s.user_id])) for s in subscriptions]
        threading.Thread(target=_deliver_all, args=(jobs,), daemon=True).start()
