import hashlib
import re
import uuid
from decimal import Decimal

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

phone_validator = RegexValidator(
    r"^\+?[0-9][0-9 \-]{6,17}$", "Enter a valid contact number, for example 9876543210."
)


def academic_year_of(day=None):
    """The academic year a date falls in, running July to June: 2026-27."""
    day = day or timezone.localdate()
    start = day.year if day.month >= 7 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def validate_academic_year(value):
    match = re.fullmatch(r"(\d{4})-(\d{2})", value or "")
    if not match or (int(match[1]) + 1) % 100 != int(match[2]):
        raise ValidationError("Write the academic year like 2026-27.")


def validate_batch(value):
    match = re.fullmatch(r"(\d{4})-(\d{2})", value or "")
    if not match or not 1 <= (int(match[2]) - int(match[1][2:])) % 100 <= 6:
        raise ValidationError("Write the batch as first and last year, like 2023-27.")


def year_of_study(batch, academic_year):
    """Batch 2023-27 is in its 4th year in 2026-27. None before the batch starts and after it passes out."""
    try:
        first, last, now = int(batch[:4]), int(batch[5:]), int(academic_year[:4])
    except ValueError:
        return None
    year = now - first + 1
    return year if 1 <= year <= (last - first) % 100 else None


def clean_mobile(value):
    """A mobile number as plain digits, without +91 or a leading 0, so the same number is always written one way."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def logo_path(instance, filename):
    return f"logos/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


def photo_path(instance, filename):
    return f"photos/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


def attachment_path(instance, filename):
    """Kept for the first migration. The self_appraisal app now stores its own files."""
    return f"attachments/{instance.submission_id}/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


def short_name_for(name, taken=()):
    """DIATM for "Durgapur Institute of Advanced Technology and Management"."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name or "") if w.lower() not in {"of", "and", "the", "for", "in", "at", "a", "an"}]
    base = "".join(w[0] for w in words).upper()[:12] if len(words) > 1 else "".join(words).upper()[:12]
    base = base if len(base) > 1 else "INST"
    taken = {t.upper() for t in taken}
    return next(n for n in (base, *(f"{base}{i}" for i in range(2, 10000))) if n not in taken)


class Place(models.Model):
    """What an organisation and an institute have in common: a name, a logo and an address."""

    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=80)
    pincode = models.CharField(
        "PIN code", max_length=10, validators=[RegexValidator(r"^[0-9A-Za-z \-]{4,10}$", "Enter a valid PIN code.")]
    )
    phone = models.CharField("office phone", max_length=20, validators=[phone_validator])
    email = models.EmailField("office email", blank=True)
    website = models.URLField(blank=True)
    logo = models.ImageField(upload_to=logo_path, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

    @property
    def place(self):
        return f"{self.city} - {self.pincode}"

    @property
    def logo_url(self):
        """Empty without a logo. The end of the address changes with the logo, so browsers never show an old one."""
        if not self.logo or not self.logo.storage.exists(self.logo.name):
            return ""
        return f"{reverse('logo', args=[self._meta.model_name, self.pk])}?v={self.logo.name.rsplit('/', 1)[-1][:8]}"


class Organization(Place):
    """The body that runs one or more institutes. It has the administrator, the Director and the Chairman."""

    affiliation = ""  # only an institute has one

    @property
    def short_name(self):
        return self.name if len(self.name) <= 18 else short_name_for(self.name)

    def officer(self, role):
        """The Director or the Chairman in office."""
        return self.users.filter(role=role, is_active=True).first()


class Institute(Place):
    """One institute of an organisation. It has a Head of Institute, departments, students and alumni."""

    class Kind(models.TextChoices):
        POLYTECHNIC = "polytechnic", "Polytechnic"
        ENGINEERING = "engineering", "Engineering college"
        COLLEGE = "college", "General degree college"
        UNIVERSITY = "university", "University"
        SCHOOL = "school", "School"
        OTHER = "other", "Other"

    organization = models.ForeignKey(Organization, models.CASCADE, related_name="institutes")
    short_name = models.CharField(
        max_length=20, blank=True, validators=[RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9-]+$", "Use letters, digits and hyphens, without spaces.")],
        help_text="For example DIATM. Leave empty to use the first letters of the name.")
    kind = models.CharField("type of institute", max_length=20, choices=Kind, default=Kind.POLYTECHNIC)
    affiliation = models.CharField("affiliated to / approved by", max_length=200, blank=True)
    # A removed institute that has records is kept, hidden, and its people cannot sign in.
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(models.functions.Lower("short_name"), name="unique_institute_short_name",
                                               violation_error_message="Another institute already uses this short name.")]

    def save(self, *args, **kwargs):
        if not self.short_name:
            self.short_name = short_name_for(self.name, Institute.objects.exclude(pk=self.pk).values_list("short_name", flat=True))
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "short_name"}
        super().save(*args, **kwargs)

    def departments_by_name(self):
        """{what someone may write, in small letters: the departments it can mean}. A full name goes before a short name."""
        departments = list(self.departments.all())
        found = {d.name.lower(): [d] for d in departments}
        for d in departments:
            if d.code and d.code.lower() not in {o.name.lower() for o in departments}:
                found.setdefault(d.code.lower(), []).append(d)
        return found

    @property
    def head(self):
        """The Head of Institute in office."""
        return self.users.filter(role=User.Role.EMPLOYEE, authority=User.Authority.HOI, is_active=True).first()


