"""Course exit feedback: how well students reached each Course Outcome of one course."""
from django.db import models

from core.feedback.attainment import AttainmentRules
from core.feedback.models import BaseParticipation, BaseResponse, CourseTime, StudentForm
from core.models import User


class FeedbackForm(AttainmentRules, CourseTime, StudentForm):
    course_name = models.CharField(max_length=150)
    course_code = models.CharField(max_length=30, blank=True)
    faculty = models.ForeignKey(User, models.PROTECT, related_name="coordinated_courses", verbose_name="name of faculty")
    share_with_faculty = models.BooleanField(
        "show the faculty member the result", default=True, help_text="After the form closes. Names of students are never shown to faculty.")

    class Meta(StudentForm.Meta):
        verbose_name = "course exit form"

    def __str__(self):
        return f"{self.heading} {self.academic_year}"

    @property
    def heading(self):
        return f"{self.course_name} ({self.course_code})" if self.course_code else self.course_name


class Participation(BaseParticipation):
    pass


class Response(BaseResponse):
    pass
