"""Printed forms, responses and reports of the feedback apps, in the same plain style as the self-appraisal."""
import io
import zipfile

from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import CondPageBreak, Flowable, HRFlowable, KeepTogether, Spacer, Table, TableStyle

from core import schema as sc
from core.feedback import paper, results
from core.services.pdf import INK, WIDTH, P, _answer, document, flow_text, grid, heading, letterhead, load_fonts, rule, safe_name, section_flow


def _heading(form, title=None):
    return heading(form.institute, title or form.title, f"(For the Academic Year {form.academic_year})")


def _boxed(pairs, blank=False):
    """Label and value pairs in a ruled box, two pairs on each line when they are short. Only a blank form shows empty boxes."""
    if not blank:
        pairs = [(label, value) for label, value in pairs if value not in ("", None)]
    lines, waiting = [], None
    for label, value in pairs:
        long = len(str(value or "")) > 34 or len(label) > 24
        if long:
            if waiting:
                lines.append(waiting + ["", ""])
                waiting = None
            lines.append([P(f"{label}\u00a0:", "head"), P(value, "cell"), "", ""])
        elif waiting:
            lines.append(waiting + [P(f"{label}\u00a0:", "head"), P(value, "cell")])
            waiting = None
        else:
            waiting = [P(f"{label}\u00a0:", "head"), P(value, "cell")]
    if waiting:
        lines.append(waiting + ["", ""])
    style = [("BOX", (0, 0), (-1, -1), 0.9, INK), ("INNERGRID", (0, 0), (-1, -1), 0.5, INK), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    style += [("SPAN", (1, i), (3, i)) for i, line in enumerate(lines) if line[2] == ""]
    widths = [38 * mm, 53 * mm, 39 * mm, WIDTH - 130 * mm]
    return Table(lines, hAlign="LEFT", colWidths=widths, style=TableStyle(style))


def _signatures(names):
    if not names:
        return []
    lines = [P(f"Signature of {'the ' if name[0].islower() else ''}{name}", "place") for name in names]
    if len(names) == 1:
        cells, widths = [["", lines[0]]], [WIDTH * 0.62, WIDTH * 0.38]
        style = [("LINEABOVE", (1, 0), (1, 0), 0.5, INK)]
    else:
        cells, widths = [[lines[0], "", lines[1]]], [WIDTH * 0.38, WIDTH * 0.24, WIDTH * 0.38]
        style = [("LINEABOVE", (0, 0), (0, 0), 0.5, INK), ("LINEABOVE", (2, 0), (2, 0), 0.5, INK)]
    return [KeepTogether([Spacer(1, 32), Table(cells, colWidths=widths, hAlign="LEFT", style=TableStyle(style))])]


def _person(site, response):
    if response is None:
        return [(label, "") for _, label in site.person_labels()]
    if response.is_anonymous:
        rows = [("Name", "Anonymous")]
        return rows + ([("Department", response.department.name)] if response.department and not response.form.department_id else [])
    if getattr(response, "hidden", False):
        return [("Name", "Hidden, because this response is about your own course")]
    return [(label, response.details.get(key, "")) for key, label in site.person_labels()]


# ---- the layout of the institute's printed forms, see core/feedback/paper.py

class _Option(Flowable):
    """A box to tick with its text beside it. Times New Roman has no such sign, so the box is drawn."""

    BOX, GAP = 7.2, 4

    def __init__(self, text, picked):
        super().__init__()
        self.words, self.picked = P(text, "cell"), picked

    def wrap(self, width, height):
        _, self.height = self.words.wrap(width - self.BOX - self.GAP, height)
        self.width = width
        return width, self.height

    def draw(self):
        self.words.drawOn(self.canv, self.BOX + self.GAP, 0)
        bottom = self.height - self.words.style.leading + 2.4
        self.canv.setStrokeColor(INK)
        self.canv.setLineWidth(0.7)
        self.canv.rect(0, bottom, self.BOX, self.BOX)
        if self.picked:
            self.canv.setLineWidth(1.5)
            self.canv.lines([(1.4, bottom + 3.8, 3.1, bottom + 1.6), (3.1, bottom + 1.6, 6.6, bottom + 7.4)])


def _bare(cells, widths, gap=0):
    return Table(cells, colWidths=widths, hAlign="LEFT", style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), gap), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))


