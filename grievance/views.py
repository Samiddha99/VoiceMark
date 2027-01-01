"""Pages of the Grievance Redressal System. access.py decides who sees what, services.py does the work."""
from uuid import UUID

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from core.feedback.models import receipt_hash
from core.services.pdf import safe_name
from core.views.common import XLSX, paginate, send_file
from grievance import excel, files, pdf, services, stats
from grievance.access import (CONCERNED, HANDLER, SUBMITTER, destinations, find, handled_by, may_change, may_submit, office_of, sent_to, waiting_count,
                              waiting_forwards)
from grievance.categories import CATEGORIES, HELPLINES
from grievance.forms import ForwardForm, GrievanceForm, RateForm, ReplyForm, StatusForm
from grievance.models import OFFICES, OPEN, SETTLED, Event, File, Forward, Grievance, Level, Priority, Status

FILE_LINK_HOURS = 2


def _feature():
    return apps.get_app_config("grievance").feature


def _page(request, name, **context):
    return render(request, f"grievance/{name}.html", {"feature": _feature(), "office": office_of(request.user) if request.user.is_authenticated else "",
                                                      "may_submit": request.user.is_authenticated and may_submit(request.user), **context})


# ---------------------------------------------------------------- reading one grievance

def timeline(grievance, role):
    """The steps as this reader may see them. Named faculty see what happened and when, without what was written."""
    rows = []
    for event in grievance.events.prefetch_related("files", "forwards__department"):
        by_office = bool(event.office)
        private = by_office and not event.shared
        if role == SUBMITTER and private and event.kind == Event.Kind.NOTE:
            continue
        if role == CONCERNED and event.kind in (Event.Kind.NOTE, Event.Kind.RATED):
            continue
        open_ = role == HANDLER or (role == SUBMITTER and not private)
        name = event.actor_name
        if not by_office and name != "Portal":
            name = (name or "Anonymous") if role == HANDLER else "You" if role == SUBMITTER else "The person who submitted it"
        rows.append({"event": event, "title": event.title, "icon": event.icon, "by": name, "office": OFFICES.get(event.office, ""),
                     "remark": event.remark if open_ and event.kind != Event.Kind.SUBMITTED else "",
                     "files": list(event.files.all()) if open_ and event.kind != Event.Kind.SUBMITTED else [], "private": private and role == HANDLER,
                     "priority": event.get_priority_display() if role == HANDLER and event.kind == Event.Kind.FORWARDED and event.priority else ""})
    return rows


def offices_so_far(grievance):
    """For a higher office: what the offices below have done. An HoD's part is shown even when nothing happened yet."""
    wanted = ["hod"] if grievance.level == Level.DEPARTMENT else []
    steps = [e for e in grievance.events.all() if e.office]
    found = []
    for office in [o for o in ("hod", "hoi", "director", "chairman", "admin") if o in wanted or any(e.office == o for e in steps)]:
        own = [e for e in steps if e.office == office]
        seen = next((e for e in own if e.kind == Event.Kind.SEEN), None)
        done = [e for e in own if e.kind != Event.Kind.SEEN]
        found.append({"office": OFFICES[office], "name": own[-1].actor_name if own else "", "seen": seen or (done[0] if done else None),
                      "last": done[-1] if done else None, "count": len(done)})
    return found


def _sign(grievance):
    return signing.dumps(grievance.pk, salt="grievance-files")


def _context(grievance, role, **extra):
    return {"g": grievance, "role": role, "steps": timeline(grievance, role), "own_files": [f for f in grievance.files.all() if f.event.kind == Event.Kind.SUBMITTED]
            if role != CONCERNED else [], "person": [(label, grievance.details[key]) for key, label in services.DETAIL_LABELS if grievance.details.get(key)],
            "concerned": grievance.concerned.select_related("department"), "today": timezone.localdate(), **extra}


