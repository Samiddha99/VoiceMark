"""Alumni feedback on the programme."""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from core.feedback.models import BaseForm, BaseParticipation, BaseResponse
from core.models import User

YEARS = [MinValueValidator(1950), MaxValueValidator(2100)]


class FeedbackForm(BaseForm):
    passed_from = models.PositiveSmallIntegerField("passed out from", null=True, blank=True, validators=YEARS)
    passed_to = models.PositiveSmallIntegerField("passed out up to", null=True, blank=True, validators=YEARS)

    class Meta(BaseForm.Meta):
        verbose_name = "alumni feedback form"

    def audience(self):
        people = User.objects.alumni().filter(institute_id=self.institute_id, is_active=True)
        if self.department_id:
            people = people.filter(department_id=self.department_id)
        if self.passed_from:
            people = people.filter(passing_year__gte=self.passed_from)
        if self.passed_to:
            people = people.filter(passing_year__lte=self.passed_to)
        return people

    @classmethod
    def for_person(cls, person):
        if not person.is_alumni:
            return cls.objects.none()
        year = person.passing_year or 0
        return cls.objects.filter(
            Q(department=None) | Q(department_id=person.department_id), Q(passed_from=None) | Q(passed_from__lte=year),
            Q(passed_to=None) | Q(passed_to__gte=year), institute_id=person.institute_id,
            status=cls.Status.PUBLISHED, removed_at=None)

    @property
    def audience_text(self):
        place = self.department.short if self.department else "All departments"
        first, last = self.passed_from, self.passed_to
        if first and last:
            return f"{place}, passed out {first}" if first == last else f"{place}, passed out {first} to {last}"
        return f"{place}, passed out from {first}" if first else f"{place}, passed out up to {last}" if last else place


class Participation(BaseParticipation):
    pass


class Response(BaseResponse):
    pass
