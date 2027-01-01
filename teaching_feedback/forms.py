from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from core.feedback.forms import CourseSettingsForm, FacultyField, faculty_choices
from core.forms import StyledMixin
from core.models import User
from teaching_feedback.models import FeedbackForm, TaughtCourse


class TeachingSettingsForm(CourseSettingsForm):
    class Meta:
        model = FeedbackForm
        fields = CourseSettingsForm.COMMON + CourseSettingsForm.STUDENTS + CourseSettingsForm.RULES + ["share_with_faculty"]
        widgets = CourseSettingsForm.WIDGETS
        labels = {"share_with_faculty": "Show each faculty member the full result of their own courses, with the comments"}
        help_texts = {"share_with_faculty": "After the form closes. The averages are always on their own performance page. Names of students are never shown to faculty."}


class CourseForm(StyledMixin, forms.ModelForm):
    faculty = FacultyField(queryset=User.objects.none(), empty_label="Choose the faculty member")

    class Meta:
        model = TaughtCourse
        fields = ["name", "code", "faculty", "optional"]


class CourseRows(BaseInlineFormSet):
    def __init__(self, *args, institute, **kwargs):
        self.people = faculty_choices(institute)
        super().__init__(*args, **kwargs)

    def add_fields(self, form, index):
        super().add_fields(form, index)
        form.fields["faculty"].queryset = self.people

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [f.cleaned_data for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if not rows:
            raise ValidationError("Add at least one course.")
        pairs = [(r["name"].lower(), r["code"].lower(), r["faculty"].pk) for r in rows]
        if len(set(pairs)) != len(pairs):
            raise ValidationError("The same course and faculty member is listed twice.")
        for form in self.deleted_forms:
            course = form.instance
            if course.pk and course.form.responses.filter(target=course.pk).exists():
                raise ValidationError(f"{course.name} already has responses, so it cannot be removed.")


CourseFormSet = inlineformset_factory(FeedbackForm, TaughtCourse, form=CourseForm, formset=CourseRows, extra=0, min_num=0, max_num=30)
