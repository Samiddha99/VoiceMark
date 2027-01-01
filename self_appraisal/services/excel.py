"""All submitted forms of one year as an Excel workbook."""
from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from core import schema as sc
from core.services.faculty_excel import put, style_header, to_bytes
from self_appraisal.models import Submission


def _sheet_name(book, name):
    base = "".join(c for c in name if c not in r"[]:*?/\'")[:28].strip() or "Table"
    title, n = base, 2
    while title.lower() in {s.lower() for s in book.sheetnames}:
        title, n = f"{base[:25]} {n}", n + 1
    return title


def build(cycle, people, submissions):
    by_user = {s.user_id: s for s in submissions}
    book = Workbook()
    status = book.active
    status.title = "Status"
    stages = cycle.active_stages
    headings = ["Employee code", "Name", "Institute", "Department", "Designation", "Status", "Submitted on", "Late", "Completed on"] + [
        text for s in stages for text in (s["short"], f"{s['short']} date")]
    status.append(headings)
    style_header(status, 1, len(headings))
    for r, person in enumerate(people, 2):
        form = by_user.get(person.pk)
        values = [person.employee_code, person.full_name, person.institute.short_name, person.department.name if person.department else "",
                  person.designation, form.get_status_display() if form else "Not started",
                  sc.display_time(form.submitted_at) if form and form.is_viewable else "",
                  "Yes" if form and form.is_viewable and form.is_late else "",
                  sc.display_time(form.completed_at) if form and form.status == Submission.Status.COMPLETED else ""]
        rows = {row["key"]: row for row in form.stage_rows()} if form and form.is_viewable else {}
        for stage in stages:
            review = rows[stage["key"]]["review"] if rows.get(stage["key"], {}).get("done") else None
            values += [review.remark, f"{review.signed_on:%d %b %Y}"] if review else ["", ""]
        for c, value in enumerate(values, 1):
            put(status.cell(r, c), value)
    for i, width in enumerate([15, 28, 14, 30, 24, 22, 23, 8, 23] + [40, 14] * len(stages), 1):
        status.column_dimensions[get_column_letter(i)].width = width
    status.freeze_panes = "C2"
    status.auto_filter.ref = status.dimensions

    done = [by_user[p.pk] for p in people if p.pk in by_user and by_user[p.pk].status in Submission.VIEWABLE]
    fields = [f for _, f in sc.iter_fields(cycle.schema)]
    # Questions that were on the form when it was submitted but have since been removed from it.
    known = {f["id"] for f in fields}
    for form in done:
        for _, field in sc.iter_fields(form.schema):
            if field["id"] not in known:
                known.add(field["id"])
                fields.append(field)
    plain = [f for f in fields if f["type"] != "table"]

    answers = book.create_sheet("Answers")
    answers.append(["Employee code", "Name", "Department"] + [f["label"] for f in plain])
    style_header(answers, 1, 3 + len(plain))
    for r, form in enumerate(done, 2):
        profile = form.profile
        own = {f["id"]: f for _, f in sc.iter_fields(form.schema)}
        for c, value in enumerate([profile["employee_code"], profile["name"], profile["department"]], 1):
            put(answers.cell(r, c), value)
        for c, field in enumerate(plain, 4):
            mine, value = own.get(field["id"]), form.answers.get(field["id"])
            if mine and mine["type"] in ("number", "rating"):
                cell_value = value
            else:
                cell_value = sc.as_text(mine, value) if mine else ""
            cell = put(answers.cell(r, c), cell_value)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i in range(1, 4 + len(plain)):
        answers.column_dimensions[get_column_letter(i)].width = [15, 28, 30][i - 1] if i <= 3 else 32
    answers.freeze_panes = "C2"

    for field in (f for f in fields if f["type"] == "table"):
        sheet = book.create_sheet(_sheet_name(book, field["label"]))
        sheet.append(["Employee code", "Name", "Department"] + [c["label"] for c in field["columns"]])
        style_header(sheet, 1, 3 + len(field["columns"]))
        r = 2
        for form in done:
            profile = form.profile
            mine = next((f for _, f in sc.iter_fields(form.schema) if f["id"] == field["id"] and f["type"] == "table"), None)
            types = {c["id"]: c for c in mine["columns"]} if mine else {}
            for row in (form.answers.get(field["id"]) or []) if mine else []:
                values = [profile["employee_code"], profile["name"], profile["department"]]
                for column in field["columns"]:
                    value = row.get(column["id"]) if column["id"] in types else None
                    values.append(sc.display_date(value) if column["type"] == "date" else value)
                for c, value in enumerate(values, 1):
                    put(sheet.cell(r, c), value)
                r += 1
        for i in range(1, 4 + len(field["columns"])):
            sheet.column_dimensions[get_column_letter(i)].width = [15, 28, 30][i - 1] if i <= 3 else 26
        sheet.freeze_panes = "C2"
    return to_bytes(book)
