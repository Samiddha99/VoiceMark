"""The performance of one faculty member on paper."""
from django.utils import timezone
from reportlab.platypus import Spacer

from core import schema as sc
from core.feedback.pdf import _boxed, _signatures, _title
from core.services.pdf import WIDTH, P, document, flow_text, grid, heading, load_fonts


def performance_pdf(person, data):
    load_fonts()
    period = f"Academic Year {data['year']}" if data["year"] else "All academic years"
    flow = heading(person.institute, "Faculty Performance Report: Student Feedback on Teaching", f"({period})")
    flow.append(_boxed([
        ("Name", person.full_name), ("Employee Code", person.employee_code), ("Designation", person.designation), ("Department", person.department.name if person.department else ""),
        ("Courses rated", data["rated"]), ("Responses", data["responses"]), ("Average", f"{data['average']} out of 5" if data["average"] is not None else "No ratings yet"),
        ("Other faculty", f"{data['others']} out of 5" if data["others"] is not None else ""), ("Report prepared", sc.display_time(timezone.now()))]))
    if data["courses"]:
        flow += _title("Courses")
        rows = [[P(h, "head") for h in ("Course", "Class", "Year", "Answered", "Average")]]
        for r in data["courses"]:
            answered = f"{r['answered']} of {r['asked']}" if r["asked"] else r["answered"]
            rows.append([P(r["course"].heading, "cell"), P(r["form"].audience_text, "cell"), P(r["form"].academic_year, "cell"), P(answered, "mark"),
                         P(r["average"], "mark") if r["average"] is not None else P(r["reason"], "cell", fontSize=9, leading=11)])
        flow.append(grid(rows, [WIDTH * share for share in (.33, .27, .12, .13, .15)]))
    for title, first, items in (("By academic year", "Year", data["by_year"] if len(data["by_year"]) > 1 else []), ("By section", "Section", data["sections"])):
        if items:
            flow += _title(title)
            flow.append(grid([[P(first, "head"), P("Average (of 5)", "markhead")]] + [[P(i["name"], "cell"), P(i["average"], "mark")] for i in items], [WIDTH * .78, WIDTH * .22]))
    if data["questions"]:
        flow += _title("By question")
        rows = [[P("Question", "head"), P("Answers", "markhead"), P("Average (of 5)", "markhead")]]
        rows += [[P(q["label"], "cell"), P(q["answers"], "mark"), P(q["average"], "mark")] for q in data["questions"]]
        flow += [grid(rows, [WIDTH * .68, WIDTH * .14, WIDTH * .18]), Spacer(1, 4)]
    if data["comments"]:
        flow.append(P("Comments of students", "section", spaceBefore=10))
        for i, comment in enumerate(data["comments"], 1):
            flow += flow_text(f"{i}. {comment['text']} ({comment['course']}, {comment['year']})")
    flow += _signatures(("HoD", "Head of Institute"))
    return document(flow, f"Performance of {person.full_name}", person.institute.name, f"{person.full_name}, teaching feedback, {period.lower()}")
