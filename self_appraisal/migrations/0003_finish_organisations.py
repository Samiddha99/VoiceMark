import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("self_appraisal", "0002_organisations_and_hoi_stage")]

    operations = [
        migrations.RemoveField("appraisalcycle", "institute"),
        migrations.AlterField("appraisalcycle", "organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cycles", to="core.organization")),
        migrations.AddConstraint("appraisalcycle", models.UniqueConstraint(
            fields=["organization", "academic_year"], name="one_cycle_per_year",
            violation_error_message="There is already an appraisal for this academic year.")),
    ]
