"""Pages of the facilities feedback app. The common ones are in core/feedback/site.py."""
from core.feedback.paper import cell, part
from core.feedback.site import FeedbackSite
from facilities_feedback import models
from facilities_feedback.forms import FacilitiesSettingsForm
from facilities_feedback.sample_form import sample_schema


class FacilitiesFeedback(FeedbackSite):
    key = "facilities_feedback"
    models = models
    settings_form = FacilitiesSettingsForm
    default_title = "Student Feedback Form on Institutional Facilities"
    sample = sample_schema
    signatures = ()
    part_b = "Feedback on Institutional Facilities"
    report_signatures = ("Head of Institute",)

    def form_details(self, form, target):
        return [("Programme", form.programme), ("Department", form.department.name if form.department else ""),
                ("Academic Year", form.academic_year)]

    def parts(self, form, details, date="", department=None):
        programme = details.get("programme") or form.programme or (department.name if department else "")
        years = ["1st", "2nd", "3rd", "4th"]
        year, semester = form.study("")  # known without the person when the form is for one batch
        year = str(details.get("year") or year).removeprefix("Year ")
        return [
            part("Programme Details",
                 [cell("Programme", programme)],
                 [cell("Academic Year", form.academic_year), cell("Semester", details.get("semester") or semester, personal=not form.batch)],
                 [cell("Year of Study", years[int(year) - 1] if year in ("1", "2", "3", "4") else year, years, personal=not form.batch), cell("Date", date)]),
            part("Student Details",
                 [cell("University Roll", details.get("roll_no"))],
                 [cell("Name", details.get("name"))], optional=form.allow_anonymous)]

    def person_details(self, person, form=None):
        year, semester = form.study(person.batch) if form else ("", "")
        return [("name", "Name of the Student", person.full_name), ("roll_no", "University Roll No.", person.roll_no),
                ("programme", "Programme", person.programme),
                ("department", "Department of the Student", person.department.name if person.department_id else ""),
                ("batch", "Batch", person.batch),
                ("year", "Year of Study", f"Year {year}" if year else ""), ("semester", "Semester", semester)]


site = FacilitiesFeedback()
