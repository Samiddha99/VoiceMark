"""What the five feedback apps have in common: a form, who has answered it, and the answers.

Each app has its own three tables named FeedbackForm, Participation and Response.

How an anonymous answer stays anonymous
    Participation says that a person has answered. Response holds the answers. For an anonymous answer nothing
    connects the two: the response has no person, no time of day and a random id. The person gets a receipt
    code, which is the only way to open that response again.
"""
import hashlib
import secrets
import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from core import schema as sc
from core.models import Department, Institute, User, validate_academic_year, validate_batch

RECEIPT_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without the ones that look alike


def new_receipt():
    letters = "".join(secrets.choice(RECEIPT_LETTERS) for _ in range(12))
    return "-".join(letters[i:i + 4] for i in range(0, 12, 4))


def receipt_hash(code):
    plain = "".join(c for c in (code or "").upper() if c.isalnum())
    return hashlib.sha256(plain.encode()).hexdigest() if len(plain) == 12 else ""


class Target:
    """What a form asks about when there is only one thing: the course, the programme, the campus."""

    pk, optional, heading, detail = 0, False, "", ""


class BaseForm(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    institute = models.ForeignKey(Institute, models.CASCADE, related_name="%(app_label)s_forms")
    department = models.ForeignKey(Department, models.PROTECT, null=True, blank=True, related_name="%(app_label)s_forms",
                                   help_text="Leave empty for all departments.")
    title = models.CharField(max_length=160)
    academic_year = models.CharField(max_length=7, validators=[validate_academic_year])
    programme = models.CharField(max_length=150, blank=True)
    instructions = models.TextField(blank=True)
    opens_on = models.DateField("opens on", default=timezone.localdate)
    closes_on = models.DateField("last date")
    allow_anonymous = models.BooleanField("people may answer without their name", default=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    schema = models.JSONField(default=dict)
    action_taken = models.TextField(blank=True)
    share_action = models.BooleanField("show the action taken to everyone who was asked", default=False)
    created_by = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    updated_by = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    heading = ""  # an app whose form is about one course gives the course here

    class Meta:
        abstract = True
        ordering = ["-academic_year", "-id"]
        verbose_name = "feedback form"

    def __str__(self):
        return f"{self.title} {self.academic_year}"

    # ---- state
    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED and not self.removed_at

    @property
    def is_scheduled(self):
        return self.is_published and self.opens_on > timezone.localdate()

    @property
    def is_past_last_date(self):
        return self.closes_on < timezone.localdate()

    @property
    def has_ended(self):
        return self.status == self.Status.CLOSED or (self.is_published and self.is_past_last_date)

    @property
    def is_open(self):
        return self.is_published and self.opens_on <= timezone.localdate() <= self.closes_on

    @property
    def days_left(self):
        return (self.closes_on - timezone.localdate()).days

    @property
    def state(self):
        """(key, label) shown to people."""
        if self.removed_at:
            return "closed", "Removed"
        if self.status == self.Status.DRAFT:
            return "draft", "Draft"
        if self.status == self.Status.CLOSED:
            return "closed", "Closed"
        if self.is_scheduled:
            return "scheduled", "Scheduled"
        return ("ended", "Last date passed") if self.is_past_last_date else ("open", "Open")

    # ---- who is asked
    def targets(self):
        """What people answer about. The teaching app returns one entry for each course."""
        return [Target()]

    def target(self, pk):
        return next((t for t in self.targets() if t.pk == pk), None)

    def audience(self):
        raise NotImplementedError

    @classmethod
    def for_person(cls, person):
        """Published forms this person is asked to answer, whether or not the last date has passed."""
        raise NotImplementedError

    @property
    def audience_text(self):
        return self.department.name if self.department else "All departments"

    def sync_audience(self):
        """List everyone who is asked, including people added after the form was published."""
        if not self.is_published or self.is_past_last_date:
            return
        table = self.participations.model
        targets = self.targets()
        known = set(self.participations.values_list("user_id", "target"))
        people = self.audience().values_list("pk", flat=True)
        table.objects.bulk_create(
            [table(form=self, user_id=pk, target=t.pk) for pk in people for t in targets if (pk, t.pk) not in known],
            ignore_conflicts=True, batch_size=500)


class StudentForm(BaseForm):
    """A form for students of one batch, narrowed by department and section. Some apps also allow all batches at once."""

    needs_batch = True  # False: without a batch the form is for all batches

    batch = models.CharField(max_length=7, blank=True, validators=[validate_batch], help_text="For example 2023-27.")
    section = models.CharField(max_length=10, blank=True)

    class Meta(BaseForm.Meta):
        abstract = True

    def audience(self):
        people = User.objects.students().filter(institute_id=self.institute_id, is_active=True)
        if self.needs_batch and not self.batch:
            return people.none()
        if self.department_id:
            people = people.filter(department_id=self.department_id)
        if self.batch:
            people = people.filter(batch=self.batch)
        if self.section:
            people = people.filter(section__iexact=self.section)
        return people

    @classmethod
    def for_person(cls, person):
        if not person.is_student:
            return cls.objects.none()
        batches = Q(batch=person.batch) & ~Q(batch="")
        return cls.objects.filter(
            Q(department=None) | Q(department_id=person.department_id), batches if cls.needs_batch else batches | Q(batch=""), Q(section="") | Q(section__iexact=person.section),
            institute_id=person.institute_id, status=cls.Status.PUBLISHED, removed_at=None)

    @property
    def audience_text(self):
        parts = [self.department.short if self.department else "All departments"]
        if self.batch:
            parts.append(f"batch {self.batch}")
        if self.section:
            parts.append(f"section {self.section}")
        return ", ".join(parts)


class CourseTime(models.Model):
    """For forms about courses. The semester is printed on the form. It says nothing about who is asked."""

    semester = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        abstract = True

    @property
    def audience_text(self):
        return super().audience_text + (f", semester {self.semester} courses" if self.semester else "")


class BaseParticipation(models.Model):
    form = models.ForeignKey("FeedbackForm", models.CASCADE, related_name="participations")
    user = models.ForeignKey(User, models.CASCADE, related_name="%(app_label)s_participations")
    target = models.PositiveIntegerField(default=0, help_text="Which course of the form. 0 when there is only one.")
    submitted = models.BooleanField(default=False)
    anonymous = models.BooleanField(default=False)

    class Meta:
        abstract = True
        verbose_name = "participation"
        constraints = [models.UniqueConstraint(fields=["form", "user", "target"], name="%(app_label)s_answer_once")]

    def __str__(self):
        return f"{self.user}: {'answered' if self.submitted else 'not answered yet'}"


class BaseResponse(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    form = models.ForeignKey("FeedbackForm", models.CASCADE, related_name="responses")
    target = models.PositiveIntegerField(default=0)
    department = models.ForeignKey(Department, models.SET_NULL, null=True, related_name="+")
    respondent = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name="%(app_label)s_responses")
    is_anonymous = models.BooleanField(default=False)
    receipt = models.CharField(max_length=64, blank=True, db_index=True, editable=False)
    answers = models.JSONField(default=dict)
    # Frozen when sent, so later changes to the form or the person's record never change a response.
    schema_snapshot = models.JSONField(default=dict)
    details = models.JSONField(default=dict)
    score = models.FloatField(null=True, help_text="Average of all ratings, out of 5.")
    submitted_on = models.DateField(default=timezone.localdate)
    submitted_at = models.DateTimeField(null=True, blank=True, help_text="Kept empty for anonymous responses.")

    class Meta:
        abstract = True
        ordering = ["id"]  # random ids, so the order says nothing about who answered first
        verbose_name = "response"

    def __str__(self):
        return f"{'Anonymous' if self.is_anonymous else self.details.get('name', '')}: {self.form}"

    @property
    def has_time(self):
        """The time of day could show who wrote an anonymous answer, so none is stored. It is also left out where the name is hidden."""
        return bool(self.submitted_at) and not self.is_anonymous and not getattr(self, "hidden", False)

    @property
    def when(self):
        return sc.display_time(self.submitted_at) if self.has_time else f"{self.submitted_on:%d %b %Y}"

    @property
    def who(self):
        return "Anonymous" if self.is_anonymous else self.details.get("name", "")

    def set_score(self):
        limits = {m["key"]: m["max"] for m in sc.metric_definitions(self.schema_snapshot) if m["kind"] == "rating"}
        values = sc.metric_values(self.schema_snapshot, self.answers)
        shares = [values[key] / top for key, top in limits.items() if key in values]
        self.score = round(5 * sum(shares) / len(shares), 3) if shares else None
