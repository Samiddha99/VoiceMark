"""Student feedback on teaching. One form covers every course of a semester, each with its own faculty member."""
from django.db import models

from core.feedback.models import BaseParticipation, BaseResponse, CourseTime, StudentForm
from core.models import User


class FeedbackForm(CourseTime, StudentForm):
    share_with_faculty = models.BooleanField(
        "show each faculty member the result of their own courses", default=False,
        help_text="After the form closes. Names of students are never shown to faculty.")

    class Meta(StudentForm.Meta):
        verbose_name = "teaching feedback form"

    def targets(self):
        if not hasattr(self, "_targets"):
            self._targets = list(self.courses.select_related("faculty")) if self.pk else []
        return self._targets


class TaughtCourse(models.Model):
    form = models.ForeignKey(FeedbackForm, models.CASCADE, related_name="courses")
    name = models.CharField("course name", max_length=150)
    code = models.CharField("course code", max_length=30, blank=True)
    faculty = models.ForeignKey(User, models.PROTECT, related_name="taught_courses")
    optional = models.BooleanField("elective", default=False)

    class Meta:
        ordering = ["id"]
        verbose_name = "course"

    def __str__(self):
        return self.heading

    @property
    def heading(self):
        return f"{self.name} ({self.code})" if self.code else self.name

    @property
    def detail(self):
        return self.faculty.full_name


class Participation(BaseParticipation):
    pass


class Response(BaseResponse):
    pass
