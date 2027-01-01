"""Who may see and handle a grievance. Every page asks here first.

Departmental:   the HoD of that department, the HoI, and the Administrator, Director and Chairman.
Institutional:  the HoI, and the Administrator, Director and Chairman. An HoD only after it was forwarded to them.
Nobody handles a grievance they submitted or are named in. Named faculty see its timeline and nothing more.
"""
from django.db.models import Q
from django.http import Http404

from core.models import User
from grievance.models import OPEN, RANK, SETTLED, Forward, Grievance, Level, Status

HANDLER, SUBMITTER, CONCERNED = "handler", "submitter", "concerned"


def office_of(user):
    """The office this person handles grievances for, or nothing."""
    if user.is_admin:
        return user.role
    return "hoi" if user.is_hoi else "hod" if user.is_hod else ""


def may_submit(user):
    """Students and faculty, heads of department included. The Head of Institute is above these levels."""
    return user.is_student or (user.is_employee and not user.is_hoi)


def handled_by(user):
    """Every grievance this person may read in full and act on."""
    rows = Grievance.objects.select_related("institute", "department")
    office = office_of(user)
    if user.is_admin:
        return rows.filter(institute__organization_id=user.organization_id, institute__is_active=True)
    if not office:
        return rows.none()
    rows = rows.filter(institute_id=user.institute_id).exclude(
        pk__in=user.grievances_about.order_by().values("pk")).exclude(submitter=user)
    if office == "hod":
        sent = Forward.objects.filter(office="hod", department_id=user.department_id).order_by().values("grievance")
        rows = rows.filter(Q(level=Level.DEPARTMENT, department_id=user.department_id) | Q(pk__in=sent))
    return rows


def find(user, pk):
    """(grievance, in which role this person reads it), or a page that is not found."""
    rows = Grievance.objects.select_related("institute", "department", "submitter")
    grievance = rows.filter(pk=pk).first()
    if grievance is None:
        raise Http404
    if grievance.submitter_id == user.pk:
        return grievance, SUBMITTER
    if handled_by(user).filter(pk=pk).exists():
        return grievance, HANDLER
    if user.is_employee and grievance.concerned.filter(pk=user.pk).exists():
        return grievance, CONCERNED
    raise Http404


def sent_to(user):
    """The forwards that arrive at this person's desk. The Administrator receives for the Director and the Chairman."""
    office = office_of(user)
    if office == "hod":
        return Q(office="hod", department_id=user.department_id)
    if office == "admin":
        return Q(office__in=["director", "chairman"])
    return Q(office=office)


def waiting_forwards(user):
    """Grievances forwarded to this person that still wait for their action."""
    if not office_of(user):
        return Grievance.objects.none()
    desk = Forward.objects.filter(sent_to(user), acted_on=None).order_by().values("grievance")
    return handled_by(user).filter(pk__in=desk, status__in=OPEN)


def waiting_count(user):
    """What the home page and the menu count: forwarded and untouched grievances, or questions the person has to answer."""
    if office_of(user):
        new = handled_by(user).filter(status__in=[Status.SUBMITTED, Status.REOPENED])
        if user.is_admin:  # these wait for the institute first
            new = new.none()
        elif user.is_hoi:
            new = new.filter(level=Level.INSTITUTE)
        return len(set(waiting_forwards(user).values_list("pk", flat=True)) | set(new.values_list("pk", flat=True)))
    return user.grievances.filter(status=Status.INFO).count() if may_submit(user) else 0


def may_change(user, grievance):
    """What a higher office has settled stays settled for a lower one."""
    return grievance.status != Status.WITHDRAWN and not (
        grievance.status in SETTLED and RANK.get(grievance.settled_by, 0) > RANK.get(office_of(user), 0))


def heads(institute, department=None):
    """Who sits in the HoI's or an HoD's chair."""
    people = User.objects.filter(institute=institute, role=User.Role.EMPLOYEE, is_active=True)
    return people.filter(authority="hod", department=department) if department else people.filter(authority="hoi")


def is_free(people, grievance):
    """Someone in this chair who is neither named in the grievance nor wrote it."""
    return people.exclude(pk__in=grievance.concerned.order_by().values("pk")).exclude(pk=grievance.submitter_id or 0).exists()


def destinations(user, grievance):
    """[(value, text)] : where this person may forward the grievance to."""
    office, institute = office_of(user), grievance.institute
    found = []
    hoi_free = is_free(heads(institute), grievance)
    if office != "hoi" and hoi_free:
        found.append(("hoi", "Head of Institute"))
    if office in ("hoi", "director", "chairman", "admin") or not hoi_free:  # an HoD goes past an HoI who is named in it
        found += [(key, text) for key, text in (("director", "Director"), ("chairman", "Chairman")) if key != office]
    if office != "hod":
        for department in institute.departments.all():
            if is_free(heads(institute, department), grievance):
                found.append((f"hod:{department.pk}", f"HoD, {department.short}"))
    return found
