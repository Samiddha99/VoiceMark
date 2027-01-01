from core.feedback.forms import AttainmentMixin, StudentSettingsForm
from program_exit_feedback.models import FeedbackForm


class ProgramExitSettingsForm(AttainmentMixin, StudentSettingsForm):
    class Meta:
        model = FeedbackForm
        fields = StudentSettingsForm.COMMON + StudentSettingsForm.STUDENTS + StudentSettingsForm.RULES + AttainmentMixin.LEVELS
        widgets = StudentSettingsForm.WIDGETS
