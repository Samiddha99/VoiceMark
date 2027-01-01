import datetime

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator

from core.forms import DateInput, StyledMixin
from core.models import academic_year_of
from self_appraisal.models import AppraisalCycle


class CycleForm(StyledMixin, forms.ModelForm):
    START_FROM = [("standard", "The institute's standard format"), ("blank", "A blank form")]
    start_from = forms.ChoiceField(label="Start the form from")
    institutes = forms.ModelMultipleChoiceField(None, label="Institutes", widget=forms.CheckboxSelectMultiple, error_messages={"required": "Choose at least one institute."})

    class Meta:
        model = AppraisalCycle
        fields = ["academic_year", "institutes", "title", "opens_on", "closes_on", "instructions", "allow_late", "share_remarks"]
        widgets = {"opens_on": DateInput(), "closes_on": DateInput(), "instructions": forms.Textarea(attrs={"rows": 4})}
        help_texts = {
            "academic_year": "For example 2026-27.",
            "instructions": "Shown at the top of the form.",
            "allow_late": "Late forms are marked as late.",
        }

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.organization = organization
        self.fields["institutes"].queryset = here = organization.institutes.filter(is_active=True)
        self.fields["institutes"].label_from_instance = lambda i: i.name
        if self.instance.pk:
            del self.fields["start_from"]
        else:
            earlier = [(str(c.pk), f"The {c.academic_year} form ({c.institutes_text})") for c in organization.cycles.prefetch_related("institutes")]
            self.fields["start_from"].choices = self.START_FROM[:1] + earlier + self.START_FROM[1:]
            self.initial.setdefault("academic_year", academic_year_of())
            if len(here) == 1:
                self.initial.setdefault("institutes", here)
            self.initial.setdefault("opens_on", datetime.date.today())
            self.initial.setdefault("closes_on", datetime.date.today() + datetime.timedelta(days=30))

    def clean(self):
        data = super().clean()
        cycle, chosen, year = self.instance, data.get("institutes"), data.get("academic_year")
        if chosen and year and (taken := AppraisalCycle.already_asked(cycle.organization, year, chosen, cycle.pk)):
            names = ", ".join(i.short_name for i in taken)
            self.add_error("institutes", f"{names} already {'has' if len(taken) == 1 else 'have'} an appraisal for {year}.")
        if chosen is not None and cycle.pk:
            started = cycle.institutes.filter(is_active=True, users__submissions__cycle=cycle).exclude(pk__in=chosen).distinct()
            if started:
                self.add_error("institutes", f"Faculty of {', '.join(i.short_name for i in started)} have already started this form, so it stays with them.")
        if data.get("opens_on") and data.get("closes_on") and data["closes_on"] < data["opens_on"]:
            self.add_error("closes_on", "The last date is before the opening date.")
        return data

    def _save_m2m(self):
        """An institute that was removed from the portal keeps its earlier appraisals."""
        hidden = list(self.instance.institutes.filter(is_active=False))
        super()._save_m2m()
        self.instance.institutes.add(*hidden)


class AttachmentForm(forms.Form):
    file = forms.FileField(validators=[FileExtensionValidator(settings.ATTACHMENT_EXTENSIONS)])

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > settings.MAX_ATTACHMENT_MB * 1024 * 1024:
            raise ValidationError(f"The file is larger than {settings.MAX_ATTACHMENT_MB} MB.")
        return upload
