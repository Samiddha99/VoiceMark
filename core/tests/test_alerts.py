"""Alerts in the browser: who gets them, when they stop, and that only the chosen browser can read them."""
import base64
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Institute, Notification, Organization, PushSubscription, User
from core.services import push
from core.services.notify import notify

try:
    import http_ece
    import pywebpush
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:
    pywebpush = None

PASSWORD = "Tr1cky-pass"
ADDRESS = "https://fcm.googleapis.com/fcm/send/"


def text(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Inline:
    """Runs the background work at once."""

    def __init__(self, target, args=(), daemon=None):
        self.start = lambda: target(*args)


@skipUnless(pywebpush, "pywebpush is not installed")
class AlertTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        change = override_settings(PUSH_KEY_FILE=Path(folder.name) / "key", PUSH_PRIVATE_KEY="")
        change.enable()
        self.addCleanup(change.disable)
        push.keys.cache_clear()
        self.addCleanup(push.keys.cache_clear)
        place = dict(address="Road", city="Durgapur", state="WB", pincode="713212", phone="9876543210")
        self.org = Institute.objects.create(name="One", organization=Organization.objects.create(name="Trust", **place), **place)
        self.one, self.two = (User.objects.create_user(f"{n}@one.edu", PASSWORD, institute=self.org, full_name=n.title()) for n in ("one", "two"))
        self.secret, self.auth = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef"
        point = self.secret.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.keys = {"p256dh": text(point), "auth": text(self.auth)}

    def turn_on(self, user, endpoint=ADDRESS + "a"):
        self.client.force_login(user)
        return self.client.post(reverse("alerts_on"), {"endpoint": endpoint, "keys": self.keys}, content_type="application/json")

    def tell(self, *users, status=201):
        """Send a notice, and return what reached the push service, which answers with this status."""
        sent = []

        def post(session, url, **given):
            sent.append((url, given))
            return SimpleNamespace(status_code=status, reason="", text="", headers={}, ok=status < 300)
        with patch("requests.post", lambda url, **given: post(None, url, **given)), patch("requests.Session.post", post), patch(
                "core.services.push.threading.Thread", Inline), patch("core.services.push.connection.close"), patch(
                "core.services.push.ThreadPoolExecutor", OneByOne), self.captureOnCommitCallbacks(execute=True):
            notify(users, "Form returned", "Look at part 2", "/dashboard/")
        return sent

    def test_the_notice_reaches_the_browser_and_only_it_can_read_it(self):
        self.assertEqual(self.turn_on(self.one).json(), {"ok": True})
        (url, given), = self.tell(self.one, self.two)
        self.assertEqual(url, ADDRESS + "a")
        self.assertNotIn(b"Form returned", given["data"])
        message = json.loads(http_ece.decrypt(given["data"], private_key=self.secret, auth_secret=self.auth, version="aes128gcm"))
        notice = Notification.objects.get(user=self.one)
        self.assertEqual(message, {"id": notice.pk, "title": "Form returned", "body": "Look at part 2", "url": f"/notifications/{notice.pk}/"})
        self.assertIn(push.public_key(), str(given["headers"]))

    def test_nobody_else_and_nothing_without_a_subscription(self):
        self.turn_on(self.one)
        self.assertEqual(self.tell(self.two), [])
        User.objects.filter(pk=self.one.pk).update(is_active=False)
        self.assertEqual(self.tell(User.objects.get(pk=self.one.pk)), [])

    def test_a_browser_that_is_gone_is_forgotten_and_trouble_is_not(self):
        self.turn_on(self.one)
        self.tell(self.one, status=500)
        self.assertEqual(PushSubscription.objects.count(), 1)
        self.tell(self.one, status=410)
        self.assertEqual(PushSubscription.objects.count(), 0)
        self.assertEqual(Notification.objects.filter(user=self.one).count(), 2)

    def test_it_stops_on_signing_out_and_goes_to_the_next_person(self):
        self.turn_on(self.one)
        self.client.post(reverse("logout"))
        self.assertFalse(PushSubscription.objects.exists())
        self.turn_on(self.one)
        self.turn_on(self.two)  # same browser, the first one never signed out
        self.assertEqual(PushSubscription.objects.get().user, self.two)
        self.client.post(reverse("alerts_off"), {"endpoint": ADDRESS + "a"}, content_type="application/json")
        self.assertFalse(PushSubscription.objects.exists())

    def test_only_known_push_services(self):
        for endpoint in ("http://fcm.googleapis.com/a", "https://127.0.0.1/a", "https://example.com/a", "https://fcm.googleapis.com.evil.com/a", "https://fcm.googleapis.com:8080/a",
                         "https://x@fcm.googleapis.com/a", "", None, 5, "https://[bad"):
            self.assertEqual(self.turn_on(self.one, endpoint).status_code, 400, endpoint)
        for endpoint in ("https://updates.push.services.mozilla.com/wpush/v2/a", "https://wns2-pn1p.notify.windows.com/w/?token=a", "https://web.push.apple.com/a"):
            self.assertEqual(self.turn_on(self.one, endpoint).status_code, 200, endpoint)
        self.keys["auth"] = "short"
        self.assertEqual(self.turn_on(self.one).status_code, 400)
        self.assertEqual(self.client.post(reverse("alerts_on"), "[1]", content_type="application/json").status_code, 400)

    def test_ten_browsers_at_most(self):
        for n in range(12):
            self.turn_on(self.one, ADDRESS + str(n))
        self.assertEqual(self.one.push_subscriptions.count(), push.MAX_BROWSERS)

    def test_open_pages_ask_for_what_is_new(self):
        self.client.force_login(self.one)
        notify([self.one, self.two], "First")
        first = Notification.objects.get(user=self.one)
        notify([self.one], "Second", "Body")
        data = self.client.get(reverse("new_notifications") + f"?after={first.pk}").json()
        self.assertEqual((data["unread"], [n["title"] for n in data["items"]]), (2, ["Second"]))
        for after in ("", "x", "9" * 40):
            self.assertEqual(self.client.get(reverse("new_notifications") + f"?after={after}").json(), {"unread": 2, "items": []})
        self.client.logout()
        self.assertEqual(self.client.get(reverse("new_notifications")).status_code, 302)

    def test_the_key_stays_the_same_and_pages_carry_it(self):
        key = push.public_key()
        push.keys.cache_clear()
        self.assertEqual(push.public_key(), key)
        self.client.force_login(self.one)
        self.assertContains(self.client.get(reverse("notifications")), f'data-key="{key}"')
        reply = self.client.get("/sw.js")
        self.assertEqual((reply.status_code, reply["Content-Type"]), (200, "text/javascript"))

    def test_the_portal_works_without_the_package(self):
        with patch.dict("sys.modules", {"pywebpush": None}):
            push.keys.cache_clear()
            self.assertEqual(push.public_key(), "")
            self.turn_on(self.one)
            self.assertEqual(self.tell(self.one), [])
            self.assertEqual(self.client.post(reverse("alerts_test")).json(), {"sent": False})
            self.assertEqual(self.client.get(reverse("notifications")).status_code, 200)


class OneByOne:
    def __init__(self, max_workers):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    map = staticmethod(map)
