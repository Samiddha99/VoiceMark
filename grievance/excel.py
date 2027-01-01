"""The register of grievances as an Excel workbook: one row for each grievance, and one for each step."""
from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from core.services.faculty_excel import put, style_header, to_bytes
from grievance.models import OFFICES

REGISTER = [
    ("Reference ID", 24, lambda g: g.reference), ("Level", 14, lambda g: g.get_level_display()), ("Institute", 14, lambda g: g.institute.short_name),
    ("Department", 14, lambda g: g.department.short if g.department else ""), ("Category", 30, lambda g: g.get_category_display()), ("Subject", 44, lambda g: g.subject),
    ("Submitted by", 24, lambda g: g.who), ("Student or faculty", 14, lambda g: g.get_submitted_by_display()), ("Submitted on", 14, lambda g: g.submitted_on),
    ("Date of incident", 14, lambda g: g.incident_on), ("Status", 20, lambda g: g.get_status_display()), ("Priority", 11, lambda g: g.get_priority_display()),
    ("To be settled by", 14, lambda g: g.due_on), ("First action on", 14, lambda g: g.first_action_on), ("Settled on", 14, lambda g: g.settled_on),
    ("Days open or taken", 12, lambda g: g.days), ("Overdue", 10, lambda g: "Yes" if g.is_overdue else ""), ("Times reopened", 11, lambda g: g.reopened or ""),
    ("Satisfaction (of 5)", 12, lambda g: g.rating), ("Forwarded to", 26, lambda g: ", ".join(dict.fromkeys(f.name for f in g.forwards.all()))),
]
STEPS = [
    ("Reference ID", 24, lambda e: e.grievance.reference), ("Date and time", 24, lambda e: e.when), ("Step", 42, lambda e: e.title),
    ("By", 26, lambda e: e.actor_name or ("Anonymous" if e.grievance.is_anonymous else "")), ("Office", 20, lambda e: OFFICES.get(e.office, "")),
    ("Remark", 70, lambda e: e.remark),
]


def _fill(sheet, columns, items):
    sheet.append([heading for heading, _, _ in columns])
    style_header(sheet, 1, len(columns))
    for r, item in enumerate(items, 2):
        for c, (_, _, value) in enumerate(columns, 1):
            cell = put(sheet.cell(r, c), value(item))
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if hasattr(cell.value, "year"):
                cell.number_format = "DD-MM-YYYY"
    for i, (_, width, _) in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions


def build(rows):
    rows = list(rows.select_related("institute", "department").prefetch_related("forwards__department", "events"))
    book = Workbook()
    book.active.title = "Register"
    _fill(book.active, REGISTER, rows)
    steps = []
    for g in rows:
        for event in g.events.all():
            event.grievance = g
            steps.append(event)
    _fill(book.create_sheet("Timeline"), STEPS, steps)
    return to_bytes(book)
