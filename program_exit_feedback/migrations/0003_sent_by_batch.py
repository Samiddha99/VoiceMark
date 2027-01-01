"""Student forms go to a batch, not to a semester."""
from django.db import migrations

from core.feedback.batches import give_batches


class Migration(migrations.Migration):

    dependencies = [("program_exit_feedback", "0002_forms_belong_to_an_institute"), ("core", "0008_finish_organisations")]

    operations = [
        migrations.RunPython(give_batches("program_exit_feedback"), migrations.RunPython.noop),
        migrations.RemoveField("feedbackform", "semester"),
    ]
