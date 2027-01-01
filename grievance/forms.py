import uuid

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.forms import DateInput, StyledMixin
from core.models import User
from grievance import files
from grievance.categories import CATEGORIES, allowed
from grievance.models import OPEN, Grievance, Level, Priority, Status


class ManyFiles(forms.ClearableFileInput):
    allow_multiple_selected = True


class FilesField(forms.FileField):
    """Several files, each checked."""

    def __init__(self, **kwargs):
        widget = ManyFiles(attrs={"multiple": True, "accept": files.ACCEPT, "data-files": settings.GRIEVANCE_MAX_FILES})
        super().__init__(**{"required": False, "label": "Files", "widget": widget, "help_text": files.limits_text(), **kwargs})

    def clean(self, data, initial=None):
        uploads = [f for f in (data if isinstance(data, (list, tuple)) else [data]) if f]
        if len(uploads) > settings.GRIEVANCE_MAX_FILES:
            raise ValidationError(f"Choose at most {settings.GRIEVANCE_MAX_FILES} files.")
        problems, good = [], []
        for upload in uploads:
            try:
                good.append(files.check(super().clean(upload)))
            except ValidationError as error:
                problems += error.messages
        if problems:
            raise ValidationError(problems)
        return good


class GrievanceForm(StyledMixin, forms.Form):
    level = forms.ChoiceField(choices=Level, error_messages={"required": "Choose Departmental or Institutional."})
    category = forms.ChoiceField(choices=[("", "Choose the category")] + [(c.key, c.label) for c in CATEGORIES], error_messages={"required": "Choose the category."})
    subject = forms.CharField(min_length=5, max_length=150, help_text="One line, such as: No drinking water on the second floor.")
    description = forms.CharField(min_length=20, max_length=8000, widget=forms.Textarea(attrs={"rows": 7}), help_text="What happened, who was involved, and what you have already tried.")
    incident_on = forms.DateField(label="Date of the incident", required=False, widget=DateInput(), help_text="If there is one.")
    place = forms.CharField(label="Place", required=False, max_length=150, help_text="Room, building, hostel or online.")
    expected = forms.CharField(label="What should be done?", required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    concerned = forms.ModelMultipleChoiceField(User.objects.none(), label="Faculty concerned", required=False)
    files = FilesField()
    identity = forms.ChoiceField(choices=[("named", "With my name"), ("anonymous", "Anonymously")],
                                 error_messages={"required": "Choose whether to give your name."})
    contact = forms.CharField(label="Phone or email for this grievance", required=False, max_length=120)
    honest = forms.BooleanField(label="What I have written is true to the best of my knowledge.", error_messages={"required": "Tick this to submit the grievance."})
    form_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, person, **kwargs):
        super().__init__(*args, **kwargs)
        self.person = person
        self.fields["concerned"].queryset = User.objects.faculty().filter(institute=person.institute, is_active=True).exclude(pk=person.pk).select_related("department")
        self.fields["incident_on"].widget.attrs["max"] = timezone.localdate().isoformat()
        self.initial.setdefault("form_key", uuid.uuid4())
        self.initial.setdefault("contact", person.contact_no or person.email or "")

    def clean_incident_on(self):
        value = self.cleaned_data["incident_on"]
        if value and value > timezone.localdate():
            raise ValidationError("This date is in the future.")
        return value

    def clean_concerned(self):
        people = self.cleaned_data["concerned"]
        if len(people) > settings.GRIEVANCE_MAX_CONCERNED:
            raise ValidationError(f"Choose at most {settings.GRIEVANCE_MAX_CONCERNED}.")
        return people

    def clean(self):
        data = super().clean()
        level, category = data.get("level"), data.get("category")
        if level and category and not allowed(category, level):
            self.add_error("category", "This category belongs to the other level.")
        if level == Level.DEPARTMENT and not self.person.department_id:
            self.add_error("level", "Your account has no department. Choose Institutional.")
        data["anonymous"] = data.get("identity") == "anonymous"
        return data


class ReplyForm(StyledMixin, forms.Form):
    remark = forms.CharField(label="Message", max_length=5000, widget=forms.Textarea(attrs={"rows": 4}), error_messages={"required": "Write a message."})
    files = FilesField()


class RateForm(StyledMixin, forms.Form):
    stars = forms.TypedChoiceField(label="How satisfied are you?", coerce=int, empty_value=None, error_messages={"required": "Choose how satisfied you are."},
                                   choices=[("", "Choose one"), (5, "Very satisfied"), (4, "Satisfied"), (3, "Partly satisfied"), (2, "Not really satisfied"), (1, "Not satisfied")])
    comment = forms.CharField(label="Comment", required=False, max_length=1000)


class OfficeForm(StyledMixin, forms.Form):
    """What every action of an office needs: a remark. Files and a new priority are optional."""

    remark = forms.CharField(max_length=5000, widget=forms.Textarea(attrs={"rows": 4}), error_messages={"required": "Write a remark."})
    priority = forms.TypedChoiceField(choices=Priority, coerce=int)
    files = FilesField()
    shared = forms.BooleanField(label="Show this remark and its files to the person who submitted it", required=False)


class StatusForm(OfficeForm):
    status = forms.ChoiceField(error_messages={"required": "Choose the status."})

    def __init__(self, *args, grievance: Grievance, **kwargs):
        super().__init__(*args, **kwargs)
        present = grievance.status
        new = [s for s in (Status.PROCESS, Status.INFO, Status.RESOLVED, Status.CLOSED, Status.REJECTED) if s != present]
        labels = {Status.INFO: "Ask for more information", Status.PROCESS: "Under process" if present in OPEN else "Open again: under process"}
        self.fields["status"].choices = [("", "Choose the new status")] + [(s.value, labels.get(s, s.label)) for s in new] + [(present, f"{grievance.get_status_display()} (no change, remark only)")]
        self.initial.setdefault("priority", grievance.priority)
        self.initial.setdefault("shared", True)


class ForwardForm(OfficeForm):
    to = forms.MultipleChoiceField(error_messages={"required": "Choose where to forward it."})

    def __init__(self, *args, places, grievance, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["to"].choices = places
        self.initial.setdefault("priority", grievance.priority)
