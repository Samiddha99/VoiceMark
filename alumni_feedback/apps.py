from django.apps import AppConfig

from core.features import Feature


class AlumniFeedbackConfig(AppConfig):
    name = "alumni_feedback"
    verbose_name = "Alumni feedback"

    feature = Feature(
        key="alumni_feedback", name="Alumni Feedback", short="Alumni", icon="user-tie",
        url_name="alumni_feedback:home", order=6,
        filled_by="Alumni", managed_by="HoI and HoD", sign_in="alumni",
        summary="Alumni look back from work or higher studies and rate how the programme prepared them.",
        points=["Sign in with email or mobile", "Present status and organisation kept up to date", "Suggestions for the curriculum"],
    )

    def ready(self):
        from alumni_feedback import views  # noqa: F401  registers the pages of this app
