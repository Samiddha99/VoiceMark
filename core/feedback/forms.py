import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.forms import DateInput, StyledMixin
from core.models import User, academic_year_of

SEMESTERS = [("", "Choose the semester")] + [(n, f"Semester {n}") for n in range(1, 11)]


class SettingsForm(StyledMixin, forms.ModelForm):
    """Who is asked, when, and how. The questions have their own page."""

    COMMON = ["title", "academic_year", "department", "programme"]
    RULES = ["opens_on", "closes_on", "instructions", "allow_anonymous"]
    WIDGETS = {"opens_on": DateInput(), "closes_on": DateInput(), "instructions": forms.Textarea(attrs={"rows": 3}),
               "programme": forms.TextInput(attrs={"list": "programmes"})}
    REQUIRED = ()

    start_from = forms.ChoiceField(label="Start the questions from")

    def __init__(self, *args, user, site, **kwargs):
        super().__init__(*args, **kwargs)
        self.user, self.site = user, site
        form, new = self.instance, self.instance._state.adding
        form.institute = user.institute
        self.fields["academic_year"].help_text = "For example 2026-27."
        self.fields["instructions"].help_text = "Shown at the top of the form."
        self.fields["programme"].help_text = "Printed on the form, for example B.Tech in Computer Science and Engineering."
        departments = user.institute.departments.all()
        field = self.fields["department"]
        if user.is_hoi:
            field.queryset, field.empty_label = departments, "All departments"
        else:
            field.queryset, field.required, field.empty_label = departments.filter(pk=user.department_id), True, None
            field.help_text = "You handle the forms of your own department."
        field.help_text = field.help_text if not user.is_hoi else ""
        for name in self.REQUIRED:
            self.fields[name].required = True
        if new:
            earlier = [f for f in site.earlier_forms(user)[:30]]
            self.fields["start_from"].choices = [("sample", "The institute's sample form"), ("blank", "A blank form")] + [
                (str(f.pk), f"Copy of: {f}, {f.audience_text}") for f in earlier]
            today = timezone.localdate()
            for name, value in {"title": site.default_title, "academic_year": academic_year_of(), "opens_on": today,
                                "closes_on": today + datetime.timedelta(days=14), "allow_anonymous": site.anonymous_by_default,
                                "department": user.department_id if user.is_hod else None,
                                "programme": next((f.programme for f in earlier if f.programme), "") if user.is_hod else ""}.items():
                self.initial[name] = value
        else:
            del self.fields["start_from"]

    def clean_department(self):
        department = self.cleaned_data.get("department")
        if self.user.is_hod and (department is None or department.pk != self.user.department_id):
            raise ValidationError("Choose your own department.")
        return department

    def clean(self):
        data = super().clean()
        if data.get("opens_on") and data.get("closes_on") and data["closes_on"] < data["opens_on"]:
            self.add_error("closes_on", "The last date is before the opening date.")
        return data

    def rows(self):
        """The fields in the order and width the page shows them."""
        wide = {"title": "col-md-8", "academic_year": "col-md-4", "instructions": "col-12", "start_from": "col-md-6",
                "allow_anonymous": "col-12", "share_with_faculty": "col-12", "outcomes": "col-12", "opens_on": "col-md-3", "closes_on": "col-md-3",
                "batch": "col-md-4", "section": "col-md-4", "semester": "col-md-4", "term": "col-md-4", "course_name": "col-md-6", "course_code": "col-md-3",
                "target_rating": "col-md-3", "level_1": "col-md-3", "level_2": "col-md-3", "level_3": "col-md-3"}
        return [(self[name], wide.get(name, "col-md-6")) for name in self.fields]


class StudentSettingsForm(SettingsForm):
    """The batch decides which students get the form."""

    STUDENTS = ["batch", "section"]
    batch = forms.ChoiceField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        needed, field = self.instance.needs_batch, self.fields["batch"]
        found = set(self.students().exclude(batch="").order_by().values_list("batch", flat=True).distinct())
        field.required = needed
        field.choices = [("", "Choose the batch" if needed else "All batches")] + [(b, b) for b in sorted(found | {self.instance.batch} - {""}, reverse=True)]
        field.help_text = "Only students of this batch get the form." if needed else "Only students of the chosen batch get the form."
        if not found:
            field.help_text = "No students are added yet. Add them with their batch first, then choose it here."
        self.fields["section"].help_text = "Leave empty for all sections."

    def students(self):
        people = User.objects.students().filter(institute=self.user.institute, is_active=True)
        return people.filter(department_id=self.user.department_id) if self.user.is_hod else people

    def clean(self):
        data = super().clean()
        batch, department = data.get("batch"), data.get("department")
        if batch and department and {"batch", "department"} & set(self.changed_data):
            own = self.students().filter(department=department)
            if not own.filter(batch=batch).exists():
                others = sorted(set(own.exclude(batch="").order_by().values_list("batch", flat=True)), reverse=True)
                self.add_error("batch", f"{department.name} has no students of batch {batch}. " + (
                    f"It has {', '.join(others)}." if others else "Add its students first."))
        return data

    def clean_section(self):
        return self.cleaned_data["section"].strip().upper()


class CourseSettingsForm(StudentSettingsForm):
    """For forms about courses, which print the semester."""

    STUDENTS = StudentSettingsForm.STUDENTS + ["semester"]
    REQUIRED = ("semester",)
    semester = forms.TypedChoiceField(label="Semester of the courses", choices=SEMESTERS, coerce=int, empty_value=None,
                                      help_text="Printed on the form. It does not decide who gets it.")


def faculty_choices(institute):
    return User.objects.faculty().filter(institute=institute, is_active=True).select_related("department")


class FacultyField(forms.ModelChoiceField):
    def label_from_instance(self, person):
        return f"{person.full_name} ({person.department.short})" if person.department else person.full_name


class AttainmentMixin:
    """Check the attainment levels of the exit forms."""

    LEVELS = ["target_rating", "level_1", "level_2", "level_3"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["target_rating"].help_text = "A student who rates an outcome this high or higher has reached it."

    def _post_clean(self):
        super()._post_clean()
        if all(name in self.cleaned_data for name in self.LEVELS):
            try:
                self.instance.check_levels()
            except ValidationError as error:
                self.add_error(None, error)
