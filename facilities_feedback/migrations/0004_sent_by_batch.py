"""Student forms go to a batch, not to a semester. The form keeps whether the odd or the even semester was running."""
from django.db import migrations, models

import facilities_feedback.models
from core.feedback.batches import give_batches


def set_term(apps, schema_editor):
    for form in apps.get_model("facilities_feedback", "FeedbackForm").objects.order_by():
        odd = form.semester % 2 if form.semester else form.opens_on.month >= 7
        form.term = "odd" if odd else "even"
        form.save(update_fields=["term"])


class Migration(migrations.Migration):

    dependencies = [("facilities_feedback", "0003_new_questions"), ("core", "0008_finish_organisations")]

    operations = [
        migrations.AddField(
            "feedbackform", "term",
            models.CharField("semester now running", max_length=4, default=facilities_feedback.models.running_term,
                             choices=[("odd", "Odd semester (1, 3, 5, 7)"), ("even", "Even semester (2, 4, 6, 8)")])),
        migrations.RunPython(give_batches("facilities_feedback"), migrations.RunPython.noop),
        migrations.RunPython(set_term, migrations.RunPython.noop),
        migrations.RemoveField("feedbackform", "semester"),
    ]
