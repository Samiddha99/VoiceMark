"""Everything that happens to a grievance. Each step becomes an entry in its timeline, and the right people are told."""
from django.db import transaction
from django.utils import timezone

from core.feedback.models import new_receipt, receipt_hash
from core.models import Department, User
from core.services.notify import admins_of, notify
from grievance import files
from grievance.access import heads, is_free, office_of, sent_to
from grievance.categories import BY_KEY
from grievance.models import OFFICES, OPEN, SETTLED, Event, Forward, Grievance, Level, Priority, Status

ICON = "scale-balanced"


def contact_details(person, contact):
    rows = {"name": person.full_name, "contact": contact}
    if person.is_student:
        rows.update(roll_no=person.roll_no, programme=person.programme, batch=person.batch, section=person.section)
    else:
        rows.update(employee_code=person.employee_code, designation=person.designation)
    return rows | {"department": person.department.name if person.department else ""}


DETAIL_LABELS = [("name", "Name"), ("roll_no", "University roll"), ("employee_code", "Employee code"), ("designation", "Designation"), ("department", "Department"),
                 ("programme", "Programme"), ("batch", "Batch"), ("section", "Section"), ("contact", "Contact")]


def _step(grievance, kind, actor=None, **extra):
    """An entry by an office. Without an actor it is by the person who submitted it, or by the portal."""
    at = timezone.now() if actor or not grievance.is_anonymous else None  # no time of day where it would tell about an anonymous person
    return Event.objects.create(grievance=grievance, kind=kind, at=at, actor=actor, office=office_of(actor) if actor else "",
                                actor_name=actor.full_name if actor else extra.pop("actor_name", ""), **extra)


# ---- who is told

def officers(organization):
    return list(User.objects.filter(organization=organization, is_active=True, role__in=["admin", "director", "chairman"]))


def _tell(people, grievance, title, body="", but=None):
    people = {p.pk: p for p in people if p and p.pk != getattr(but, "pk", None)}
    notify(people.values(), f"{title}: {grievance.reference}", body, grievance.get_absolute_url(), ICON)


def _free(people, grievance):
    return [p for p in people if p.pk != grievance.submitter_id and not grievance.concerned.filter(pk=p.pk).exists()]


def _tell_outside(grievance, title, but=None):
    """The person who submitted it, and the faculty named in it. An anonymous person looks with the code."""
    if grievance.submitter_id:
        _tell([grievance.submitter], grievance, title, "Open it to read the details.", but)
    _tell(grievance.concerned.filter(is_active=True), grievance, title, "You are named in this grievance as faculty concerned.", but)


def _desk(office, grievance, department=None):
    """The people who receive what is forwarded to an office."""
    organization = grievance.institute.organization
    if office in ("hod", "hoi"):
        return _free(heads(grievance.institute, department), grievance)
    officer = organization.officer(office)
    return [*([officer] if officer else []), *admins_of(organization)]


# ---- what the person who submits it does

@transaction.atomic
def submit(person, data, uploads):
    """Returns (grievance, secret code). The code exists only here and for an anonymous grievance."""
    anonymous, code = data["anonymous"], ""
    level, category = data["level"], data["category"]
    grievance = Grievance(
        institute=person.institute, level=level, category=category, submitted_by="student" if person.is_student else "faculty", is_anonymous=anonymous,
        department=None if anonymous and level == Level.INSTITUTE else person.department, form_key=data["form_key"],
        priority=Priority.URGENT if BY_KEY[category].urgent else Priority.NORMAL,
        **{key: data.get(key) or "" for key in ("subject", "description", "place", "expected")}, incident_on=data.get("incident_on"))
    if anonymous:
        code = new_receipt()
        grievance.code = receipt_hash(code)
    else:
        grievance.submitter, grievance.details = person, contact_details(person, data.get("contact", ""))
    grievance.set_due()
    grievance.save()
    grievance.concerned.set(data.get("concerned") or [])
    event = _step(grievance, Event.Kind.SUBMITTED, actor_name="" if anonymous else person.full_name, status=Status.SUBMITTED)
    files.keep(event, uploads, hide=anonymous)
    _deliver(grievance)
    _tell(grievance.concerned.filter(is_active=True), grievance, "You are named in a grievance", "You can follow its status. The details are with the office that handles it.")
    return grievance, code


