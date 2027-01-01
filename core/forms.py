import datetime
import hashlib

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import transaction

from core.models import Department, Institute, Organization, User, clean_mobile

MIN_DEFAULT_PASSWORD = 6


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class StyledMixin:
    """Give every widget its Bootstrap class and connect errors for screen readers."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                attrs = self.fields[name].widget.attrs
                attrs["class"] = f"{attrs.get('class', '')} is-invalid"


def check_image(image):
    if image and hasattr(image, "size") and image.size > 2 * 1024 * 1024:
        raise ValidationError("Choose a picture smaller than 2 MB.")
    return image


image_types = FileExtensionValidator(["png", "jpg", "jpeg"], "Choose a PNG or JPG picture.")


def default_password_field(required=True, label="Default password"):
    return forms.CharField(
        label=label, required=required, strip=False, min_length=MIN_DEFAULT_PASSWORD, max_length=128,
        help_text="They must choose their own password at the first sign-in.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )


class PlaceForm(StyledMixin, forms.ModelForm):
    """Name, logo and address, for an organisation or an institute."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["logo"].validators.append(image_types)
        self.fields["website"].assume_scheme = "https"

    def clean_logo(self):
        return check_image(self.cleaned_data.get("logo"))


class OrganizationForm(PlaceForm):
    class Meta:
        model = Organization
        fields = ["name", "address", "city", "state", "pincode", "phone", "email", "website", "logo"]
        widgets = {"logo": forms.FileInput(attrs={"accept": ".png,.jpg,.jpeg"})}
        labels = {"name": "Name of the organisation"}
        help_texts = {"name": "The trust, society, foundation or group that runs the institutes."}