RULED = [("GRID", (0, 0), (-1, -1), 0.5, INK), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
         ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]


def _paper_part(part, blank):
    """A.1, A.2: two labelled boxes on a line, or one that takes the whole width."""
    widths = [WIDTH * share for share in (.237, .344, .161, .258)]
    rows, style = [], list(RULED)
    for i, line in enumerate(part["lines"]):
        row = []
        for box in line:
            room = widths[1] if len(line) > 1 else sum(widths[1:])
            if box["options"]:
                sizes = [stringWidth(o["text"], "Portal", 10.5) + 30 for o in box["options"]]
                scale = min(1, (room - 8) / sum(sizes))
                value = _bare([[_Option(o["text"], o["picked"]) for o in box["options"]]], [s * scale for s in sizes])
            else:
                value = P(box["value"], "cell")
            row += [P(box["label"], "head"), value]
        if len(line) == 1:
            row += ["", ""]
            style.append(("SPAN", (1, i), (3, i)))
        rows.append(row)
    title = f"{part['mark']} {part['title']}" + (" (Optional, skip it if you like to give anonymous feedback)" if part["optional"] and blank else "")
    return [P(title, "section", spaceBefore=8, spaceAfter=4), Table(rows, colWidths=widths, hAlign="LEFT", style=TableStyle(style))]


def _paper_questions(rated, blank):
    """Part B: one table with a line for each section, and the choices of a question side by side."""
    first = 11 * mm
    room = WIDTH - first
    rows, style = [], list(RULED)
    for section in rated:
        style += [("SPAN", (0, len(rows)), (1, len(rows))), ("NOSPLIT", (0, len(rows)), (0, len(rows) + 1))]
        title = [P(f"{section['number']}. {section['title']}", "head")]
        rows.append([title + ([P(section["note"], "cell")] if section["note"] else []), ""])
        for question in section["questions"]:
            content = [P(question["label"], "head", fontSize=11, leading=13)]
            if question["options"]:
                boxes = [_Option(o["text"], o["picked"]) for o in question["options"]]
                columns = 5 if len(boxes) > 5 else len(boxes)
                boxes += [""] * (-len(boxes) % columns)
                content.append(_bare([boxes[i:i + columns] for i in range(0, len(boxes), columns)], [(room - 8) / columns] * columns, gap=3))
            else:
                content += _answer(question["item"], blank)
            rows.append([P(f"{'*' if question['required'] else ''}{question['number']}", "markhead", fontSize=11), content])
    return Table(rows, colWidths=[first, room], hAlign="LEFT", style=TableStyle(style))


def _paper(site, form, parts, sections, blank):
    rated, rest = paper.questionnaire(sections)
    flow = [P(form.title.upper(), "title", fontSize=14, spaceBefore=0, spaceAfter=2)]
    if blank and form.instructions:
        flow += flow_text(form.instructions)
    for each in parts:
        flow += _paper_part(each, blank)
    if rated:
        # The table may run over to the next page, so its title only needs room for the first questions.
        flow += [CondPageBreak(55 * mm), P(f"B. {site.part_b}", "section", spaceBefore=8, keepWithNext=0), P(paper.NOTE, "note", spaceAfter=4), _paper_questions(rated, blank)]
    for section in rest:
        flow += [CondPageBreak(30 * mm), P(f"{section['mark']} {section['title']}", "section", spaceBefore=9, spaceAfter=3)]
        for item in section["items"]:
            if not item["repeats_title"]:
                flow.append(P(item["label"], "label"))
            if blank and item["type"] == "longtext":  # dotted lines to write on
                flow += [HRFlowable(width="100%", thickness=0.8, color=INK, spaceBefore=17, spaceAfter=0, dash=(1, 2)) for _ in range(3)]
            else:
                flow += _answer(item, blank)
    if site.signatures:
        line = Table([["", P(f"Signature of {site.signatures[0]}", "head", alignment=1)]], colWidths=[WIDTH - 58 * mm, 58 * mm], hAlign="LEFT",
                     style=TableStyle([("LINEABOVE", (1, 0), (1, 0), 0.5, INK)]))
        flow.append(KeepTogether([Spacer(1, 40), line]))
    return document(flow, f"{form.title} {form.academic_year}", form.institute.name, f"{form.title}, {form.academic_year}", head=letterhead(form.institute))


