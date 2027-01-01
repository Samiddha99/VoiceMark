from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"
    verbose_name = "Institute and people"

    def ready(self):
        from django.contrib.auth.signals import user_logged_out
        user_logged_out.connect(_forget_browser, dispatch_uid="forget-browser")


def _forget_browser(request, user, **kwargs):
    """No alerts in a browser after signing out of it."""
    from core.models import PushSubscription
    if request is not None and user is not None and (found := request.session.get("push")):
        PushSubscription.objects.filter(pk=found, user=user).delete()
