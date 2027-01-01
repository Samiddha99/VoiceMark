"""A grievance, its timeline, the offices it was forwarded to, and its files.

Nothing here connects an anonymous grievance with the account it came from: no person, no session and no time of day.
"""
import datetime
import re
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core import schema as sc
from core.models import Department, Institute, User
from grievance import categories

OFFICES = {"hod": "Head of department", "hoi": "Head of Institute", "director": "Director", "chairman": "Chairman", "admin": "Administrator"}
# The Administrator, the Director and the Chairman have the same power.
RANK = {"hod": 1, "hoi": 2, "director": 3, "chairman": 3, "admin": 3}


class Level(models.TextChoices):
    DEPARTMENT = categories.DEPARTMENT, "Departmental"
    INSTITUTE = categories.INSTITUTE, "Institutional"


class Status(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    PROCESS = "process", "Under process"
    INFO = "info", "More information needed"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"
    REJECTED = "rejected", "Not accepted"
    REOPENED = "reopened", "Reopened"
    WITHDRAWN = "withdrawn", "Withdrawn"


OPEN = ("submitted", "process", "info", "reopened")
SETTLED = ("resolved", "closed", "rejected", "withdrawn")
STATUS_ICONS = {"submitted": "inbox", "process": "gears", "info": "circle-question", "resolved": "circle-check", "closed": "lock",
                "rejected": "circle-xmark", "reopened": "rotate-left", "withdrawn": "hand"}


class Priority(models.IntegerChoices):
    LOW = 1, "Low"
    NORMAL = 2, "Normal"
    HIGH = 3, "High"
    URGENT = 4, "Urgent"


def working_days_after(day, count):
    """The date so many working days later. Sundays are not counted; the portal does not know the holidays."""
    while count:
        day += datetime.timedelta(days=1)
        count -= day.weekday() != 6
    return day


class Grievance(models.Model):
    class By(models.TextChoices):
        STUDENT = "student", "Student"
        FACULTY = "faculty", "Faculty"

    reference = models.CharField("reference ID", max_length=40, unique=True, editable=False)
    institute = models.ForeignKey(Institute, models.CASCADE, related_name="grievances")
    department = models.ForeignKey(Department, models.SET_NULL, null=True, blank=True, related_name="grievances",
                                   help_text="Empty for an anonymous institutional grievance.")
    level = models.CharField(max_length=10, choices=Level)
    category = models.CharField(max_length=20, choices=categories.CHOICES)
    subject = models.CharField(max_length=150)
    description = models.TextField(max_length=8000)
    incident_on = models.DateField("date of the incident", null=True, blank=True)
    place = models.CharField("place of the incident", max_length=150, blank=True)
    expected = models.TextField("what should be done", max_length=2000, blank=True)
    concerned = models.ManyToManyField(User, blank=True, related_name="grievances_about", verbose_name="faculty concerned")

    submitted_by = models.CharField(max_length=10, choices=By)
    is_anonymous = models.BooleanField(default=False)
    submitter = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name="grievances")
    code = models.CharField(max_length=64, blank=True, db_index=True, editable=False, help_text="Hash of the secret code of an anonymous grievance.")
    details = models.JSONField(default=dict, blank=True, help_text="Name and contact as they were. Empty when anonymous.")
    form_key = models.UUIDField(unique=True, default=uuid.uuid4, editable=False, help_text="Stops one form from being sent twice.")

    status = models.CharField(max_length=10, choices=Status, default=Status.SUBMITTED)
    priority = models.PositiveSmallIntegerField(choices=Priority, default=Priority.NORMAL)
    submitted_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField("to be settled by", null=True, blank=True)
    first_action_on = models.DateField(null=True, blank=True)
    settled_on = models.DateField(null=True, blank=True)
    settled_by = models.CharField("office that settled it", max_length=10, blank=True)
    reopened = models.PositiveSmallIntegerField("times reopened", default=0)
    rating = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    rating_comment = models.CharField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-submitted_on", "-id"]
        indexes = [models.Index(fields=["institute", "level", "status"])]

    def __str__(self):
        return self.reference

    def get_absolute_url(self):
        return reverse("grievance:detail", args=[self.pk])

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self.next_reference(self.institute, self.submitted_on.year)
        super().save(*args, **kwargs)

    @staticmethod
    def next_reference(institute, year):
        """GRV-DIATM-2027-0001. Counted for each institute and year."""
        start = f"GRV-{re.sub(r'[^A-Z0-9]', '', institute.short_name.upper()) or 'INST'}-{year}-"
        last = Grievance.objects.filter(reference__startswith=start).aggregate(n=models.Max(
            models.functions.Cast(models.functions.Substr("reference", len(start) + 1), models.IntegerField())))["n"]
        return f"{start}{(last or 0) + 1:04d}"

    def set_due(self):
        """Counted from the day it was submitted, or reopened."""
        days = settings.GRIEVANCE_DAYS_URGENT if self.priority == Priority.URGENT else settings.GRIEVANCE_DAYS
        self.due_on = working_days_after(self.counted_from, days)

    @property
    def counted_from(self):
        again = self.events.filter(kind=Event.Kind.REOPENED).last() if self.pk and self.reopened else None
        return again.on if again else self.submitted_on

    @property
    def is_open(self):
        return self.status in OPEN

    @property
    def is_overdue(self):
        return bool(self.is_open and self.due_on and self.due_on < timezone.localdate())

    @property
    def is_urgent(self):
        return self.priority == Priority.URGENT

    @property
    def days(self):
        """Days it has been open, or took to settle."""
        return ((self.settled_on or timezone.localdate()) - self.submitted_on).days

    @property
    def days_left(self):
        return (self.due_on - timezone.localdate()).days if self.due_on else None

    @property
    def status_icon(self):
        return STATUS_ICONS[self.status]

    @property
    def who(self):
        return "Anonymous" if self.is_anonymous else self.details.get("name", "")

    @property
    def level_text(self):
        """Departmental (CSE), or Institutional."""
        if self.level == Level.DEPARTMENT and self.department:
            return f"{self.get_level_display()} ({self.department.short})"
        return self.get_level_display()

    @property
    def can_reopen(self):
        """The person who submitted it may say that it is not settled, for some days afterwards."""
        return self.status in ("resolved", "closed", "rejected") and bool(self.settled_on) and (
            timezone.localdate() - self.settled_on).days <= settings.GRIEVANCE_REOPEN_DAYS

    @property
    def reopen_until(self):
        return self.settled_on + datetime.timedelta(days=settings.GRIEVANCE_REOPEN_DAYS) if self.settled_on else None

    @property
    def can_rate(self):
        return self.status in ("resolved", "closed", "rejected") and self.rating is None


