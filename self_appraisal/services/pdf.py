"""The self-appraisal as a printable PDF, laid out like the institute's paper form."""
import io
import zipfile

from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle

from core import schema as sc
from core.services.pdf import INK, WIDTH, P, document, flow_text, heading, load_fonts, rule, safe_name, section_flow, signature


def _profile(profile):
    def pair(label, value):
        return P(f"{label} :", "head"), P(value, "cell")

    rows = [
        [*pair("Name", profile.get("name")), *pair("Date of Joining", sc.display_date(profile.get("date_of_joining")))],
        [*pair("Designation", profile.get("designation")), *pair("Date of Birth", sc.display_date(profile.get("date_of_birth")))],
        [*pair("Department", profile.get("department")), *pair("Qualification", profile.get("qualification"))],
        [*pair("Contact No.", profile.get("contact_no")), *pair("Experiences", profile.get("experience"))],
        [*pair("Employee Code", profile.get("employee_code")), *pair("Email", profile.get("email"))],
    ]
    table = Table(rows, hAlign="LEFT", colWidths=[34 * mm, WIDTH / 2 - 34 * mm, 34 * mm, WIDTH / 2 - 34 * mm])
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.9, INK), ("LINEBEFORE", (2, 0), (2, -1), 0.5, INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _build(cycle, institute, profile, sections, signed="", stages=(), footer="", blank=False):
    load_fonts()
    flow = heading(institute, cycle.title, f"(For the Academic Year {cycle.academic_year})") + [_profile(profile)]
    for section in sections:
        flow += section_flow(section, blank)
    flow += [rule(),
             KeepTogether([Spacer(1, 34), signature(["Signature of the faculty member", signed])])]
    for stage in stages:
        review = stage.get("review") if stage.get("done") else None
        block = [Spacer(1, 10), P(f"{stage['label']} :", "label")]
        if review:
            flow += block + flow_text(review.remark)
            block = [Spacer(1, 26), signature([review.signed_name, f"Date: {review.signed_on:%d %b %Y}"])]
        else:
            block += [Spacer(1, 58), signature(["Signature and date"])]
        flow.append(KeepTogether(block))
    return document(flow, f"{cycle.title} {cycle.academic_year}", profile.get("name") or institute.name, footer)


def submission_pdf(submission, with_remarks=True):
    cycle, profile = submission.cycle, submission.profile
    return _build(
        cycle, submission.user.belongs_to, profile, sc.readable(submission.schema, submission.answers, submission.attachments.all()),
        signed=f"Submitted on {sc.display_time(submission.submitted_at)}" if submission.is_viewable else "Not submitted yet",
        stages=submission.stage_rows() if with_remarks else [],
        footer=f"{profile.get('name', '')} ({profile.get('employee_code', '')}), academic year {cycle.academic_year}",
    )


def blank_pdf(cycle, institute):
    stages = [{**s, "done": False} for s in cycle.active_stages]
    return _build(cycle, institute, {}, sc.readable(cycle.schema, {}), stages=stages, blank=True,
                  footer=f"{cycle.title}, {cycle.academic_year}")


def file_name(submission):
    profile = submission.profile
    return safe_name("Self-Appraisal", submission.cycle.academic_year, profile.get("employee_code", ""), profile.get("name", "")) + ".pdf"


def zip_of(submissions):
    buffer, used = io.BytesIO(), set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for submission in submissions:
            name = file_name(submission)
            if name in used:
                name = f"{name[:-4]}-{submission.pk}.pdf"
            used.add(name)
            archive.writestr(name, submission_pdf(submission))
    return buffer.getvalue()