def response_pdf(site, response):
    load_fonts()
    if site.part_b:
        details = {"name": "Anonymous"} if response.is_anonymous else response.details
        return _paper(site, response.form, site.paper_parts(response.form, details, response.when, response.department),
                      sc.readable(response.schema_snapshot, response.answers), False)
    form, target = response.form, response.form.target(response.target)
    who = "Student Details" if site.respondent == "student" else "Alumni Details"
    flow = _heading(form) + [P("Programme and Course Details" if site.respondent == "student" else "Programme Details", "label")]
    flow += [_boxed([*site.form_details(form, target), ("Date", response.when)]),
             P(who, "label", spaceBefore=8), _boxed(_person(site, response)), Spacer(1, 4)]
    for section in sc.readable(response.schema_snapshot, response.answers):
        flow += section_flow(section, False)
    flow += [rule()] + _signatures(site.signatures)
    return document(flow, f"{form.title} {form.academic_year}", form.institute.name, f"{form.title}, {form.academic_year}")


def blank_pdf(site, form):
    load_fonts()
    if site.part_b:
        return _paper(site, form, site.paper_parts(form, {}, department=form.department), sc.readable(form.schema, {}), True)
    flow = _heading(form)
    if form.instructions:
        flow += flow_text(form.instructions) + [Spacer(1, 4)]
    targets = form.targets()
    target = targets[0] if len(targets) == 1 else None
    flow += [P("Programme and Course Details" if site.respondent == "student" else "Programme Details", "label"),
             _boxed([*site.form_details(form, target), ("Date", "")], blank=True),
             P("Student Details" if site.respondent == "student" else "Alumni Details", "label", spaceBefore=8)]
    if form.allow_anonymous:
        flow.append(P("Optional. Leave it empty to give anonymous feedback.", "note"))
    flow += [_boxed(_person(site, None), blank=True), Spacer(1, 4)]
    for section in sc.readable(form.schema, {}):
        flow += section_flow(section, True)
    flow += [rule()] + _signatures(site.signatures)
    return document(flow, f"{form.title} {form.academic_year}", form.institute.name, f"{form.title}, {form.academic_year}")


def _title(text):
    """A heading above a table that may run over to the next page. It needs room for a few rows, not for the whole table."""
    return [CondPageBreak(48 * mm), P(text, "section", spaceBefore=10, spaceAfter=3, keepWithNext=0)]


def _meaning(rating):
    """5 – Very well, 4 – Well, … or nothing when the choices are only numbers."""
    if all(label.isdigit() for label in rating["labels"]):
        return ""
    return ", ".join(f"{rating['max'] - i}\u00a0\u2013\u00a0{label}" for i, label in enumerate(rating["labels"]))


def _shares(rating):
    total = rating["answers"]
    return [f"{count} ({round(100 * count / total)}%)" if total else "0" for count in rating["counts"]]


