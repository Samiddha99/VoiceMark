from django.db import migrations, models


def everyone(apps, schema_editor):
    """Until now a form went to the faculty of every institute of the organisation. Keep it that way for those already made."""
    Institute = apps.get_model("core", "Institute")
    for cycle in apps.get_model("self_appraisal", "AppraisalCycle").objects.defer("schema", "stages"):
        cycle.institutes.set(Institute.objects.filter(organization_id=cycle.organization_id))


class Migration(migrations.Migration):

    dependencies = [("core", "0008_finish_organisations"), ("self_appraisal", "0003_finish_organisations")]

    operations = [
        migrations.AddField("appraisalcycle", "institutes", models.ManyToManyField(
            help_text="Only the faculty of these institutes get the form.", related_name="cycles", to="core.institute")),
        migrations.RunPython(everyone, migrations.RunPython.noop),
        # An institute still has one form for each year. That is checked where the institutes are chosen.
        migrations.RemoveConstraint("appraisalcycle", "one_cycle_per_year"),
    ]
