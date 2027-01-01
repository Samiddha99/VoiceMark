from core.feedback.forms import SettingsForm
from alumni_feedback.models import FeedbackForm


class AlumniSettingsForm(SettingsForm):
    class Meta:
        model = FeedbackForm
        fields = SettingsForm.COMMON + ["passed_from", "passed_to"] + SettingsForm.RULES
        widgets = SettingsForm.WIDGETS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["passed_from"].help_text = "First year of passing. Leave empty for everyone."
        self.fields["passed_to"].help_text = "Last year of passing. Leave empty for everyone."

    def clean(self):
        data = super().clean()
        if data.get("passed_from") and data.get("passed_to") and data["passed_to"] < data["passed_from"]:
            self.add_error("passed_to", "This year is before the first one.")
        return data