def _submitter_forms(grievance, action="", post=None, uploaded=None):
    """The forms for the person who submitted it, with the one that was sent filled in."""
    def form(cls, name):
        return cls(post, uploaded, prefix=name) if action == name else cls(prefix=name)
    return {"reply_form": form(ReplyForm, "reply"), "reopen_form": form(ReplyForm, "reopen"), "withdraw_form": form(ReplyForm, "withdraw"),
            "rate_form": form(RateForm, "rate"), "action": action}


def _answer(grievance, post, uploaded):
    """Do what the person who submitted it asked for. Returns (forms to show again or None, message, done)."""
    action = post.get("action", "")
    forms = _submitter_forms(grievance, action, post, uploaded)
    form = forms.get(f"{action}_form")
    if form is None:
        raise Http404
    if not form.is_valid():
        return forms, "", False
    data = form.cleaned_data
    done, text = {
        "reply": lambda: (services.reply(grievance, data["remark"], data["files"]), "Your message is added."),
        "reopen": lambda: (services.reopen(grievance, data["remark"], data["files"]), "The grievance is open again."),
        "withdraw": lambda: (services.withdraw(grievance, data["remark"]), "The grievance is withdrawn."),
        "rate": lambda: (services.rate(grievance, data["stars"], data["comment"]), "Thank you. Your rating is saved."),
    }[action]()
    return None, text if done else "This is not possible any more, because the status has changed.", done


@login_required
@never_cache
def detail(request, pk):
    grievance, role = find(request.user, pk)
    if role == HANDLER:
        services.opened(request.user, grievance)
        return _handler_page(request, grievance)
    if role == CONCERNED:
        return _page(request, "concerned", **_context(grievance, role))
    return _page(request, "own", **_context(grievance, role, **_submitter_forms(grievance)))


@login_required
@require_POST
def answer(request, pk):
    """The person who submitted it with their name adds something, reopens, withdraws or rates it."""
    grievance, role = find(request.user, pk)
    if role != SUBMITTER:
        raise PermissionDenied
    forms, text, done = _answer(grievance, request.POST, request.FILES)
    if forms:
        return _page(request, "own", **_context(grievance, role, **forms))
    (messages.success if done else messages.error)(request, text)
    return redirect(grievance)


@never_cache
def track(request):
    """Open an anonymous grievance with its reference ID and secret code. No sign-in, and nothing about the visitor is kept."""
    reference, code = request.POST.get("reference", "").strip().upper(), request.POST.get("code", "")
    grievance, wrong = None, False
    if request.method == "POST":
        key = receipt_hash(code)
        grievance = key and Grievance.objects.select_related("institute", "department").filter(
            reference=reference, code=key, is_anonymous=True, institute__is_active=True).first()
        wrong = not grievance
    if not grievance:
        return _page(request, "track", public=not request.user.is_authenticated, reference=reference, code=code, wrong=wrong)
    forms, notice = _submitter_forms(grievance), None
    if request.POST.get("action") == "pdf":
        return _send_pdf(grievance, SUBMITTER)
    if request.POST.get("action"):
        again, text, done = _answer(grievance, request.POST, request.FILES)
        grievance.refresh_from_db()
        forms, notice = again or _submitter_forms(grievance), {"text": text, "good": done} if text else None
    return _page(request, "own", public=not request.user.is_authenticated, code=code, notice=notice, token=_sign(grievance),
                 **_context(grievance, SUBMITTER, **forms))


@require_GET
def file(request, pk):
    """A file, for those who may read it. An anonymous person has a signed link that works for two hours."""
    item = get_object_or_404(File.objects.select_related("grievance", "event"), pk=pk)
    role = None
    if token := request.GET.get("t"):
        try:
            if signing.loads(token, salt="grievance-files", max_age=FILE_LINK_HOURS * 3600) == item.grievance_id:
                role = SUBMITTER
        except signing.BadSignature:
            raise Http404 from None
    elif request.user.is_authenticated:
        _, role = find(request.user, item.grievance_id)
    if role not in (HANDLER, SUBMITTER) or (role == SUBMITTER and item.event.office and not item.event.shared):
        raise Http404
    return files.respond(request, item)


def _send_pdf(grievance, role):
    return send_file(pdf.grievance_pdf(grievance, role, timeline(grievance, role)), f"{safe_name(grievance.reference)}.pdf", "application/pdf")


