"""Program exit feedback: how well a passing-out batch reached each Program Outcome."""
from core.feedback.attainment import AttainmentRules
from core.feedback.models import BaseParticipation, BaseResponse, StudentForm


class FeedbackForm(AttainmentRules, StudentForm):
    class Meta(StudentForm.Meta):
        verbose_name = "program exit form"


class Participation(BaseParticipation):
    pass


class Response(BaseResponse):
    pass
