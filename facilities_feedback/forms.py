from core.feedback.forms import StudentSettingsForm
from facilities_feedback.models import FeedbackForm


class FacilitiesSettingsForm(StudentSettingsForm):
    class Meta:
        model = FeedbackForm
        fields = StudentSettingsForm.COMMON + StudentSettingsForm.STUDENTS + ["term"] + StudentSettingsForm.RULES
        widgets = StudentSettingsForm.WIDGETS
        help_texts = {"term": "Each student's year and semester are printed from the batch and this."}
