from django.apps import AppConfig

from core.features import Feature


class CourseExitConfig(AppConfig):
    name = "course_exit_feedback"
    verbose_name = "Course exit feedback"

    feature = Feature(
        key="course_exit_feedback", name="Course Exit Feedback", short="Course exit", icon="book-open-reader",
        url_name="course_exit_feedback:home", order=4,
        filled_by="Students finishing a course", managed_by="HoI and HoD", sign_in="student",
        summary="At the end of a course, students say how well they reached each Course Outcome (CO).",
        points=["COs of your own syllabus", "CO attainment is worked out for you", "Report ready for the course file"],
    )

    def ready(self):
        from course_exit_feedback import views  # noqa: F401  registers the pages of this app
