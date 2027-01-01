"""Pages of the alumni feedback app. The common ones are in core/feedback/site.py."""
from alumni_feedback import models
from alumni_feedback.forms import AlumniSettingsForm
from alumni_feedback.sample_form import sample_schema
from core.feedback.paper import cell, part
from core.feedback.site import FeedbackSite
from core.models import User


class AlumniFeedback(FeedbackSite):
    key = "alumni_feedback"
    models = models
    settings_form = AlumniSettingsForm
    default_title = "Alumni Feedback Form"
    respondent = "alumni"
    respondents = "alumni"
    anonymous_by_default = False
    sample = sample_schema
    signatures = ("Alumni",)
    part_b = "Feedback on the Programme"

    def form_details(self, form, target):
        return [("Programme", form.programme), ("Academic Year", form.academic_year)]

    def parts(self, form, details, date="", department=None):
        programme = details.get("programme") or form.programme or (department.name if department else "")
        return [
            part("Programme Details",
                 [cell("Programme", programme)],
                 [cell("Session", details.get("batch"), personal=True), cell("Year of Passing", details.get("passing_year"), personal=True)]),
            part("Alumni Details",
                 [cell("Name of Alumni", details.get("name")), cell("Date", date)],
                 [cell("Present Status", details.get("present_status"), User.Present.values)],
                 [cell("Contact Number", details.get("contact_no"))],
                 [cell("Email ID", details.get("email"))], optional=form.allow_anonymous)]

    def person_details(self, person, form=None):
        return [("name", "Name of Alumni", person.full_name), ("programme", "Programme", person.programme), ("batch", "Session", person.batch),
                ("passing_year", "Year of Passing", person.passing_year or ""), ("present_status", "Present Status", person.present_status),
                ("employer", "Organisation / Institute", person.employer), ("contact_no", "Contact Number", person.contact_no),
                ("email", "Email ID", person.email or "")]


site = AlumniFeedback()
