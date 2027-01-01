from django.apps import AppConfig

from core.features import Feature


class TeachingFeedbackConfig(AppConfig):
    name = "teaching_feedback"
    verbose_name = "Student feedback on teaching"

    feature = Feature(
        key="teaching_feedback", name="Student Feedback on Teaching", short="Teaching", icon="chalkboard-user",
        url_name="teaching_feedback:home", order=2,
        filled_by="Students of the class", managed_by="HoI and HoD", sign_in="student",
        summary="Students rate how each course of their semester was taught: subject knowledge, delivery, "
                "communication, punctuality, support and laboratory work.",
        points=["One form covers all courses of a semester", "With name or anonymously", "Compare faculty and courses"],
    )

    def ready(self):
        from teaching_feedback import views  # noqa: F401  registers the pages of this app
