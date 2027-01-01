"""First of three steps that move self-appraisal into its own app. The saved records stay in their tables;
only the tables get new names. Next: self_appraisal 0001, then core 0004."""
from django.db import migrations

MODELS = ["appraisalcycle", "submission", "attachment", "review"]


class Migration(migrations.Migration):
    dependencies = [("core", "0002_django_admin")]
    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.AlterModelTable(name, f"self_appraisal_{name}") for name in MODELS],
            state_operations=[],
        ),
    ]