class Event(models.Model):
    """One step in the timeline."""

    class Kind(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        SEEN = "seen", "Opened by an office"
        STATUS = "status", "Status changed"
        NOTE = "note", "Remark added"
        FORWARDED = "forwarded", "Forwarded"
        REPLY = "reply", "More information added"
        REOPENED = "reopened", "Reopened"
        WITHDRAWN = "withdrawn", "Withdrawn"
        RATED = "rated", "Rated"

    grievance = models.ForeignKey(Grievance, models.CASCADE, related_name="events")
    kind = models.CharField(max_length=10, choices=Kind)
    on = models.DateField(default=timezone.localdate)
    at = models.DateTimeField(null=True, blank=True, help_text="Empty for what an anonymous person did.")
    actor = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name="+")
    actor_name = models.CharField(max_length=150, blank=True)
    office = models.CharField(max_length=10, blank=True, help_text="Empty when the person who submitted it did this.")
    status = models.CharField(max_length=10, choices=Status, blank=True)
    sent_to = models.CharField(max_length=300, blank=True)
    priority = models.PositiveSmallIntegerField(choices=Priority, null=True, blank=True)
    remark = models.TextField(max_length=5000, blank=True)
    shared = models.BooleanField("shown to the person who submitted it", default=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.grievance}: {self.get_kind_display()}"

    @property
    def when(self):
        return sc.display_time(self.at) if self.at else f"{self.on:%d %b %Y}"

    @property
    def title(self):
        if self.kind == self.Kind.STATUS:
            return f"Status changed to {self.get_status_display()}"
        if self.kind == self.Kind.FORWARDED:
            return f"Forwarded to {self.sent_to}"
        if self.kind == self.Kind.SEEN:
            return f"Opened by the {OFFICES.get(self.office, 'office')}"
        return self.get_kind_display()

    @property
    def icon(self):
        return {"submitted": "paper-plane", "seen": "eye", "note": "comment-dots", "forwarded": "share", "reply": "reply", "reopened": "rotate-left",
                "withdrawn": "hand", "rated": "star"}.get(self.kind) or STATUS_ICONS.get(self.status, "circle")


class Forward(models.Model):
    """A grievance that was passed to an office. It waits there until that office writes a remark, changes the status or passes it on."""

    grievance = models.ForeignKey(Grievance, models.CASCADE, related_name="forwards")
    event = models.ForeignKey(Event, models.CASCADE, related_name="forwards")
    office = models.CharField(max_length=10, choices=[(k, v) for k, v in OFFICES.items() if k != "admin"])
    department = models.ForeignKey(Department, models.SET_NULL, null=True, blank=True, related_name="grievances_received", help_text="For a head of department.")
    on = models.DateField(default=timezone.localdate)
    acted_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.grievance} to {self.name}"

    @property
    def name(self):
        return f"HoD, {self.department.short}" if self.office == "hod" and self.department else OFFICES[self.office]

    @property
    def waiting_days(self):
        return ((self.acted_on or timezone.localdate()) - self.on).days


def file_path(instance, filename):
    return f"grievances/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


class File(models.Model):
    class Kind(models.TextChoices):
        DOCUMENT = "document", "Document"
        IMAGE = "image", "Picture"
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grievance = models.ForeignKey(Grievance, models.CASCADE, related_name="files")
    event = models.ForeignKey(Event, models.CASCADE, related_name="files")
    file = models.FileField(upload_to=file_path)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=Kind)
    size = models.PositiveBigIntegerField()
    number = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["event_id", "number"]

    def __str__(self):
        return self.name

    @property
    def icon(self):
        return {"image": "file-image", "audio": "file-audio", "video": "file-video"}.get(self.kind, "file-lines")
