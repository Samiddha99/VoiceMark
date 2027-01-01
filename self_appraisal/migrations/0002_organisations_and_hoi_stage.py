"""The yearly appraisal belongs to the organisation, and the Head of Institute gets a review stage of their own."""
import django.db.models.deletion
from django.db import migrations, models

HOI = {"key": "hoi", "label": "Recommendation of the Head of the Institute", "short": "Head of Institute", "enabled": True}


def convert(apps, schema_editor):
    Cycle, Review = apps.get_model("self_appraisal", "AppraisalCycle"), apps.get_model("self_appraisal", "Review")
    for cycle in Cycle.objects.select_related("institute"):
        cycle.organization_id = cycle.institute.organization_id
        # The Head of Institute used to sign as "Director". Those remarks move to the new stage.
        moved = Review.objects.filter(submission__cycle=cycle, stage="director", recorded_by__authority="hoi").update(stage="hoi")
        if not any(s.get("key") == "hoi" for s in cycle.stages):
            stage = {**HOI, "enabled": cycle.status != "closed" or bool(moved)}
            at = next((i for i, s in enumerate(cycle.stages) if s.get("key") == "director"), len(cycle.stages))
            cycle.stages = [*cycle.stages[:at], stage, *cycle.stages[at:]]
        cycle.save(update_fields=["organization", "stages"])


class Migration(migrations.Migration):

    dependencies = [("self_appraisal", "0001_initial"), ("core", "0007_organisations_and_institutes")]

    operations = [
        migrations.RemoveConstraint("appraisalcycle", "one_cycle_per_year"),
        migrations.RenameField("appraisalcycle", "organization", "institute"),
        migrations.AlterField("appraisalcycle", "institute", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="core.institute")),
        migrations.AddField("appraisalcycle", "organization", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="cycles", to="core.organization")),
        migrations.RunPython(convert, migrations.RunPython.noop),
    ]