@login_required
@require_GET
def pdf_file(request, pk):
    grievance, role = find(request.user, pk)
    if role == CONCERNED:
        raise Http404
    return _send_pdf(grievance, role)


# ---------------------------------------------------------------- students and faculty

def _figures(rows):
    rows = list(rows)
    return {"total": len(rows), "open": sum(g.is_open for g in rows), "settled": sum(not g.is_open for g in rows), "asked": sum(g.status == Status.INFO for g in rows)}


def home(request):
    user = request.user
    if not user.is_authenticated or user.is_alumni:
        return _page(request, "intro", helplines=HELPLINES)
    return inbox(request) if office_of(user) else mine(request)


@login_required
def mine(request):
    """Own grievances, and for faculty the ones they are named in."""
    user = request.user
    if not may_submit(user):
        return redirect("grievance:home")
    rows = list(user.grievances.all())
    about = list(user.grievances_about.filter(institute=user.institute)) if user.is_employee else []
    everyone = stats.numbers(list(Grievance.objects.filter(institute=user.institute)))
    return _page(request, "mine", rows=rows, about=about, figures=_figures(rows), everyone=everyone)


@login_required
@never_cache
def new(request):
    user = request.user
    if not may_submit(user):
        raise PermissionDenied
    form = GrievanceForm(request.POST or None, request.FILES or None, person=user)
    quick = request.headers.get("X-Requested-With") == "fetch"
    if request.method == "POST":
        sent = Grievance.objects.filter(form_key=request.POST.get("form_key") or None).first() if _is_uuid(request.POST.get("form_key")) else None
        if sent:
            text = "This grievance was already submitted."
            return JsonResponse({"error": text}, status=409) if quick else _already(request, text)
        if form.is_valid():
            grievance, code = services.submit(user, form.cleaned_data, form.cleaned_data["files"])
            if not code:
                messages.success(request, f"Your grievance is submitted. The reference ID is {grievance.reference}.")
                return JsonResponse({"next": grievance.get_absolute_url()}) if quick else redirect(grievance)
            if quick:  # the code is sent once and kept nowhere
                return JsonResponse({"reference": grievance.reference, "code": code})
            return _page(request, "receipt", reference=grievance.reference, code=code)
        if quick:
            return JsonResponse({"error": "Some fields need your attention.", "errors": form.errors}, status=422)
    chosen = {str(pk) for pk in (form["concerned"].value() or [])}
    return _page(request, "new", form=form, categories=CATEGORIES, helplines=HELPLINES, faculty=form.fields["concerned"].queryset, chosen=chosen)


def _is_uuid(text):
    try:
        return bool(UUID(str(text)))
    except ValueError:
        return False


def _already(request, text):
    messages.info(request, text)
    return redirect("grievance:mine")


# ---------------------------------------------------------------- the offices

def _sorted(rows):
    """Most pressing first: open before settled, then priority, then the date to be settled by."""
    return rows.order_by(F("settled_on").asc(nulls_first=True), "-priority", "due_on", "pk")


def _filtered(rows, get):
    """Narrow a list by what the filters of the page say."""
    state = get.get("state", "open")
    if state == "open":
        rows = rows.filter(status__in=OPEN)
    elif state == "settled":
        rows = rows.filter(status__in=SETTLED)
    elif state == "overdue":
        rows = rows.filter(status__in=OPEN, due_on__lt=timezone.localdate())
    elif state in Status.values:
        rows = rows.filter(status=state)
    for name in ("category", "level"):
        if get.get(name):
            rows = rows.filter(**{name: get[name]})
    for name in ("priority", "department", "institute"):
        if get.get(name, "").isdigit():
            rows = rows.filter(**{name: get[name]})
    if text := get.get("q", "").strip():
        rows = rows.filter(Q(reference__icontains=text) | Q(subject__icontains=text) | Q(details__name__icontains=text))
    return rows