def report_pdf(site, form, responses, held, target):
    """The result of a form: who answered, average of each question, attainment, comments and action taken."""
    load_fonts()
    summary = results.summarise(form, responses)
    reached = results.attainment(form, summary)
    average = f"{summary['overall']} out of 5" if summary["overall"] is not None else "No ratings yet"
    details = [*site.form_details(form, target), ("Asked", form.asked), ("Answered", f"{form.answered} ({form.percent}%)"),
               ("Overall average", average), ("Published", sc.display_time(form.published_at)),
               ("Open", f"{form.opens_on:%d %b %Y} to {form.closes_on:%d %b %Y}")]
    if responses:
        ordered = sorted(responses, key=results.moment)
        details += [("First response", ordered[0].when), ("Last response", ordered[-1].when)]
    details.append(("Report prepared", sc.display_time(timezone.now())))
    flow = _heading(form, f"{form.title}: Analysis Report") + [_boxed(details)]
    if held:
        flow.append(P(f"{held} anonymous response{'s are' if held != 1 else ' is'} not included, because the group is too small "
                      "to stay anonymous.", "body", spaceBefore=6))
    comparison = site.comparison(form, responses) if target is None else []
    if comparison:
        flow.append(P("Average of each course", "section", spaceBefore=10, spaceAfter=4))
        rows = [[P(h, "head") for h in ("Course", "Faculty", "Responses", "Average")]]
        rows += [[P(r["label"], "cell"), P(r["detail"], "cell"), P(r["answers"], "mark"), P(r["average"], "mark")] for r in comparison]
        flow.append(grid(rows, [WIDTH * 0.4, WIDTH * 0.28, WIDTH * 0.16, WIDTH * 0.16]))
    # One table for each section. Each score has a column; what the scores mean is written once, or with each question.
    tables = []
    for rating in summary["ratings"]:
        if not tables or tables[-1][0]["section"] != rating["section"] or tables[-1][0]["max"] != rating["max"]:
            tables.append([])
        tables[-1].append(rating)
    title = None
    for table in tables:
        first, steps = table[0], table[0]["max"]
        if first["section"] != title:
            title = first["section"]
            flow += _title(title)
        same = all(r["labels"] == first["labels"] for r in table)
        if same and _meaning(first):
            flow.append(P(f"Rating Scale: {_meaning(first)}.", "cell", spaceAfter=4))
        narrow, last = min(16.5 * mm, WIDTH * 0.48 / steps), 18 * mm
        rows = [[P("No.", "head"), P("Question", "head")] + [P(steps - i, "markhead") for i in range(steps)] + [P("Average", "markhead", fontSize=10)]]
        for rating in table:
            question = [P(rating["label"], "cell", fontSize=10.5, leading=12.5)]
            if not same and _meaning(rating):
                question.append(P(_meaning(rating), "cell", fontSize=9.5, leading=11.5))
            rows.append([P(rating["code"], "cell"), question] + [P(s, "mark", fontSize=9.5, leading=12) for s in _shares(rating)]
                        + [P("" if rating["average"] is None else f"{rating['average']:.2f}", "mark")])
        flow += [grid(rows, [13 * mm, WIDTH - 13 * mm - narrow * steps - last] + [narrow] * steps + [last]), Spacer(1, 4)]
    if reached and reached["rows"]:
        flow += _title("Indirect attainment")
        flow.append(P(form.rule_text, "body", spaceAfter=4))
        rows = [[P(h, "head") for h in ("Outcome", "Statement", "Average", "Reached", "Level")]]
        rows += [[P(r["code"], "cell"), P(r["label"], "cell"), P(r["average"], "mark"), P(f"{r['reached']} of {r['answers']} ({r['share']}%)", "mark"),
                  P(r["level"], "mark")] for r in reached["rows"]]
        rows.append(["", P("Average attainment level", "head"), "", "", P(reached["average_level"], "markhead")])
        flow.append(grid(rows, [18 * mm, WIDTH - 88 * mm, 18 * mm, 36 * mm, 16 * mm], total=True))
    for choice in summary["choices"]:
        flow.append(P(choice["label"], "label"))
        flow.append(P(", ".join(f"{o['label']}: {o['count']}" for o in choice["options"])))
    for group in summary["comments"]:
        flow.append(P(group["label"], "section", spaceBefore=10))
        texts = [item["text"] for item in group["items"]]
        if not texts:
            flow.append(P("Nobody wrote anything here."))
        for i, text in enumerate(texts, 1):
            flow += flow_text(f"{i}. {text}")
    if form.action_taken:
        flow.append(P("Action taken", "section", spaceBefore=10))
        flow += flow_text(form.action_taken)
    flow += _signatures(site.report_signatures if hasattr(site, "report_signatures") else ("HoD", "Head of Institute"))
    return document(flow, f"{form.title} {form.academic_year}: Report", form.institute.name, f"{form.title}, {form.academic_year}, {form.audience_text}")


def response_name(site, response):
    form = response.form
    target = form.target(response.target)
    who = f"Anonymous-{str(response.pk)[:8]}" if response.is_anonymous or getattr(response, "hidden", False) else "-".join(
        p for p in (response.details.get("roll_no", ""), response.details.get("name", "")) if p)
    return safe_name(site.key.replace("_", "-"), form.academic_year, getattr(target, "code", ""), who) + ".pdf"


def zip_of(site, responses):
    buffer, used = io.BytesIO(), set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for response in responses:
            name = response_name(site, response)
            if name in used:
                name = f"{name[:-4]}-{str(response.pk)[:8]}.pdf"
            used.add(name)
            archive.writestr(name, response_pdf(site, response))
    return buffer.getvalue()
