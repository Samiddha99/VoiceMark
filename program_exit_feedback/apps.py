from django.apps import AppConfig

from core.features import Feature


class ProgramExitConfig(AppConfig):
    name = "program_exit_feedback"
    verbose_name = "Program exit feedback"

    feature = Feature(
        key="program_exit_feedback", name="Program Exit Feedback", short="Program exit", icon="graduation-cap",
        url_name="program_exit_feedback:home", order=5,
        filled_by="Final year students", managed_by="HoI and HoD", sign_in="student",
        summary="Before passing out, a batch rates how well the programme built each Program Outcome (PO1 "
                "to PO11).",
        points=["All 11 POs are already written", "PO attainment is worked out for you", "One form for each batch"],
    )

    def ready(self):
        from program_exit_feedback import views  # noqa: F401  registers the pages of this app
