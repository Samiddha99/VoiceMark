"""Yearly self-appraisal of faculty: the form for a year, each person's submission, and the remarks on it."""
import uuid

from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from core.models import Institute, Organization, User, validate_academic_year


def attachment_path(instance, filename):
    return f"attachments/{instance.submission_id}/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


class CycleQuerySet(models.QuerySet):
    def open_now(self, day=None):
        day = day or timezone.localdate()
        return self.filter(status=AppraisalCycle.Status.PUBLISHED, opens_on__lte=day).filter(
            Q(closes_on__gte=day) | Q(allow_late=True)
        )

    def for_person(self, user):
        """The appraisals this person has to do with: all for the administrator, otherwise those of the own institute."""
        if user.is_admin:
            return self
        return self.filter(Q(pk__in=AppraisalCycle.institutes.through.objects.filter(institute=user.institute_id).values("appraisalcycle"))
                           | Q(pk__in=user.submissions.values("cycle")))


class AppraisalCycle(models.Model):
    """One year's self-appraisal for the chosen institutes: its form, dates and publishing state."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    organization = models.ForeignKey(Organization, models.CASCADE, related_name="cycles")
    institutes = models.ManyToManyField(Institute, related_name="cycles", help_text="Only the faculty of these institutes get the form.")
    academic_year = models.CharField(max_length=7, validators=[validate_academic_year])
    title = models.CharField(max_length=160, default="Self Appraisal Format for Faculty Members")
    instructions = models.TextField(blank=True)
    opens_on = models.DateField("opens on")
    closes_on = models.DateField("last date")
    allow_late = models.BooleanField("accept forms after the last date", default=False)
    share_remarks = models.BooleanField("show reviewers' remarks to the faculty member once completed", default=False)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    schema = models.JSONField(default=dict)
    stages = models.JSONField(default=list)
    created_by = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    objects = CycleQuerySet.as_manager()

    class Meta:
        ordering = ["-academic_year", "-id"]

    def __str__(self):
        return f"{self.title} {self.academic_year}"

    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED

    @property
    def is_scheduled(self):
        return self.is_published and self.opens_on > timezone.localdate()

    @property
    def is_past_last_date(self):
        return self.closes_on < timezone.localdate()

    @property
    def is_open(self):
        return (
            self.is_published
            and self.opens_on <= timezone.localdate()
            and (self.allow_late or not self.is_past_last_date)
        )

    @property
    def days_left(self):
        return (self.closes_on - timezone.localdate()).days

    @property
    def state(self):
        """(key, label) shown to people."""
        if self.status == self.Status.DRAFT:
            return "draft", "Draft"
        if self.status == self.Status.CLOSED:
            return "closed", "Closed"
        if self.is_scheduled:
            return "scheduled", "Scheduled"
        if not self.is_past_last_date:
            return "open", "Open"
        return ("late", "Open for late forms") if self.allow_late else ("ended", "Last date passed")

    @property
    def institutes_text(self):
        """Whom the form is for, in a few words."""
        if not hasattr(self, "_institutes_text"):
            names = [i.short_name for i in self.institutes.all() if i.is_active]
            everyone = len(names) > 1 and len(names) == self.organization.institutes.filter(is_active=True).count()
            self._institutes_text = "All institutes" if everyone else ", ".join(names) or "No institute"
        return self._institutes_text

    def reaches(self, person):
        return self.institutes.filter(pk=person.institute_id).exists()

    @staticmethod
    def already_asked(organization, year, institutes, besides=None):
        """Which of these institutes have another appraisal for the year. An institute has one form for each year."""
        return list(Institute.objects.filter(pk__in=[i.pk for i in institutes], cycles__in=organization.cycles.filter(academic_year=year).exclude(pk=besides)).distinct())

    @property
    def active_stages(self):
        return [s for s in self.stages if s.get("enabled", True)]

    def participants(self):
        """Faculty of the chosen institutes."""
        return User.objects.filter(
            institute__in=self.institutes.filter(is_active=True), role=User.Role.EMPLOYEE, is_active=True, fills_appraisal=True
        )


class Submission(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "In progress"
        SUBMITTED = "submitted", "Submitted"
        RETURNED = "returned", "Returned for correction"
        COMPLETED = "completed", "Completed"

    VIEWABLE = [Status.SUBMITTED, Status.COMPLETED]

    cycle = models.ForeignKey(AppraisalCycle, models.PROTECT, related_name="submissions")
    user = models.ForeignKey(User, models.PROTECT, related_name="submissions")
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    answers = models.JSONField(default=dict)
    # Frozen when submitted, so later edits to the form or profile never change a submitted form.
    schema_snapshot = models.JSONField(default=dict, blank=True)
    profile_snapshot = models.JSONField(default=dict, blank=True)
    completion = models.PositiveSmallIntegerField(default=0)
    revision = models.PositiveSmallIntegerField(default=0)
    is_late = models.BooleanField(default=False)
    return_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    saved_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cycle__academic_year", "user__full_name"]
        constraints = [models.UniqueConstraint(fields=["cycle", "user"], name="one_submission_per_cycle")]

    def __str__(self):
        return f"{self.user} {self.cycle.academic_year}"

    def get_absolute_url(self):
        return reverse("submission", args=[self.pk])

    @property
    def is_viewable(self):
        return self.status in self.VIEWABLE

    @property
    def schema(self):
        return self.schema_snapshot if self.is_viewable and self.schema_snapshot else self.cycle.schema

    @property
    def profile(self):
        return self.profile_snapshot if self.is_viewable and self.profile_snapshot else self.user.profile_snapshot()

    @property
    def can_edit(self):
        """Drafts follow the last date. A returned form stays editable until the appraisal is closed."""
        if self.status == self.Status.RETURNED:
            return self.cycle.is_published
        return self.status == self.Status.DRAFT and self.cycle.is_open

    def current_reviews(self):
        return [r for r in self.reviews.all() if r.revision == self.revision]

    @property
    def can_recall(self):
        return self.status == self.Status.SUBMITTED and self.cycle.is_open and not self.current_reviews()

    def stage_rows(self):
        """Each review stage with its remark, in signing order. A HoD's own form starts with the HoI, a HoI's with the Director."""
        found = {r.stage: r for r in self.reviews.all()}
        own_post = self.profile.get("authority") or self.user.authority
        skipped = {"hod": ["hod"], "hoi": ["hod", "hoi"]}.get(own_post, [])
        rows = []
        for stage in self.cycle.stages:
            review = found.get(stage["key"])
            if stage.get("enabled", True) and stage["key"] not in skipped or review:
                rows.append({
                    **stage, "review": review,
                    "done": bool(review and review.revision == self.revision),
                    "stale": bool(review and review.revision != self.revision),
                })
        return rows


class Attachment(models.Model):
    """An 'extra sheet' added to a section."""

    submission = models.ForeignKey(Submission, models.CASCADE, related_name="attachments")
    section_id = models.CharField(max_length=60)
    file = models.FileField(upload_to=attachment_path)
    name = models.CharField(max_length=200)
    size = models.PositiveIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def as_dict(self):
        return {
            "id": self.pk, "section": self.section_id, "name": self.name, "size": self.size,
            "url": reverse("attachment", args=[self.pk]),
        }


class Review(models.Model):
    submission = models.ForeignKey(Submission, models.CASCADE, related_name="reviews")
    stage = models.CharField(max_length=20)
    remark = models.TextField()
    signed_name = models.CharField(max_length=150)
    recorded_by = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    on_behalf = models.BooleanField(default=False)
    revision = models.PositiveSmallIntegerField(default=1)
    signed_on = models.DateField(default=timezone.localdate)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["submission", "stage"], name="one_review_per_stage")]