class Department(models.Model):
    institute = models.ForeignKey(Institute, models.CASCADE, related_name="departments")
    name = models.CharField(max_length=120)
    code = models.CharField("short name", max_length=15, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                "institute", models.functions.Lower("name"), name="unique_department_name",
                violation_error_message="A department with this name already exists.",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def short(self):
        return self.code or self.name

    @property
    def is_used(self):
        """Whether people, feedback forms or responses belong to it. Then it stays in its institute."""
        return any(relation.related_model._base_manager.filter(**{relation.field.name: self}).exists()
                   for relation in self._meta.related_objects)


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        return (email or "").strip().lower()

    def get_by_natural_key(self, email):
        return self.get(email=self.normalize_email(email))

    def create_user(self, email, password=None, **extra):
        user = self.model(email=self.normalize_email(email) or None, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        """Used by "manage.py createsuperuser". The person also becomes a portal administrator."""
        organization = extra.pop("organization")
        if not isinstance(organization, Organization):
            organization = Organization.objects.get(pk=organization)
        extra = {"role": User.Role.ADMIN, "fills_appraisal": False, **extra, "is_staff": True, "is_superuser": True}
        return self.create_user(email, password, organization=organization, **extra)

    def faculty(self):
        return self.filter(role=User.Role.EMPLOYEE)

    def students(self):
        return self.filter(role=User.Role.STUDENT)

    def alumni(self):
        return self.filter(role=User.Role.ALUMNI)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        DIRECTOR = "director", "Director"
        CHAIRMAN = "chairman", "Chairman"
        EMPLOYEE = "employee", "Faculty"
        STUDENT = "student", "Student"
        ALUMNI = "alumni", "Alumni"

    class Authority(models.TextChoices):
        NONE = "", "None"
        HOD = "hod", "Head of department"
        HOI = "hoi", "Head of Institute"

    class Present(models.TextChoices):
        EMPLOYED = "Employed", "Employed"
        SELF_EMPLOYED = "Self-Employed", "Self-Employed"
        STUDYING = "Higher Studies", "Higher Studies"
        OTHER = "Others", "Others"

    organization = models.ForeignKey(Organization, models.CASCADE, related_name="users")
    # The administrator, the Director and the Chairman belong to the whole organisation and have no institute.
    institute = models.ForeignKey(Institute, models.CASCADE, null=True, blank=True, related_name="users")
    role = models.CharField(max_length=10, choices=Role, default=Role.EMPLOYEE)
    # Students and alumni may have no email. Empty is stored as NULL, so it can repeat.
    email = models.EmailField(unique=True, null=True, blank=True, error_messages={"unique": "This email is already in use."})
    full_name = models.CharField("name", max_length=150)
    employee_code = models.CharField(max_length=30, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    department = models.ForeignKey(
        Department, models.PROTECT, null=True, blank=True, related_name="members"
    )
    contact_no = models.CharField("contact no.", max_length=20, blank=True, validators=[phone_validator])
    date_of_joining = models.DateField(null=True, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    qualification = models.CharField("highest qualification", max_length=150, blank=True)
    previous_experience = models.DecimalField(
        "experience before joining (years)", max_digits=4, decimal_places=1, default=Decimal("0"), blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(60)],
    )
    authority = models.CharField("head of", max_length=10, choices=Authority, blank=True, default="")
    fills_appraisal = models.BooleanField("fills in the self-appraisal form", default=True)
    photo = models.ImageField(upload_to=photo_path, blank=True)

    # Students, and alumni after they pass out
    roll_no = models.CharField("university roll no.", max_length=30, blank=True)
    programme = models.CharField(max_length=150, blank=True)
    batch = models.CharField("batch / session", max_length=7, blank=True, validators=[validate_batch])
    section = models.CharField(max_length=10, blank=True)
    passing_year = models.PositiveSmallIntegerField("year of passing", null=True, blank=True,
                                                    validators=[MinValueValidator(1950), MaxValueValidator(2100)])
    present_status = models.CharField(max_length=20, choices=Present, blank=True)
    employer = models.CharField("organisation or institute", max_length=150, blank=True)
    job_title = models.CharField("post or course", max_length=100, blank=True)
    added_by = models.ForeignKey("self", models.SET_NULL, null=True, blank=True, related_name="+")

    must_change_password = models.BooleanField(default=False)
    tour_done = models.CharField("tour finished", max_length=10, blank=True, editable=False, help_text="Which tour this person does not want to see again. See core/tour.py.")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField("can open the Django admin panel", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "organization"]

    class Meta:
        ordering = ["full_name", "id"]
        constraints = [
            models.UniqueConstraint(
                "institute", models.functions.Lower("employee_code"), name="unique_employee_code",
                condition=~Q(employee_code=""),
                violation_error_message="This employee code is already in use.",
            ),
            models.UniqueConstraint(
                "institute", models.functions.Upper("roll_no"), name="unique_roll_no", condition=~Q(roll_no=""),
                violation_error_message="This university roll number is already on record.",
            ),
            models.UniqueConstraint(
                fields=["institute", "contact_no"], name="unique_alumni_mobile",
                condition=Q(role="alumni") & ~Q(contact_no=""),
                violation_error_message="This mobile number already belongs to another alumni record.",
            ),
        ]

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        self.email = self.email or None
        if self.institute_id:
            self.organization_id = self.institute.organization_id
        super().save(*args, **kwargs)

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split(" ")[0]

    @property
    def is_admin(self):
        """Uses the administrator's portal. The Director and the Chairman do too, and also sign the self-appraisals."""
        return self.role == self.Role.ADMIN or self.is_officer

    @property
    def is_employee(self):
        return self.role == self.Role.EMPLOYEE

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_alumni(self):
        return self.role == self.Role.ALUMNI

    @property
    def is_officer(self):
        """The Director or the Chairman, who read and sign the self-appraisals of every institute."""
        return self.role in (self.Role.DIRECTOR, self.Role.CHAIRMAN)

    @property
    def signs_as(self):
        """The review stage of the self-appraisal this person signs: hod, hoi, director or chairman."""
        return self.role if self.is_officer else self.authority if self.is_employee else ""

    @property
    def is_reviewer(self):
        return bool(self.signs_as)

    @property
    def belongs_to(self):
        """Whose name and logo this person sees: the institute's, or the organisation's for those above institutes."""
        return self.institute or self.organization

    @property
    def is_hoi(self):
        """Head of Institute: handles feedback, students and alumni of every department of the institute."""
        return self.is_employee and self.authority == self.Authority.HOI

    @property
    def is_hod(self):
        """Head of department: handles feedback, students and alumni of their department."""
        return self.is_employee and self.authority == self.Authority.HOD and bool(self.department_id)

    @property
    def manages_feedback(self):
        return self.is_hoi or self.is_hod

    @property
    def subtitle(self):
        """The line under the name in the page header."""
        if self.is_admin:
            return self.get_role_display()
        if self.is_student:
            return f"Student, {self.roll_no}"
        if self.is_alumni:
            return f"Alumni, {self.passing_year}" if self.passing_year else "Alumni"
        return self.designation

    @property
    def initials(self):
        words = [w for w in re.split(r"[\s.]+", self.full_name) if w and w.lower() not in ("dr", "mr", "mrs", "ms", "prof")]
        return ("".join(w[0] for w in words[:1] + words[1:][-1:]) or "?").upper()

    def experience_parts(self, on=None):
        """Years at this institute and before it."""
        on = on or timezone.localdate()
        here = Decimal("0")
        if self.date_of_joining and self.date_of_joining <= on:
            here = (Decimal((on - self.date_of_joining).days) / Decimal("365.25")).quantize(Decimal("0.1"))
        return here, Decimal(self.previous_experience or 0)

    @property
    def experience_text(self):
        here, before = self.experience_parts()
        text = f"{here:g} years at this institute"
        return f"{here + before:g} years ({text}, {before:g} before joining)" if before else text

    def profile_snapshot(self):
        """The details printed at the top of the form, frozen when the form is submitted."""
        def day(value):
            return value.isoformat() if value else ""

        return {
            "name": self.full_name,
            "designation": self.designation,
            "department": self.department.name if self.department else "",
            "contact_no": self.contact_no,
            "date_of_joining": day(self.date_of_joining),
            "date_of_birth": day(self.date_of_birth),
            "qualification": self.qualification,
            "experience": self.experience_text,
            "employee_code": self.employee_code,
            "email": self.email,
            "authority": self.authority,  # nobody signs below the own post, see Submission.stage_rows
        }


class Notification(models.Model):
    user = models.ForeignKey(User, models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=400, blank=True)
    url = models.CharField(max_length=200, blank=True)
    icon = models.CharField(max_length=40, default="bell")
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class PushSubscription(models.Model):
    """A browser in which someone turned alerts on. See services/push.py."""

    user = models.ForeignKey(User, models.CASCADE, related_name="push_subscriptions")
    fingerprint = models.CharField(max_length=64, unique=True, editable=False)  # of the endpoint, which is too long for an index
    endpoint = models.TextField("address at the push service")
    p256dh = models.CharField(max_length=120)
    auth = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "browser with alerts"
        verbose_name_plural = "browsers with alerts"

    def __str__(self):
        return f"{self.user}, since {self.created_at:%d %b %Y}"

    @staticmethod
    def fingerprint_of(endpoint):
        return hashlib.sha256(endpoint.encode()).hexdigest()


class ActivityLog(models.Model):
    organization = models.ForeignKey(Organization, models.CASCADE, related_name="activity")
    institute = models.ForeignKey(Institute, models.CASCADE, null=True, blank=True, related_name="activity")
    actor = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    actor_name = models.CharField(max_length=150)
    text = models.CharField(max_length=400)
    icon = models.CharField(max_length=40, default="circle-info")
    # "appraisal" entries are for the administrator, "feedback" entries for the HoI and HoDs.
    area = models.CharField(max_length=10, default="appraisal", choices=[("appraisal", "Self-appraisal"), ("feedback", "Feedback")])
    department = models.ForeignKey(Department, models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