def _deliver(grievance):
    """Put it on the right desk. It goes one step higher when nobody can handle it there: the post is vacant, or its holder is named."""
    institute, about = grievance.institute, f"{grievance.get_category_display()}. {grievance.subject}"
    title = "New grievance" if not grievance.is_urgent else "Urgent grievance"
    hod = grievance.level == Level.DEPARTMENT and heads(institute, grievance.department)
    hoi = heads(institute)
    if grievance.level == Level.DEPARTMENT:
        if is_free(hod, grievance):
            _tell(_free(hod, grievance), grievance, title, about)
            if grievance.is_urgent:
                _tell(_free(hoi, grievance) or officers(institute.organization), grievance, title, about)
            return
        reason = "The head of department cannot handle this one." if hod.exists() else "This department has no head now."
        if is_free(hoi, grievance):
            _pass_on(grievance, [("hoi", None)], _step(grievance, Event.Kind.FORWARDED, actor_name="Portal", sent_to=OFFICES["hoi"], remark=reason))
            return
    elif is_free(hoi, grievance):
        _tell(_free(hoi, grievance), grievance, title, about)
        if grievance.is_urgent:
            _tell(officers(institute.organization), grievance, title, about)
        return
    reason = "The Head of Institute cannot handle this one." if hoi.exists() else "The institute has no head now."
    _pass_on(grievance, [("director", None), ("chairman", None)],
             _step(grievance, Event.Kind.FORWARDED, actor_name="Portal", sent_to="Director and Chairman", remark=reason))


def _pass_on(grievance, places, event, but=None):
    people = []
    for office, department in places:
        Forward.objects.create(grievance=grievance, event=event, office=office, department=department)
        people += _desk(office, grievance, department)
    _tell(people, grievance, "Urgent grievance forwarded to you" if grievance.is_urgent else "Grievance forwarded to you",
          f"{grievance.get_category_display()}. {grievance.subject}", but)


def _lock(grievance):
    return Grievance.objects.select_for_update().get(pk=grievance.pk)


def handlers_of(grievance):
    """The people who have worked on it so far, or the desk it arrived at."""
    found = User.objects.filter(pk__in=grievance.events.exclude(office="").exclude(actor=None).order_by().values("actor"), is_active=True)
    people = _free(found, grievance)
    return people or _free(heads(grievance.institute, grievance.department if grievance.level == Level.DEPARTMENT else None), grievance)


@transaction.atomic
def reply(grievance, text, uploads):
    grievance = _lock(grievance)
    if not grievance.is_open:
        return False
    event = _step(grievance, Event.Kind.REPLY, actor_name=grievance.details.get("name", ""), remark=text)
    files.keep(event, uploads, hide=grievance.is_anonymous)
    if grievance.status == Status.INFO:
        grievance.status = event.status = Status.PROCESS
        event.save(update_fields=["status"])
        grievance.save(update_fields=["status"])
    _tell(handlers_of(grievance), grievance, "More information added")
    return True


@transaction.atomic
def reopen(grievance, text, uploads):
    grievance = _lock(grievance)
    if not grievance.can_reopen:
        return False
    event = _step(grievance, Event.Kind.REOPENED, actor_name=grievance.details.get("name", ""), remark=text, status=Status.REOPENED)
    files.keep(event, uploads, hide=grievance.is_anonymous)
    grievance.status, grievance.settled_on, grievance.settled_by = Status.REOPENED, None, ""
    grievance.reopened += 1
    grievance.rating, grievance.rating_comment = None, ""
    grievance.priority = max(grievance.priority, Priority.HIGH)
    grievance.set_due()
    grievance.save()
    _tell(handlers_of(grievance), grievance, "Grievance reopened", text)
    return True


