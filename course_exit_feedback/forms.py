import re

from django import forms

from core.feedback.forms import AttainmentMixin, CourseSettingsForm, FacultyField, faculty_choices
from core.models import User
from course_exit_feedback.models import FeedbackForm


class CourseExitSettingsForm(AttainmentMixin, CourseSettingsForm):
    faculty = FacultyField(label="Name of faculty", queryset=User.objects.none(), empty_label="Choose the faculty member")
    outcomes = forms.CharField(
        label="Course Outcomes", required=False, widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Write one outcome on each line. They become CO1, CO2 and so on. You can also write them on the next page.")

    class Meta:
        model = FeedbackForm
        fields = (CourseSettingsForm.COMMON + ["course_name", "course_code", "faculty"] + CourseSettingsForm.STUDENTS
                  + CourseSettingsForm.RULES + ["share_with_faculty"] + AttainmentMixin.LEVELS)
        widgets = CourseSettingsForm.WIDGETS
        labels = {"share_with_faculty": "Show the faculty member the comments of students too"}
        help_texts = {"share_with_faculty": "The comments appear after the last date. All faculty of the institute can read the figures. Names of students are never shown to faculty."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["faculty"].queryset = faculty_choices(self.user.institute)
        if not self.instance._state.adding:
            del self.fields["outcomes"]

    def clean_outcomes(self):
        """One statement for each line, without a "CO1:" the person may have typed."""
        lines = [
            re.sub(r"^\s*(?:CO\s*\d+\s*[:.)-]*|\d+\s*[:.)])\s*", "", line, flags=re.I).strip()[:400]
            for line in self.cleaned_data["outcomes"].splitlines()]
        return [line for line in lines if line][:20]