class InstituteForm(PlaceForm):
    class Meta:
        model = Institute
        fields = ["name", "short_name", "kind", "affiliation", "address", "city", "state", "pincode", "phone", "email", "website", "logo"]
        widgets = {"logo": forms.FileInput(attrs={"accept": ".png,.jpg,.jpeg"})}
        labels = {"name": "Name of the institute"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["logo"].required = not self.instance.logo
        self.fields["logo"].help_text = "PNG or JPG. Shown with the name on every page of the institute's people, and on printed forms."

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Institute.objects.exclude(pk=self.instance.pk).filter(name__iexact=name).exists():
            raise ValidationError("An institute with this name is already on the portal.")
        return name

    def clean_short_name(self):
        short = self.cleaned_data["short_name"]
        if short and Institute.objects.exclude(pk=self.instance.pk).filter(short_name__iexact=short).exists():
            raise ValidationError("Another institute already uses this short name.")
        return short


class OfficerForm(StyledMixin, forms.Form):
    """The person who holds a post: Director, Chairman or Head of Institute. Name, contact and sign-in on one form."""

    full_name = forms.CharField(label="Name", max_length=150)
    designation = forms.CharField(max_length=100)
    email = forms.EmailField(help_text="Used to sign in.")
    contact_no = User._meta.get_field("contact_no").formfield(label="Contact no.", required=True)
    password = default_password_field(label="First password")
    replace = forms.BooleanField(label="This is a different person", required=False,
                                 help_text="Tick this when someone new takes the post. The earlier person keeps the forms they signed.")

    def __init__(self, *args, person=None, role, label, authority="", institute=None, initial_designation="", **kwargs):
        self.person, self.role, self.authority, self.label, self.institute = person, role, authority, label, institute
        initial = {"designation": initial_designation or label}
        if person:
            initial = {n: getattr(person, n) for n in ("full_name", "designation", "email", "contact_no")}
        super().__init__(*args, initial=initial, **kwargs)
        if person:
            self.fields["password"].required = False
            self.fields["password"].label = "New password"
            self.fields["password"].help_text = "Leave empty to keep the present one. For a different person it is the first password."
        else:
            del self.fields["replace"]

    @property
    def key(self):
        return self.prefix

    def clean(self):
        data = super().clean()
        email = data["email"] = User.objects.normalize_email(data.get("email"))
        new = not self.person or data.get("replace")
        self.known = None
        other = User.objects.filter(email=email).exclude(pk=self.person.pk if self.person and not new else None).first() if email else None
        if other and new and self.institute and other.institute_id == self.institute.pk and other.is_employee and other != self.person:
            self.known = other  # someone already on the faculty list becomes the Head of Institute
        elif other:
            self.add_error("email", "This is the email of the present person. Give the new person's email." if other == self.person
                           else "This email is already in use.")
        if new and self.person and not self.known and not data.get("password") and "password" not in self.errors:
            self.add_error("password", "Give the new person a first password.")
        return data

    def save(self, organization, institute=None):
        data, person = self.cleaned_data, self.person
        if person and data.get("replace"):
            if institute:
                person.authority = ""  # stays on record as faculty
            else:
                person.is_active = False
            person.save(update_fields=["authority", "is_active"])
            person = None
        person = person or self.known or User(role=self.role, fills_appraisal=False)
        person.organization, person.institute, person.authority = organization, institute, self.authority
        for name in ("full_name", "designation", "email", "contact_no"):
            setattr(person, name, data[name])
        if data.get("password"):
            person.set_password(data["password"])
            person.must_change_password = True
        person.save()
        return person


class RegisterForm(OrganizationForm):
    """The administrator registers the organisation and gets the first account. The Director and the Chairman have forms of their own."""

    full_name = forms.CharField(label="Your name", max_length=150)
    designation = forms.CharField(label="Your designation", max_length=100, help_text="For example Registrar or Office Superintendent.")
    admin_contact = User._meta.get_field("contact_no").formfield(label="Your contact no.", required=True)
    admin_email = forms.EmailField(label="Your email", help_text="You will sign in with this email.")
    password1 = forms.CharField(label="Password", strip=False, help_text="At least 8 characters, not only numbers.",
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repeat password", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    ORGANISATION_FIELDS = OrganizationForm.Meta.fields

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Organization.objects.filter(name__iexact=name).exists():
            raise ValidationError("This organisation is already registered. Ask its administrator for an account.")
        return name

    def clean_admin_email(self):
        email = User.objects.normalize_email(self.cleaned_data["admin_email"])
        if User.objects.filter(email=email).exists():
            raise ValidationError("An account with this email already exists. Sign in instead.")
        return email

    def clean(self):
        data = super().clean()
        first, second = data.get("password1"), data.get("password2")
        if first and second and first != second:
            self.add_error("password2", "The two passwords are not the same.")
        elif first:
            person = User(email=data.get("admin_email", ""), full_name=data.get("full_name", ""))
            try:
                password_validation.validate_password(first, person)
            except ValidationError as error:
                self.add_error("password1", error)
        return data

    def check_officers(self, officers):
        """The administrator, the Director and the Chairman each need their own email. Returns whether everything is valid."""
        ready = all([self.is_valid(), *(o.is_valid() for o in officers)])
        seen = {self.cleaned_data.get("admin_email")}
        for officer in officers:
            email = officer.cleaned_data.get("email")
            if email and email in seen:
                officer.add_error("email", "Each person needs a different email.")
                ready = False
            seen.add(email)
        return ready

    @transaction.atomic
    def save(self, commit=True, officers=()):
        organization = super().save()
        data = self.cleaned_data
        for officer in officers:
            officer.save(organization)
        return User.objects.create_user(
            data["admin_email"], data["password1"], organization=organization, role=User.Role.ADMIN,
            full_name=data["full_name"], designation=data["designation"], contact_no=data["admin_contact"],
            fills_appraisal=False,
        )


class LoginForm(StyledMixin, forms.Form):
    """One sign-in page for everyone. The tab decides what the first box means."""

    KINDS = {
        "admin": ("Email", "email", "The email or password is not correct."),
        "staff": ("Email", "email", "The email or password is not correct."),
        "student": ("University roll no.", "text", "The roll number or password is not correct."),
        "alumni": ("Email or mobile number", "text", "The email, mobile number or password is not correct."),
    }
    identifier = forms.CharField(max_length=254, widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username", "autocapitalize": "none"}))
    password = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
    remember = forms.BooleanField(label="Keep me signed in on this computer", required=False)

    # The Director and the Chairman use the administrator's portal. The Head of Institute and heads of department are faculty.
    ROLES = {"admin": [User.Role.ADMIN, User.Role.DIRECTOR, User.Role.CHAIRMAN], "staff": [User.Role.EMPLOYEE]}
    MAX_TRIES = 5
    LOCK_SECONDS = 15 * 60

    def __init__(self, request=None, *args, kind="staff", **kwargs):
        self.request, self.user, self.kind = request, None, kind if kind in self.KINDS else "staff"
        self.choices = []  # filled only when the roll number and password are right in more than one institute
        super().__init__(*args, **kwargs)
        label, input_type, self.wrong = self.KINDS[self.kind]
        self.fields["identifier"].label = label
        self.fields["identifier"].widget.input_type = input_type

    def accounts(self, text):
        """Active accounts the typed text can mean. Two institutes on one portal may share a roll or mobile number."""
        people = User.objects.filter(is_active=True).exclude(institute__is_active=False)
        if self.kind == "student":
            return people.filter(role=User.Role.STUDENT, roll_no__iexact=text)
        if self.kind == "alumni":
            people = people.filter(role=User.Role.ALUMNI)
            if "@" in text:
                return people.filter(email=User.objects.normalize_email(text))
            mobile = clean_mobile(text)
            return people.filter(contact_no=mobile) if mobile else people.none()
        return people.filter(role__in=self.ROLES[self.kind], email=User.objects.normalize_email(text))

    def other_tab(self, text, password):
        """The right login on the wrong tab. Says which tab to use, only to someone who knows the password."""
        if self.kind == "student":
            passed_out = User.objects.filter(is_active=True, role=User.Role.ALUMNI, roll_no__iexact=text)[:5]
            return "You are on the alumni list now. Choose Alumni above, and sign in with your email or mobile number and the same password." if any(
                person.check_password(password) for person in passed_out) else ""
        if self.kind not in ("admin", "staff"):
            return ""
        kind, tab = ("staff", "Faculty") if self.kind == "admin" else ("admin", "Administrator")
        person = User.objects.filter(is_active=True, role__in=self.ROLES[kind], email=User.objects.normalize_email(text)).first()
        return f"This account signs in under {tab}. Choose {tab} above and try again." if person and person.check_password(password) else ""

    def clean(self):
        data = super().clean()
        text, password = (data.get("identifier") or "").strip(), data.get("password")
        if not text or not password:
            return data
        key = f"login-tries:{self.kind}:{hashlib.sha256(text.lower().encode()).hexdigest()}:{self.request.META.get('REMOTE_ADDR', '')}"
        if cache.get(key, 0) >= self.MAX_TRIES:
            raise ValidationError("Too many wrong attempts. Wait 15 minutes, or ask your institute to reset your password.")
        found = list(self.accounts(text)[:5])
        matching = [person for person in found if person.check_password(password)]
        if not found:
            User().set_password(password)  # take the same time as for a real account
        if not matching:
            if advice := self.other_tab(text, password):
                raise ValidationError(advice)
            cache.add(key, 0, self.LOCK_SECONDS)
            cache.incr(key)
            raise ValidationError(self.wrong)
        cache.delete(key)
        if len(matching) > 1:
            self.choices = matching
        else:
            self.user = matching[0]
        return data


class PasswordChange(StyledMixin, PasswordChangeForm):
    def clean_new_password1(self):
        password = self.cleaned_data.get("new_password1")
        if password and self.user.check_password(password):
            raise ValidationError("Choose a password different from the current one.")
        return password


class PasswordReset(StyledMixin, PasswordResetForm):
    pass


class PasswordSet(StyledMixin, SetPasswordForm):
    pass


class DepartmentSelect(forms.Select):
    """Each option carries its institute, so the browser shows only the departments of the chosen one."""

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if getattr(value, "instance", None):
            option["attrs"]["data-parent"] = value.instance.institute_id
        return option


class FacultyForm(StyledMixin, forms.ModelForm):
    """For a known institute give `institute`. With `institutes` the institute is the first thing to choose.

    `department` is for a head of department, who adds people to the own department only.
    """

    new_department = forms.CharField(label="Full name of the department", max_length=120, required=False,
                                     widget=forms.TextInput(attrs={"placeholder": "Computer Science and Engineering"}))
    new_department_code = forms.CharField(label="Short name", max_length=15, required=False, widget=forms.TextInput(attrs={"placeholder": "CSE"}))
    default_password = default_password_field()

    class Meta:
        model = User
        fields = [
            "full_name", "email", "employee_code", "designation", "department", "date_of_joining", "date_of_birth",
            "contact_no", "qualification", "previous_experience", "fills_appraisal",
        ]
        widgets = {"date_of_joining": DateInput(), "date_of_birth": DateInput(),
                   "department": DepartmentSelect(),
                   "designation": forms.TextInput(attrs={"list": "designations"}),
                   "qualification": forms.TextInput(attrs={"list": "qualifications"})}

    def __init__(self, *args, institute=None, institutes=None, department=None, **kwargs):
        super().__init__(*args, **kwargs)
        only, department = department, self.fields["department"]
        if institutes is not None:
            self.fields["institute"] = forms.ModelChoiceField(institutes, empty_label="Choose an institute", widget=forms.Select(attrs={"class": "form-select"}))
            department.widget.attrs |= {"data-depends": "#id_institute", "data-depends-first": "Choose an institute first"}
            sent = str(self["institute"].value() or "")
            institute = next((i for i in institutes if str(i.pk) == sent), None)
        self.institute = institute
        department.queryset = Department.objects.filter(institute__in=institutes) if institutes is not None else institute.departments.all()
        if institute:
            self.instance.institute, self.instance.organization = institute, institute.organization
        department.empty_label = "Choose a department"
        if only:
            department.queryset, department.empty_label = Department.objects.filter(pk=only.pk), None
            self.initial["department"] = only.pk
            del self.fields["new_department"], self.fields["new_department_code"]
        for name in ("email", "employee_code", "designation", "date_of_joining", "date_of_birth", "contact_no", "qualification"):
            self.fields[name].required = True
        self.fields["previous_experience"].required = False
        if self.instance.pk:
            del self.fields["default_password"]

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data["email"])

    def clean_employee_code(self):
        code = self.cleaned_data["employee_code"].strip()
        if not code or not self.institute:
            return code
        same = User.objects.filter(institute=self.institute, employee_code__iexact=code).exclude(pk=self.instance.pk)
        if same.exists():
            raise ValidationError("This employee code is already in use.")
        return code

    def clean_previous_experience(self):
        return self.cleaned_data.get("previous_experience") or 0

    def clean(self):
        data = super().clean()
        born, joined, today = data.get("date_of_birth"), data.get("date_of_joining"), datetime.date.today()
        if born and born > today:
            self.add_error("date_of_birth", "The date of birth is in the future.")
        elif born and joined and joined < born.replace(year=born.year + 16, day=min(born.day, 28)):
            self.add_error("date_of_joining", "Check the dates: the joining date is less than 16 years after the date of birth.")
        if joined and joined > today + datetime.timedelta(days=366):
            self.add_error("date_of_joining", "The joining date is more than a year away.")
        if not self.institute:
            return data  # the missing institute is already pointed out, and the department depends on it
        name = " ".join((data.get("new_department") or "").split())
        if data.get("new_department_code") and not name:
            self.add_error("new_department", "Write the full name too.")
        if data.get("department") and data["department"].institute_id != self.institute.pk:
            self.add_error("department", f"Choose a department of {self.institute.name}.")
        elif name:
            data["new_department"] = name
            same = self.institute.departments_by_name().get(name.lower(), [])  # the short name of a department means that department
            data["department"] = same[0] if same else None
            if len(same) > 1:
                self.add_error("new_department", f"“{name}” is the short name of {len(same)} departments. Write the full name.")
        elif not data.get("department") and "department" not in self.errors and not self.instance.is_hoi:
            self.add_error("department", "Choose a department, or add a new one.")
        return data

    @transaction.atomic
    def save(self, commit=True, password_hash=None):
        person = super().save(commit=False)
        if not person.department and self.cleaned_data.get("new_department"):
            name = self.cleaned_data["new_department"]
            person.department = (
                self.institute.departments.filter(name__iexact=name).first()
                or Department.objects.create(institute=self.institute, name=name, code=self.cleaned_data.get("new_department_code", ""))
            )
        if not person.pk:
            person.role = User.Role.EMPLOYEE
            person.must_change_password = True
            if password_hash:
                person.password = password_hash
            else:
                person.set_password(self.cleaned_data["default_password"])
        person.save()
        return person


def _other_head(institute, department, person=None):
    """The active head a department already has."""
    if not department:
        return None
    return User.objects.faculty().filter(institute=institute, department=department, authority=User.Authority.HOD, is_active=True).exclude(
        pk=getattr(person, "pk", None)).first()


HEAD_TAKEN = "{} is already head of this department. Remove that role first."


class HeadForm(FacultyForm):
    """A head of department, added by the Head of Institute. Details used only in the self-appraisal can wait."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("employee_code", "date_of_joining", "date_of_birth", "qualification"):
            self.fields[name].required = False
        self.fields["email"].help_text = "The HoD signs in with this email."

    def clean(self):
        data = super().clean()
        other = _other_head(self.institute, data.get("department"), self.instance)
        if other:
            self.add_error("department", HEAD_TAKEN.format(other.full_name))
        return data

    def save(self, commit=True, added_by=None):
        if not self.instance.pk:
            self.instance.added_by = added_by
        self.instance.authority = User.Authority.HOD
        return super().save()


class AppointForm(StyledMixin, forms.Form):
    """Make someone already on the faculty list a head of department."""

    person = forms.ModelChoiceField(User.objects.none(), label="Faculty member", empty_label="Choose a person")
    department = forms.ModelChoiceField(Department.objects.none(), required=False, empty_label="Their present department")

    def __init__(self, *args, institute, **kwargs):
        super().__init__(*args, **kwargs)
        self.institute = institute
        people = User.objects.faculty().filter(institute=institute, authority="", is_active=True).select_related("department")
        self.has_people = people.exists()
        self.fields["person"].queryset = people
        self.fields["person"].label_from_instance = lambda p: f"{p.full_name}, {p.department}" if p.department else p.full_name
        self.fields["department"].queryset = institute.departments.all()

    def clean(self):
        data = super().clean()
        person = data.get("person")
        if person:
            data["department"] = data.get("department") or person.department
            other = _other_head(self.institute, data["department"], person)
            if not data["department"]:
                self.add_error("department", "Choose a department.")
            elif other:
                self.add_error("department", HEAD_TAKEN.format(other.full_name))
        return data

    def save(self, added_by=None):
        person = self.cleaned_data["person"]
        person.department, person.authority = self.cleaned_data["department"], User.Authority.HOD
        person.save(update_fields=["department", "authority"])
        return person


class ResetPasswordForm(StyledMixin, forms.Form):
    new_password = default_password_field(label="New default password")


class ProfileForm(StyledMixin, forms.ModelForm):
    """What people may change about themselves. The rest is kept by the institute."""

    OWN = {
        User.Role.STUDENT: ["contact_no", "email", "photo"],
        User.Role.ALUMNI: ["email", "contact_no", "present_status", "employer", "job_title", "photo"],
    }

    class Meta:
        model = User
        fields = ["contact_no", "qualification", "email", "present_status", "employer", "job_title", "photo"]
        widgets = {"photo": forms.FileInput(attrs={"accept": ".png,.jpg,.jpeg"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        own = self.OWN.get(self.instance.role, ["contact_no", "qualification", "photo"])
        for name in [n for n in self.fields if n not in own]:
            del self.fields[name]
        if self.instance.is_alumni:
            self.fields["contact_no"].label = "Mobile number"
        self.fields["contact_no"].required = not self.instance.is_student and not self.instance.is_alumni
        self.fields["photo"].validators.append(image_types)

    def clean_photo(self):
        return check_image(self.cleaned_data.get("photo"))

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data.get("email")) or None

    def clean_contact_no(self):
        number = self.cleaned_data["contact_no"]
        return clean_alumni_mobile(self.instance, number) if self.instance.is_alumni else number

    def clean(self):
        data = super().clean()
        if self.instance.is_alumni and not data.get("email") and not data.get("contact_no") and not self.errors:
            raise ValidationError("Keep your email or your mobile number, because you sign in with it.")
        return data


def clean_alumni_mobile(person, number):
    """Alumni sign in with this number, so it is written one way and belongs to one person."""
    mobile = clean_mobile(number)
    if mobile and User.objects.alumni().filter(institute_id=person.institute_id, contact_no=mobile).exclude(pk=person.pk).exists():
        raise ValidationError("This mobile number already belongs to another alumni record.")
    return mobile


class PersonForm(StyledMixin, forms.ModelForm):
    """Students and alumni. The institute is the one of the manager, unless the administrator gives or chooses one."""

    default_password = default_password_field()

    def __init__(self, *args, manager, institute=None, institutes=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.manager, field = manager, self.fields["department"]
        field.required = True
        if institutes is not None:
            self.fields["institute"] = forms.ModelChoiceField(institutes, empty_label="Choose an institute", widget=forms.Select(attrs={"class": "form-select"}))
            field.widget = DepartmentSelect(attrs={**field.widget.attrs, "data-depends": "#id_institute", "data-depends-first": "Choose an institute first"})
            self.order_fields(["institute"])
            sent = str(self["institute"].value() or "")
            institute = next((i for i in institutes if str(i.pk) == sent), None)
        else:
            institute = institute or manager.institute
        self.institute = institute
        self.instance.role = self.ROLE
        if institute:
            self.instance.institute, self.instance.organization = institute, institute.organization
        field.queryset = Department.objects.filter(institute__in=institutes) if institutes is not None else institute.departments.all()
        field.empty_label = "Choose a department"
        if manager.is_hod:
            field.queryset, field.empty_label = field.queryset.filter(pk=manager.department_id), None
            self.initial["department"] = manager.department_id
        for name in self.REQUIRED:
            self.fields[name].required = True
        self.fields["programme"].widget.attrs["list"] = "programmes"
        if self.instance.pk:
            del self.fields["default_password"]

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data.get("email")) or None

    def clean_roll_no(self):
        roll = self.cleaned_data["roll_no"].strip().upper()
        if roll and self.institute and User.objects.filter(institute=self.institute, roll_no__iexact=roll).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This university roll number is already on record.")
        return roll

    def clean_section(self):
        return self.cleaned_data["section"].strip().upper()

    def clean(self):
        data = super().clean()
        if self.institute and data.get("department") and data["department"].institute_id != self.institute.pk:
            self.add_error("department", f"Choose a department of {self.institute.name}.")
        return data

    def save(self, commit=True, password_hash=None):
        person = super().save(commit=False)
        if not person.pk:
            person.added_by, person.must_change_password, person.fills_appraisal = self.manager, True, False
            if password_hash:
                person.password = password_hash
            else:
                person.set_password(self.cleaned_data["default_password"])
        person.save()
        return person


class StudentForm(PersonForm):
    ROLE = User.Role.STUDENT
    REQUIRED = ("roll_no", "programme", "batch")

    class Meta:
        model = User
        fields = ["full_name", "roll_no", "department", "programme", "batch", "section", "email", "contact_no"]
        labels = {"batch": "Batch"}
        help_texts = {"batch": "First and last year, like 2023-27. Feedback forms are sent by batch."}
        widgets = {"batch": forms.TextInput(attrs={"list": "batches", "autocomplete": "off"})}


class AlumniForm(PersonForm):
    ROLE = User.Role.ALUMNI
    REQUIRED = ("programme", "passing_year")

    class Meta:
        model = User
        fields = ["full_name", "email", "contact_no", "department", "programme", "batch", "passing_year", "roll_no",
                  "present_status", "employer", "job_title"]
        labels = {"contact_no": "Mobile number", "batch": "Session"}

    def clean_contact_no(self):
        return clean_alumni_mobile(self.instance, self.cleaned_data["contact_no"])

    def clean(self):
        data = super().clean()
        if not data.get("email") and not data.get("contact_no") and "email" not in self.errors and "contact_no" not in self.errors:
            self.add_error("email", "Give the email or the mobile number. Alumni sign in with it.")
        return data


class AdminUserForm(StyledMixin, forms.ModelForm):
    default_password = default_password_field()

    class Meta:
        model = User
        fields = ["full_name", "email", "designation", "contact_no"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data["email"])


class DepartmentForm(StyledMixin, forms.ModelForm):
    """The administrator assigns the department to an institute. For a Head of Institute it is always the `own` one."""

    class Meta:
        model = Department
        fields = ["institute", "name", "code"]

    def __init__(self, *args, institutes, own=None, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["institute"]
        if own:
            self.initial["institute"], field.disabled = own.pk, True
        field.queryset, field.empty_label = Institute.objects.filter(pk__in=[i.pk for i in institutes]), "Choose an institute"
        field.label_from_instance = lambda i: i.name
        if not own and self.instance.pk and self.instance.is_used:
            field.disabled, field.help_text = True, "It has people or feedback forms, so it stays in this institute."

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        institute = self.cleaned_data.get("institute")
        if institute and institute.departments.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This institute already has a department with this name.")
        return name
