"""Alerts in the browser: the service worker, turning alerts on and off, and the question "is there anything new?"."""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.models import PushSubscription
from core.services import push


@require_GET
def service_worker(request):
    """Served from the top of the site, because a service worker looks after its own folder and those below."""
    response = FileResponse((settings.BASE_DIR / "static" / "js" / "sw.js").open("rb"), content_type="text/javascript")
    response["Cache-Control"] = "no-cache"
    return response


def _sent(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@login_required
@require_POST
def subscribe(request):
    found = push.clean(_sent(request))
    if found is None:
        return JsonResponse({"error": "This browser's alert service is not known to the portal."}, status=400)
    request.session["push"] = push.subscribe(request.user, *found).pk
    return JsonResponse({"ok": True})


@login_required
@require_POST
def unsubscribe(request):
    """The address of a subscription is a secret of the browser, so whoever sends it is using that browser."""
    endpoint = _sent(request).get("endpoint")
    if isinstance(endpoint, str):
        PushSubscription.objects.filter(fingerprint=PushSubscription.fingerprint_of(endpoint)).delete()
    request.session.pop("push", None)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def test(request):
    """Send one alert to this browser only."""
    subscription = request.user.push_subscriptions.filter(pk=request.session.get("push")).first()
    result = "failed"
    if subscription and push.public_key():
        result = push.deliver(subscription, {"id": "test", "title": "Alerts are working", "body": "New notifications will appear like this.", "url": "/notifications/"})
        if result == "gone":
            subscription.delete()
    return JsonResponse({"sent": result == "sent"})


@login_required
@require_GET
def new(request):
    """Unread notices after the given one, newest first, for a page that is open."""
    after = request.GET.get("after", "")
    unread = request.user.notifications.filter(is_read=False)
    fresh = unread.filter(pk__gt=int(after)) if after.isdecimal() and len(after) < 19 else unread.none()
    return JsonResponse({"unread": unread.count(), "items": [push.message_of(n) for n in fresh[:10]]})
