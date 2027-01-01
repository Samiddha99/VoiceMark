"""A feedback form's figures, responses and pending people as an Excel workbook."""
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from core import schema as sc
from core.feedback import results
from core.services.faculty_excel import put, style_header, to_bytes


def _fill(sheet, headings, rows, widths):
    sheet.append(headings)
    style_header(sheet, sheet.max_row, len(headings))
    for row in rows:
        r = sheet.max_row + 1
        for c, value in enumerate(row, 1):
            put(sheet.cell(r, c), value).alignment = Alignment(wrap_text=True, vertical="top")
    for i in range(1, len(headings) + 1):
        sheet.column_dimensions[get_column_letter(i)].width = widths[i - 1] if i <= len(widths) else widths[-1]


def build(site, form, responses, held, waiting):
    summary = results.summarise(form, responses)
    targets = {t.pk: t for t in form.targets()}
    book = Workbook()

    sheet = book.active
    sheet.title = "Summary"
    sheet.append([f"{form.title} {form.academic_year}"])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet.append([f"{form.audience_text}. {len(responses)} responses" + (f", {held} anonymous ones held back" if held else "") + "."])
    published = f"Published {sc.display_time(form.published_at)}. " if form.published_at else ""
    sheet.append([f"{published}Open {form.opens_on:%d %b %Y} to {form.closes_on:%d %b %Y}. Exported {sc.display_time(timezone.now())}."])
    sheet.append([])
    steps = max([r["max"] for r in summary["ratings"]] or [5])
    headings = ["No.", "Section", "Question", "Average", "Out of", "Answers"] + [f"Score {n}" for n in range(steps, 0, -1)] + ["Not applicable"]
    rows = [[r["code"], r["section"], r["label"], r["average"], r["max"], r["answers"]] + [None] * (steps - r["max"]) + r["counts"] + [r["na_count"]]
            for r in summary["ratings"]]
    _fill(sheet, headings, rows, [8, 28, 60, 10, 8, 10, 11])
    sheet.freeze_panes = "A6"

    reached = results.attainment(form, summary)
    if reached:
        page = book.create_sheet("Attainment")
        _fill(page, ["Outcome", "Statement", "Average", "Answers", f"Rated {form.target_rating} or more", "Share (%)", "Level"],
              [[r["code"], r["label"], r["average"], r["answers"], r["reached"], r["share"], r["level"]] for r in reached["rows"]],
              [10, 70, 10, 10, 16, 10, 8])
        page.append([None, "Average attainment level", None, None, None, None, reached["average_level"]])
        page.append([])
        page.append([None, form.rule_text])

    page = book.create_sheet("Responses")
    questions = results._questions(form, responses)
    people = site.person_labels()
    several = any(targets)
    headings = ["No."] + (["Course", "Faculty"] if several else []) + [label for _, label in people] + ["Department", "Date", "Time"]
    columns = []
    for _, field in questions:
        if field["type"] == "grid":
            columns += [(field, row) for row in field["rows"]]
            headings += [f"{row['code']} {row['label']}" for row in field["rows"]]
        else:
            columns.append((field, None))
            headings.append(field["label"])
    rows = []
    for i, response in enumerate(responses, 1):
        target = targets.get(response.target)
        line = [i] + ([target.heading, target.detail] if several and target else ["", ""] if several else [])
        line += [response.who if key == "name" else response.details.get(key, "") for key, _ in people]
        time = f"{timezone.localtime(response.submitted_at):%I:%M %p}" if response.has_time else "Not stored" if response.is_anonymous else "Not shown"
        line += [response.department.name if response.department else "", f"{response.submitted_on:%d %b %Y}", time]
        for field, row in columns:
            value = response.answers.get(field["id"])
            if row is not None:
                value = (value or {}).get(row["id"])
            if field["type"] in ("scale", "grid"):
                line.append("N/A" if value == sc.NOT_APPLICABLE else value)
            else:
                line.append(value if field["type"] in ("number", "rating") else sc.as_text(field, value))
        rows.append(line)
    _fill(page, headings, rows, [6] + ([30, 26] if several else []) + [26] * len(people) + [28, 14, 12] + [18])
    page.freeze_panes = "B2"

    page = book.create_sheet("Not answered yet")
    _fill(page, ["University Roll" if site.respondent == "student" else "Email", "Name", "Department", "Contact No"] + (["Course"] if several else []),
          [[p.user.roll_no if site.respondent == "student" else p.user.email or "", p.user.full_name, p.user.department.name if p.user.department else "",
            p.user.contact_no] + ([targets[p.target].heading if p.target in targets else ""] if several else []) for p in waiting],
          [24, 30, 34, 16, 34])
    page.freeze_panes = "A2"
    return to_bytes(book)