def _with_forwards(user, rows):
    """Adds to each grievance how it reached this person, if it was forwarded."""
    office = office_of(user)
    rows = list(rows)
    for g in rows:
        sent = list(g.forwards.all())
        to_me = [f for f in sent if (f.office == office and (office != "hod" or f.department_id == user.department_id)) or (
            user.is_admin and f.office in ("director", "chairman"))]
        g.sent = to_me[-1] if to_me else None
        g.waits = any(f.acted_on is None for f in to_me) and g.is_open
        g.sent_names = " and ".join(dict.fromkeys(f.name for f in to_me))
        g.last_sent = sent[-1] if sent else None
    return rows


def tabs_of(user):
    """[key, title, rows] for each kind of grievance this office handles."""
    rows = handled_by(user)
    places = Q(office__in=["director", "chairman"]) if user.is_admin else sent_to(user)
    sent = rows.filter(pk__in=Forward.objects.filter(places).order_by().values("grievance"))
    if user.is_hod:
        return [("departmental", "Departmental", rows.filter(level=Level.DEPARTMENT, department_id=user.department_id)), ("forwarded", "Forwarded to you", sent)]
    return [("forwarded", "Forwarded to you", sent), ("institutional", "Institutional", rows.filter(level=Level.INSTITUTE)),
            ("departmental", "Departmental", rows.filter(level=Level.DEPARTMENT))]


def inbox(request):
    """The list of an office, in separate tabs so that forwarded and institutional grievances do not drown in departmental ones."""
    user = request.user
    tabs = [{"key": key, "title": title, "rows": rows, "open": rows.filter(status__in=OPEN).count()} for key, title, rows in tabs_of(user)]
    waiting = set(waiting_forwards(user).values_list("pk", flat=True))
    default = "forwarded" if waiting else "departmental" if user.is_hod else "institutional"
    tab = next((t for t in tabs if t["key"] == request.GET.get("tab", default)), tabs[0])
    rows = _sorted(_filtered(tab["rows"], request.GET)).prefetch_related("forwards__department", "forwards__event")
    page = paginate(request, rows)
    page.object_list = _with_forwards(user, page.object_list)
    if tab["key"] == "forwarded":  # those that still wait come first
        page.object_list.sort(key=lambda g: not g.waits)
    everything = handled_by(user).filter(status__in=OPEN)
    return _page(request, "inbox", tabs=tabs, tab=tab, page=page, waiting=len(waiting), state=request.GET.get("state", "open"),
                 facts={"open": everything.count(), "overdue": everything.filter(due_on__lt=timezone.localdate()).count(),
                        "urgent": everything.filter(priority=Priority.URGENT).count(), "new": everything.filter(status__in=["submitted", "reopened"]).count()},
                 categories=[c for c in CATEGORIES if tab["key"] == "forwarded" or {"institutional": "institute", "departmental": "department"}[tab["key"]] in c.levels],
                 priorities=Priority.choices, statuses=Status.choices,
                 departments=user.institute.departments.all() if user.is_hoi and tab["key"] != "institutional" else [],
                 institutes=user.organization.institutes.filter(is_active=True) if user.is_admin else [])


def _handler_page(request, grievance, status_form=None, forward_form=None):
    user = request.user
    places = destinations(user, grievance) if may_change(user, grievance) else []
    _with_forwards(user, [grievance])
    return _page(request, "handle", **_context(
        grievance, HANDLER, offices=offices_so_far(grievance) if office_of(user) != "hod" else [], places=places, may_change=may_change(user, grievance),
        status_form=status_form or StatusForm(grievance=grievance, prefix="status"), forward_form=forward_form or ForwardForm(places=places, grievance=grievance, prefix="forward"),
        chosen=forward_form["to"].value() or [] if forward_form else [], tab="forward" if forward_form else "status"))


def _to_handle(request, pk):
    grievance, role = find(request.user, pk)
    if role != HANDLER or not may_change(request.user, grievance):
        raise PermissionDenied
    return grievance


