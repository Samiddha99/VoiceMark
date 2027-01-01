"""Puts the grievances of sample-records.json on the portal, with the dates given there instead of today's."""
import datetime

from django.core.management.base import CommandError
from django.utils import timezone

from core.feedback.models import new_receipt, receipt_hash
from core.models import User
from grievance.access import heads
from grievance.categories import BY_KEY, allowed
from grievance.models import OFFICES, SETTLED, Event, Forward, Grievance, Level, Priority, Status
from grievance.services import contact_details

PRIORITIES = {p.label.lower(): p.value for p in Priority}


def _day(text, where):
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        raise CommandError(f'{where}: "{text}" is not a date. Write dates as 2026-12-31.') from None


def load(rnd, institute, items, departments, where, today):
    if not items:
        return
    people = {key: u for u in User.objects.filter(institute=institute, role__in=["student", "employee"]).select_related("department", "institute")
              for key in (u.roll_no, u.employee_code) if key}
    organization = institute.organization
    chairs = {"hoi": heads(institute).first(), "director": organization.officer("director"), "chairman": organization.officer("chairman"),
              "administrator": organization.users.filter(role="admin").first(),
              **{("hod", d.pk): heads(institute, d).first() for d in departments.values()}}
    for number, item in enumerate(items, 1):
        _one(rnd, institute, item, departments, people, chairs, f"{where}, grievance {number}", today)


def _one(rnd, institute, item, departments, people, chairs, where, today):
    level, category = item.get("level"), item.get("category")
    if level not in Level.values or not allowed(category, level):
        raise CommandError(f'{where}: the category "{category}" does not belong to the level "{level}".')
    person = people.get(str(item.get("submitted_by")))
    if person is None:
        raise CommandError(f'{where}: "submitted_by" is "{item.get("submitted_by")}", which is no roll number or employee code of this institute.')
    if not item.get("subject") or not item.get("description"):
        raise CommandError(f'{where}: "subject" and "description" are needed.')
    anonymous, sent = bool(item.get("anonymous")), min(_day(item.get("submitted_on"), where), today)
    g = Grievance(
        institute=institute, level=level, category=category, submitted_by="student" if person.is_student else "faculty", is_anonymous=anonymous,
        department=None if anonymous and level == Level.INSTITUTE else person.department, submitted_on=sent, subject=item["subject"],
        description=item["description"], expected=item.get("expected", ""), place=item.get("place", ""),
        incident_on=_day(item["incident_on"], where) if item.get("incident_on") else None,
        priority=Priority.URGENT if BY_KEY[category].urgent else Priority.NORMAL)
    if anonymous:
        g.code = receipt_hash(new_receipt())
    else:
        g.submitter, g.details = person, contact_details(person, person.contact_no or person.email or "")
    g.set_due()
    g.save()
    g.concerned.set([people[code] for code in item.get("concerned", []) if code in people])
    clock = {"last": None}

    def step(kind, day, actor=None, office="", by="", **extra):
        """An entry with a made-up hour that is later than the one before."""
        at = None
        if actor or not anonymous:
            at = timezone.make_aware(datetime.datetime.combine(day, datetime.time(rnd.randint(9, 16), rnd.randint(0, 59))))
            at = min(max(at, clock["last"] + datetime.timedelta(minutes=rnd.randint(4, 50))) if clock["last"] else at, timezone.now())
            clock["last"] = at
        return Event.objects.create(grievance=g, kind=kind, on=day, at=at, actor=actor, office=office, actor_name=actor.full_name if actor else by, **extra)

    name, seen = "" if anonymous else person.full_name, set()
    step("submitted", sent, by=name, status="submitted")
    for entry in item.get("steps", []):
        day, office, remark = min(_day(entry.get("on"), where), today), entry.get("office"), entry.get("remark", "")
        if office == "submitter":
            _by_submitter(g, entry, day, step, name)
            continue
        actor = chairs.get(("hod", person.department_id) if office == "hod" else office)
        if actor is None:
            raise CommandError(f'{where}: nobody holds the office "{office}".')
        key = "admin" if office == "administrator" else office
        if key not in seen:
            seen.add(key)
            step("seen", day, actor, key)
        g.first_action_on = g.first_action_on or day
        desks = ["director", "chairman"] if key == "admin" else [key]
        g.forwards.filter(office__in=desks, acted_on=None).update(acted_on=day)
        if entry.get("priority"):
            if entry["priority"] not in PRIORITIES:
                raise CommandError(f'{where}: "priority" is "{entry["priority"]}". Use one of: {", ".join(PRIORITIES)}.')
            g.priority = PRIORITIES[entry["priority"]]
            g.set_due()
        if entry.get("forward_to"):
            if g.status in ("submitted", "reopened"):
                g.status = Status.PROCESS
            event = step("forwarded", day, actor, key, remark=remark, shared=entry.get("shared", False), priority=g.priority, status=g.status,
                         sent_to=" and ".join(OFFICES.get(o, o) for o in entry["forward_to"]))
            Forward.objects.bulk_create([Forward(grievance=g, event=event, office=o, on=day) for o in entry["forward_to"]])
            continue
        status = entry.get("status")
        if status not in Status.values:
            raise CommandError(f'{where}: "status" is "{status}". Use one of: {", ".join(Status.values)}.')
        step("status" if status != g.status else "note", day, actor, key, remark=remark, status=status, shared=entry.get("shared", True))
        g.status = status
        g.settled_on, g.settled_by = (day, key) if status in SETTLED else (None, "")
    if item.get("satisfaction") and g.status in SETTLED:
        g.rating, g.rating_comment = int(item["satisfaction"]), item.get("satisfaction_comment", "")
        step("rated", g.settled_on, by=name, remark=f"{g.rating} out of 5" + (f". {g.rating_comment}" if g.rating_comment else ""))
    g.save()


def _by_submitter(g, entry, day, step, name):
    """What the person who submitted it did later: a reply, opening it again, or withdrawing it."""
    if entry.get("reply"):
        if g.status == Status.INFO:
            g.status = Status.PROCESS
        step("reply", day, by=name, remark=entry["reply"], status=g.status)
    elif entry.get("reopen"):
        g.status, g.settled_on, g.settled_by, g.reopened = Status.REOPENED, None, "", g.reopened + 1
        step("reopened", day, by=name, remark=entry["reopen"], status=g.status)
        g.priority = max(g.priority, Priority.HIGH)
        g.set_due()
    elif entry.get("withdraw"):
        g.status, g.settled_on = Status.WITHDRAWN, day
        step("withdrawn", day, by=name, remark=entry["withdraw"], status=g.status)
