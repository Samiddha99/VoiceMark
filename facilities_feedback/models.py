"""Student feedback on institutional facilities."""
from django.db import models
from django.utils import timezone

from core.feedback.models import BaseParticipation, BaseResponse, StudentForm
from core.models import year_of_study


def running_term():
    """July to December is usually the odd semester. The form asks, because calendars differ."""
    return "odd" if timezone.localdate().month >= 7 else "even"


class FeedbackForm(StudentForm):
    class Term(models.TextChoices):
        ODD = "odd", "Odd semester (1, 3, 5, 7)"
        EVEN = "even", "Even semester (2, 4, 6, 8)"

    needs_batch = False
    term = models.CharField("semester now running", max_length=4, choices=Term, default=running_term)

    class Meta(StudentForm.Meta):
        verbose_name = "facilities feedback form"

    def study(self, batch):
        """(year of study, semester) of a batch at the time of this form."""
        year = year_of_study(self.batch or batch or "", self.academic_year)
        return (year, 2 * year - (self.term == self.Term.ODD)) if year else ("", "")


class Participation(BaseParticipation):
    pass


class Response(BaseResponse):
    pass
