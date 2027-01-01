"""A grievance and the performance report on paper, in the plain academic style of the other apps."""
import textwrap

from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from core import schema as sc
from core.feedback.pdf import _boxed, _signatures, _title
from core.services.pdf import WIDTH, P, document, flow_text, grid, heading, letterhead, load_fonts
from grievance.access import HANDLER
from grievance.models import Event
from grievance.services import DETAIL_LABELS


def _shown(value, unit=""):
    return "\u2013" if value is None else f"{value}{unit}"


def grievance_pdf(g, role, steps):
    load_fonts()
    flow = [P("GRIEVANCE RECORD", "title", fontSize=14, spaceBefore=0, spaceAfter=6)]
    details = [("Reference ID", g.reference), ("Status", g.get_status_display()), ("Level", g.get_level_display()), ("Category", g.get_category_display()),
               ("Department", g.department.name if g.department else ""), ("Submitted on", next((s["event"].when for s in steps), "")),
               ("Date of incident", f"{g.incident_on:%d %b %Y}" if g.incident_on else ""), ("Place", g.place)]
    if role == HANDLER:
        details += [("Priority", g.get_priority_display()), ("To be settled by", f"{g.due_on:%d %b %Y}" if g.due_on else "")]
    details += [("Settled on", f"{g.settled_on:%d %b %Y}" if g.settled_on else ""), ("Satisfaction", f"{g.rating} out of 5" if g.rating else "")]
    who = [("Name", "Anonymous")] if g.is_anonymous else [(label, g.details.get(key, "")) for key, label in DETAIL_LABELS]
    flow += [_boxed(details), P(f"Submitted by ({g.get_submitted_by_display().lower()})", "label", spaceBefore=8), _boxed(who)]
    concerned = [f"{p.full_name}" + (f" ({p.department.short})" if p.department else "") for p in g.concerned.select_related("department")]
    if concerned:
        flow += [P("Faculty concerned", "section", spaceBefore=9), P(", ".join(concerned))]
    flow += [P("Subject", "section", spaceBefore=9), P(g.subject), P("Description", "section", spaceBefore=9), *flow_text(g.description)]
    if g.expected:
        flow += [P("What should be done", "section", spaceBefore=9), *flow_text(g.expected)]
    own = [f.name for f in g.files.all() if f.event.kind == Event.Kind.SUBMITTED]
    if own:
        flow += [P("Files submitted", "section", spaceBefore=9), P(", ".join(own))]
    flow += _title("Timeline")
    rows = [[P(h, "head") for h in ("Date and time", "Step", "By", "Remark")]]
    for s in steps:
        remark = s["remark"] + (("\n" if s["remark"] else "") + "Files: " + ", ".join(f.name for f in s["files"]) if s["files"] else "")
        by = s["by"] + (f", {s['office']}" if s["office"] else "")
        first, *more = textwrap.wrap(remark, 700, replace_whitespace=False, drop_whitespace=False) or [""]  # a row has to fit on a page
        rows.append([P(s["event"].when, "cell"), P(s["title"] + (" (not shown to the person who submitted it)" if s["private"] else ""), "cell"), P(by, "cell"), P(first, "cell")])
        rows += [["", "", "", P(text, "cell")] for text in more]
    flow += [grid(rows, [29 * mm, 42 * mm, 38 * mm, WIDTH - 109 * mm]), Spacer(1, 6), P(f"Printed on {sc.display_time(timezone.now())}.", "cell")]
    return document(flow, g.reference, g.institute.name, g.reference, head=letterhead(g.institute))


HEADS = [("total", "Received", ""), ("open", "Open", ""), ("overdue", "Overdue", ""), ("settled", "Settled", ""), ("in_time_share", "In time", "%"),
         ("first_days", "First action (days)", ""), ("settle_days", "To settle (days)", ""), ("rating", "Rating (of 5)", "")]


def _compared(title, rows, first):
    if not rows:
        return []
    narrow = (WIDTH - 46 * mm) / len(HEADS)
    table = [[P(first, "head")] + [P(text, "markhead", fontSize=9, leading=10.5) for _, text, _ in HEADS]]
    table += [[P(r["name"], "cell")] + [P(_shown(r[key], unit), "mark") for key, _, unit in HEADS] for r in rows]
    return [*_title(title), grid(table, [46 * mm] + [narrow] * len(HEADS))]


def performance_pdf(owner, found):
    load_fonts()
    data, n = found["data"], found["data"]["numbers"]
    flow = heading(owner, "Grievance Redressal System: Performance Report", f"({found['period_text']})")
    flow.append(_boxed([
        ("For", found["place"]), ("Level", found["level_text"]), ("Received", n["total"]), ("Settled", f"{n['settled']} ({_shown(n['settled_share'], '%')})"),
        ("Open", n["open"]), ("Overdue", n["overdue"]), ("Settled in time", _shown(n["in_time_share"], "%")), ("Reopened", _shown(n["reopened_share"], "%")),
        ("First action after", _shown(n["first_days"], " days")), ("Settled after", _shown(n["settle_days"], " days")),
        ("Satisfaction", f"{n['rating']} out of 5 ({n['rated']} ratings)" if n["rated"] else "No ratings yet"), ("Anonymous", _shown(n["anonymous_share"], "%")),
        ("Withdrawn", n["withdrawn"]), ("Report prepared", sc.display_time(timezone.now()))]))
    if data["attention"]:
        flow += [P("Needs attention", "section", spaceBefore=10)] + [P(f"{i}. {text}") for i, text in enumerate(data["attention"], 1)]
    flow += _compared("By level", data["levels"], "Level")
    flow += _compared("By institute" if found["by"] == "institute" else "By department", data["places"], "Institute" if found["by"] == "institute" else "Department")
    flow += _compared("By category", data["categories"], "Category")
    if data["offices"]:
        rows = [[P(h, "head") for h in ("Office", "Forwarded to it", "Waiting now", "Average days to act")]]
        rows += [[P(o["name"], "cell"), P(o["received"], "mark"), P(o["waiting"], "mark"), P(_shown(o["days"]), "mark")] for o in data["offices"]]
        flow += [*_title("Forwarded grievances"), grid(rows, [WIDTH * .4] + [WIDTH * .2] * 3)]
    if data["months"]:
        rows = [[P(h, "head") for h in ("Month", "Received", "Settled")]] + [[P(m["name"], "cell"), P(m["received"], "mark"), P(m["settled"], "mark")] for m in data["months"]]
        flow += [*_title("By month"), grid(rows, [WIDTH * .4, WIDTH * .3, WIDTH * .3])]
    flow += _signatures(("HoD", "Head of Institute") if found["by"] is None else ("Head of Institute", "Director"))
    return document(flow, "Grievance performance report", owner.name, f"Grievance Redressal System, {found['place']}, {found['period_text']}")
