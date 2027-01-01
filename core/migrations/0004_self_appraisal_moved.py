"""Last step of the move: core forgets the self-appraisal models, which self_appraisal now owns."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("core", "0003_rename_self_appraisal_tables"), ("self_appraisal", "0001_initial")]
    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[migrations.DeleteModel(name) for name in ("Review", "Attachment", "Submission", "AppraisalCycle")],
        ),
    ]