@transaction.atomic
def withdraw(grievance, text):
    grievance = _lock(grievance)
    if not grievance.is_open:
        return False
    _step(grievance, Event.Kind.WITHDRAWN, actor_name=grievance.details.get("name", ""), remark=text, status=Status.WITHDRAWN)
    grievance.status, grievance.settled_on = Status.WITHDRAWN, timezone.localdate()
    grievance.save(update_fields=["status", "settled_on"])
    _tell(handlers_of(grievance), grievance, "Grievance withdrawn", text)
    return True


@transaction.atomic
def rate(grievance, stars, comment):
    grievance = _lock(grievance)
    if not grievance.can_rate:
        return False
    grievance.rating, grievance.rating_comment = stars, comment
    grievance.save(update_fields=["rating", "rating_comment"])
    _step(grievance, Event.Kind.RATED, actor_name=grievance.details.get("name", ""), remark=f"{stars} out of 5" + (f". {comment}" if comment else ""))
    return True


# ---- what an office does

def opened(user, grievance):
    """The first time someone of an office opens it. The person who submitted it and the higher offices see that."""
    if not grievance.events.filter(kind=Event.Kind.SEEN, actor=user).exists():
        _step(grievance, Event.Kind.SEEN, user)


def _acted(user, grievance):
    today = timezone.localdate()
    grievance.forwards.filter(sent_to(user), acted_on=None).update(acted_on=today)
    grievance.first_action_on = grievance.first_action_on or today


@transaction.atomic
def change_status(user, grievance, status, remark, uploads=(), priority=None, shared=True):
    """A new status, or only a remark when the status stays the same."""
    grievance = _lock(grievance)
    changed = status != grievance.status
    event = _step(grievance, Event.Kind.STATUS if changed else Event.Kind.NOTE, user, status=status, remark=remark, shared=shared, priority=priority)
    files.keep(event, uploads)
    _acted(user, grievance)
    grievance.status = status
    if changed:
        settled = status in SETTLED
        grievance.settled_on, grievance.settled_by = (timezone.localdate(), office_of(user)) if settled else (None, "")
    if priority and priority != grievance.priority:
        grievance.priority = priority
        grievance.set_due()
    grievance.save()
    if changed:
        _tell_outside(grievance, f"Grievance {grievance.get_status_display().lower()}", but=user)
        # Those below who worked on it should know what became of it.
        _tell(handlers_of(grievance), grievance, f"Grievance {grievance.get_status_display().lower()}", f"By {user.full_name}, {OFFICES[office_of(user)]}.", but=user)
    elif shared and grievance.submitter_id:
        _tell([grievance.submitter], grievance, "New remark on your grievance", "", but=user)
    return grievance


@transaction.atomic
def forward(user, grievance, places, remark, uploads=(), priority=None, shared=False):
    """places: values from access.destinations. The grievance stays visible to the office that forwards it."""
    grievance = _lock(grievance)
    targets = []
    for place in places:
        office, _, department = place.partition(":")
        targets.append((office, Department.objects.get(pk=department, institute=grievance.institute) if department else None))
    names = [f"HoD, {d.short}" if d else OFFICES[o] for o, d in targets]
    if priority and priority != grievance.priority:
        grievance.priority = priority
        grievance.set_due()
    if grievance.status not in OPEN:
        grievance.settled_on, grievance.settled_by = None, ""
        grievance.status = Status.PROCESS
    elif grievance.status in (Status.SUBMITTED, Status.REOPENED):
        grievance.status = Status.PROCESS
    event = _step(grievance, Event.Kind.FORWARDED, user, sent_to=" and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names), remark=remark,
                  shared=shared, priority=grievance.priority, status=grievance.status)
    files.keep(event, uploads)
    _acted(user, grievance)
    grievance.save()
    _pass_on(grievance, targets, event, but=user)
    if grievance.submitter_id:
        _tell([grievance.submitter], grievance, "Grievance forwarded", f"To {event.sent_to}.")
    return grievance
