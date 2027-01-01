from django.apps import AppConfig

from core.features import Feature


class FacilitiesFeedbackConfig(AppConfig):
    name = "facilities_feedback"
    verbose_name = "Student feedback on facilities"

    feature = Feature(
        key="facilities_feedback", name="Student Feedback on Institutional Facilities", short="Facilities", icon="building-columns",
        url_name="facilities_feedback:home", order=3,
        filled_by="Students", managed_by="HoI and HoD", sign_in="student",
        summary="Students rate classrooms, laboratories, library, internet, hostel, transport, canteen, "
                "safety and placement support.",
        points=["For the whole institute or one department", "With name or anonymously", "See which facility needs work first"],
    )

    def ready(self):
        from facilities_feedback import views  # noqa: F401  registers the pages of this app
