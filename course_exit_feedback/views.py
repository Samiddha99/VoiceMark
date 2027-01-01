"""Pages of the course exit app. The common ones are in core/feedback/site.py."""
from django.db.models import Q

from core import schema as sc
from core.feedback.site import FeedbackSite
from course_exit_feedback import models
from course_exit_feedback.forms import CourseExitSettingsForm
from course_exit_feedback.sample_form import PLACEHOLDER, sample_schema


class CourseExitFeedback(FeedbackSite):
    key = "course_exit_feedback"
    models = models
    settings_form = CourseExitSettingsForm
    default_title = "Course Exit Feedback Form"
    sample = sample_schema
    faculty_read = True
    signatures = ("Course Coordinator", "HoD")
    report_signatures = signatures

    def new_schema(self, cleaned):
        return sample_schema(cleaned.get("outcomes"))

    def search(self, text):
        return super().search(text) | Q(course_name__icontains=text) | Q(course_code__icontains=text) | Q(faculty__full_name__icontains=text)

    def problems_before_publishing(self, form):
        left = [row["code"] for _, field in sc.iter_fields(form.schema) if field["type"] == "grid"
                for row in field["rows"] if row["label"].startswith(PLACEHOLDER)]
        return [f"Write the course's own statement for {', '.join(left)}, or remove the rows you do not need."] if left else []

    def rated_person(self, form, target):
        return form.faculty

    def form_details(self, form, target):
        return [("Programme", form.programme), ("Academic Year", form.academic_year), ("Semester", form.semester),
                ("Course Name", form.course_name), ("Course Code", form.course_code), ("Name of Faculty", form.faculty.full_name)]

    def shows_comments(self, user, form):
        """Comments may be about the teacher, so colleagues do not get them."""
        return form.faculty_id == user.pk and form.share_with_faculty


site = CourseExitFeedback()
