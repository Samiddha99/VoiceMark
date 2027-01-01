from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [("program_exit_feedback", "0001_initial"), ("core", "0007_organisations_and_institutes")]

    operations = [migrations.RenameField("feedbackform", "organization", "institute")]