@login_required
@require_POST
def status(request, pk):
    grievance = _to_handle(request, pk)
    form = StatusForm(request.POST, request.FILES, grievance=grievance, prefix="status")
    if not form.is_valid():
        return _handler_page(request, grievance, status_form=form)
    data = form.cleaned_data
    changed = data["status"] != grievance.status
    grievance = services.change_status(request.user, grievance, data["status"], data["remark"], data["files"], data["priority"], data["shared"])
    messages.success(request, f"The status is now: {grievance.get_status_display()}." if changed else "Your remark is added.")
    return redirect(grievance)


@login_required
@require_POST
def forward(request, pk):
    grievance = _to_handle(request, pk)
    form = ForwardForm(request.POST, request.FILES, places=destinations(request.user, grievance), grievance=grievance, prefix="forward")
    if not form.is_valid():
        return _handler_page(request, grievance, forward_form=form)
    data = form.cleaned_data
    services.forward(request.user, grievance, data["to"], data["remark"], data["files"], data["priority"], data["shared"])
    messages.success(request, "The grievance is forwarded.")
    return redirect(grievance)


# ---------------------------------------------------------------- how well it works

def _performance(request):
    """The chosen rows and figures. Faculty see the figures of their institute without small groups."""
    user, get = request.user, request.GET
    office = office_of(user)
    if office:
        rows = handled_by(user)
    elif user.is_employee:
        rows = Grievance.objects.filter(institute=user.institute)
    else:
        raise PermissionDenied
    periods = stats.periods(rows)
    period = get.get("period") if get.get("period") in dict(periods) else "recent"
    chosen = stats.in_period(rows, period)
    institutes = list(user.organization.institutes.filter(is_active=True)) if user.is_admin else []
    departments, place = [], user.belongs_to.name
    by = "institute" if user.is_admin else "department" if office == "hoi" else None
    institute = next((i for i in institutes if str(i.pk) == get.get("institute")), None)
    if institute:
        chosen, by, place = chosen.filter(institute=institute), "department", institute.name
    if office == "hoi" or institute:
        departments = list((institute or user.institute).departments.all())
    department = next((d for d in departments if str(d.pk) == get.get("department")), None)
    if department:
        chosen, by, place = chosen.filter(department=department), None, f"{place}, {department.name}"
    if office == "hod":
        place = f"{place}, {user.department.name}"
    level = get.get("level") if get.get("level") in Level.values else ""
    if level:
        chosen = chosen.filter(level=level)
    return {"data": stats.report(chosen, by, private=bool(office)), "periods": periods, "period": period, "period_text": dict(periods)[period], "level": level, "levels": Level.choices,
            "institutes": institutes, "departments": departments, "institute": institute, "department": department, "place": place, "by": by,
            "rows": chosen, "level_text": Level(level).label if level else "Departmental and institutional"}


@login_required
def performance(request):
    return _page(request, "performance", **_performance(request))


@login_required
def performance_pdf(request):
    found = _performance(request)
    owner = found["institute"] or request.user.belongs_to
    return send_file(pdf.performance_pdf(owner, found), safe_name("Grievance-Report", found["place"], found["period"]) + ".pdf", "application/pdf")


@login_required
def register(request):
    """All grievances this office may read, as an Excel file."""
    if not office_of(request.user):
        raise PermissionDenied
    rows = _filtered(handled_by(request.user), {**request.GET.dict(), "state": request.GET.get("state", "all")})
    return send_file(excel.build(rows), safe_name("Grievance-Register", timezone.localdate()) + ".xlsx", XLSX)


def panel(user):
    """The short summary on a person's dashboard."""
    office = office_of(user)
    if office:
        rows = handled_by(user).filter(status__in=OPEN)
        return {"office": office, "waiting": waiting_forwards(user).count(), "count": waiting_count(user), "institutional": rows.filter(level=Level.INSTITUTE).count(),
                "departmental": rows.filter(level=Level.DEPARTMENT).count(), "overdue": rows.filter(due_on__lt=timezone.localdate()).count()}
    if may_submit(user):
        return {"office": "", **_figures(user.grievances.all()), "latest": user.grievances.all()[:3],
                "about": user.grievances_about.filter(status__in=OPEN).count() if user.is_employee else 0}
    return None
