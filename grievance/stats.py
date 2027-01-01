"""The figures of the performance page, its PDF, and the small panels. All counts come from here."""
import datetime
from collections import Counter

from django.utils import timezone

from core.models import academic_year_of
from grievance.categories import BY_KEY
from grievance.models import OFFICES, OPEN, Level, Status

SMALL = 3  # categories with fewer grievances are put together for readers who do not handle grievances
AGES = [("Up to 7 days", 0, 7), ("8 to 15 days", 8, 15), ("16 to 30 days", 16, 30), ("More than 30 days", 31, 10 ** 6)]
SETTLED_BY_OFFICE = (Status.RESOLVED, Status.CLOSED, Status.REJECTED)


def _average(values, digits=1):
    values = list(values)
    return round(sum(values) / len(values), digits) if values else None


def _percent(part, whole):
    return round(100 * part / whole) if whole else None


def periods(rows):
    """[(value, text)] : the last 12 months, every academic year that has grievances, and everything."""
    days = [d for d in (rows.order_by("submitted_on").values_list("submitted_on", flat=True).first(), timezone.localdate()) if d]
    first, last = (int(academic_year_of(d)[:4]) for d in (days[0], days[-1]))
    years = [f"{y}-{(y + 1) % 100:02d}" for y in range(last, first - 1, -1)]
    return [("recent", "Last 12 months")] + [(y, f"Academic year {y}") for y in years] + [("all", "All time")]


def in_period(rows, period):
    if period == "all":
        return rows
    if period == "recent":
        return rows.filter(submitted_on__gte=_month(timezone.localdate(), -11))
    start = int(period[:4])
    return rows.filter(submitted_on__gte=datetime.date(start, 7, 1), submitted_on__lt=datetime.date(start + 1, 7, 1))


def _month(day, change=0):
    """The first day of a month, so many months later or earlier."""
    number = day.year * 12 + day.month - 1 + change
    return datetime.date(number // 12, number % 12 + 1, 1)


def numbers(rows):
    """The main figures of a list of grievances."""
    settled = [g for g in rows if g.status in SETTLED_BY_OFFICE]
    open_ = [g for g in rows if g.status in OPEN]
    rated = [g.rating for g in rows if g.rating]
    considered = len(settled) + len(open_)
    return {
        "total": len(rows), "open": len(open_), "settled": len(settled), "withdrawn": len(rows) - considered,
        "overdue": sum(g.is_overdue for g in open_), "urgent": sum(g.is_urgent for g in open_), "new": sum(g.status == Status.SUBMITTED for g in open_),
        "settled_share": _percent(len(settled), considered),
        "in_time_share": _percent(sum(bool(g.due_on and g.settled_on <= g.due_on) for g in settled), len(settled)),
        "first_days": _average((g.first_action_on - g.submitted_on).days for g in rows if g.first_action_on),
        "settle_days": _average(g.days for g in settled),
        "reopened_share": _percent(sum(bool(g.reopened) for g in rows), len(rows)),
        "rating": _average(rated), "rated": len(rated),
        "anonymous_share": _percent(sum(g.is_anonymous for g in rows), len(rows)),
    }


def _group(rows, key):
    found = {}
    for g in rows:
        found.setdefault(key(g), []).append(g)
    return found


def _row(name, rows):
    n = numbers(rows)
    return {"name": name, **{k: n[k] for k in ("total", "open", "overdue", "settled", "settled_share", "in_time_share", "first_days", "settle_days", "rating")}}


def report(rows, by=None, private=True):
    """rows: a queryset. by: "institute" or "department" to compare. private=False leaves out what could point to a single case."""
    rows = list(rows.select_related("institute", "department").prefetch_related("forwards"))
    data = {"numbers": numbers(rows)}

    last = _month(timezone.localdate())
    first = max(_month(min((g.submitted_on for g in rows), default=last)), _month(last, -23))
    months = []
    while first <= last:
        months.append(first)
        first = _month(first, 1)
    received, settled = Counter(_month(g.submitted_on) for g in rows), Counter(_month(g.settled_on) for g in rows if g.status in SETTLED_BY_OFFICE)
    data["months"] = [{"name": f"{m:%b %Y}", "received": received[m], "settled": settled[m]} for m in months]

    categories = [_row(BY_KEY[key].label.split(" (")[0], group) for key, group in _group(rows, lambda g: g.category).items()]
    if not private:
        few = [c for c in categories if c["total"] < SMALL]
        if few:
            rest = [g for group in _group(rows, lambda g: g.category).values() if len(group) < SMALL for g in group]
            categories = [c for c in categories if c["total"] >= SMALL] + [_row("Other categories", rest)]
    data["categories"] = sorted(categories, key=lambda c: -c["total"])

    status = Counter(g.status for g in rows)
    data["status"] = [{"name": label, "count": status[value]} for value, label in Status.choices if status[value]]
    waiting = [g for g in rows if g.status in OPEN]
    data["ages"] = [{"name": name, "count": sum(low <= g.days <= high for g in waiting)} for name, low, high in AGES]
    stars = Counter(g.rating for g in rows if g.rating)
    data["ratings"] = [{"name": str(n), "count": stars[n]} for n in range(5, 0, -1)]
    data["levels"] = [_row(label, group) for value, label in Level.choices if (group := [g for g in rows if g.level == value])]

    sent = [f for g in rows for f in g.forwards.all()]
    data["offices"] = [
        {"name": OFFICES[office], "received": len(group), "waiting": sum(f.acted_on is None and f.grievance_id in {g.pk for g in waiting} for f in group),
         "days": _average(f.waiting_days for f in group if f.acted_on)}
        for office in ("hod", "hoi", "director", "chairman") if (group := [f for f in sent if f.office == office])]

    places = []
    if by == "institute":
        places = [_row(group[0].institute.short_name, group) for group in _group(rows, lambda g: g.institute_id).values()]
    elif by == "department":
        places = [_row(group[0].department.short if group[0].department else "Department not given", group)
                  for group in _group(rows, lambda g: g.department_id).values()]
    data["places"] = sorted(places, key=lambda p: p["name"])
    data["attention"] = _attention(rows, data) if private else []
    return data


def _attention(rows, data):
    """Plain sentences about what stands out."""
    n, found = data["numbers"], []

    def many(count, one, more):
        return f"{count} {one if count == 1 else more}"
    if n["overdue"]:
        found.append(many(n["overdue"], "grievance is", "grievances are") + " past the date to be settled by.")
    untouched = sum(g.status == Status.SUBMITTED and g.days > 3 for g in rows)
    if untouched:
        found.append(many(untouched, "grievance has", "grievances have") + " had no action for more than 3 days.")
    for office in data["offices"]:
        if office["waiting"]:
            found.append(many(office["waiting"], "forwarded grievance waits", "forwarded grievances wait") + f" for the {office['name']}.")
    slow = [p for p in data["places"] if p["settled"] >= 3 and p["in_time_share"] is not None and p["in_time_share"] < 60]
    if slow:
        found.append(f"Less than 60% settled in time: {', '.join(p['name'] for p in slow)}.")
    if n["rated"] >= 3 and n["rating"] < 3:
        found.append(f"Satisfaction is low: {n['rating']} out of 5.")
    return found
