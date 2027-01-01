"""Pages of the program exit app. The common ones are in core/feedback/site.py."""
from core.feedback.site import FeedbackSite
from program_exit_feedback import models
from program_exit_feedback.forms import ProgramExitSettingsForm
from program_exit_feedback.sample_form import sample_schema


class ProgramExitFeedback(FeedbackSite):
    key = "program_exit_feedback"
    models = models
    settings_form = ProgramExitSettingsForm
    default_title = "Program Exit Feedback Form"
    sample = sample_schema
    faculty_read = True
    signatures = ("Course Coordinator", "HoD")
    report_signatures = ("Program Coordinator", "HoD")

    def form_details(self, form, target):
        return [("Programme", form.programme), ("Batch", form.batch), ("Academic Year", form.academic_year)]


site = ProgramExitFeedback()
