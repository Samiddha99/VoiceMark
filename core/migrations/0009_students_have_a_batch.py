"""A student's semester changes twice a year, so it is not kept any more. The batch stays the same."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_finish_organisations"),
        # These read the semester once more, to find the batch of existing forms.
        ("teaching_feedback", "0003_sent_by_batch"), ("course_exit_feedback", "0003_sent_by_batch"),
        ("program_exit_feedback", "0003_sent_by_batch"), ("facilities_feedback", "0004_sent_by_batch"),
    ]

    operations = [migrations.RemoveField("user", "semester")]
