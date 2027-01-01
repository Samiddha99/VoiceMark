"""An organisation now runs one or more institutes. Until here one table stood for both.

Every earlier record becomes an organisation with one institute of the same name. A record that has only an
administrator, and no departments or people, becomes an organisation without institutes (see 0008).
"""

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

import core.models

SAME = ["name", "address", "city", "state", "pincode", "phone", "email", "website", "logo"]


def split(apps, schema_editor):
    Organization, Institute = apps.get_model("core", "Organization"), apps.get_model("core", "Institute")
    User, Activity = apps.get_model("core", "User"), apps.get_model("core", "ActivityLog")
    for institute in Institute.objects.order_by("pk"):
        organization = Organization.objects.create(**{name: getattr(institute, name) for name in SAME})
        Organization.objects.filter(pk=organization.pk).update(created_at=institute.created_at)
        people = User.objects.filter(institute=institute)
        people.update(organization=organization)
        Activity.objects.filter(institute=institute).update(organization=organization)
        institute.organization = organization
        institute.save(update_fields=["organization"])
        people.filter(role="employee", authority="chairman").update(role="chairman", authority="", institute=None, department=None)
        people.filter(role="admin").update(institute=None)
        Activity.objects.filter(institute=institute, area="appraisal").update(institute=None)
    # "director" used to mean the Head of Institute. The Director is now a person of the organisation.
    User.objects.filter(role="employee", authority="director").update(authority="hoi")


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_institute_short_name"),
        ("self_appraisal", "0001_initial"),
        ("teaching_feedback", "0001_initial"),
        ("facilities_feedback", "0001_initial"),
        ("course_exit_feedback", "0001_initial"),
        ("program_exit_feedback", "0001_initial"),
        ("alumni_feedback", "0001_initial"),
    ]

    operations = [
        migrations.RemoveConstraint("department", "unique_department_name"),
        migrations.RemoveConstraint("user", "unique_employee_code"),
        migrations.RemoveConstraint("user", "unique_roll_no"),
        migrations.RemoveConstraint("user", "unique_alumni_mobile"),
        migrations.RenameModel("Organization", "Institute"),
        migrations.RenameField("department", "organization", "institute"),
        migrations.RenameField("user", "organization", "institute"),
        migrations.RenameField("activitylog", "organization", "institute"),
        migrations.CreateModel(
            name="Organization",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200)),
                ("address", models.CharField(max_length=255)),
                ("city", models.CharField(max_length=80)),
                ("state", models.CharField(max_length=80)),
                ("pincode", models.CharField(max_length=10, validators=[django.core.validators.RegexValidator("^[0-9A-Za-z \\-]{4,10}$", "Enter a valid PIN code.")], verbose_name="PIN code")),
                ("phone", models.CharField(max_length=20, validators=[django.core.validators.RegexValidator("^\\+?[0-9][0-9 \\-]{6,17}$", "Enter a valid contact number, for example 9876543210.")], verbose_name="office phone")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="office email")),
                ("website", models.URLField(blank=True)),
                ("logo", models.ImageField(blank=True, upload_to=core.models.logo_path)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"abstract": False},
        ),
        migrations.AddField("institute", "organization", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="institutes", to="core.organization")),
        migrations.AddField("institute", "is_active", models.BooleanField(default=True)),
        migrations.AddField("user", "organization", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="users", to="core.organization")),
        migrations.AddField("activitylog", "organization", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="activity", to="core.organization")),
        migrations.AlterField("user", "institute", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="users", to="core.institute")),
        migrations.AlterField("activitylog", "institute", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="activity", to="core.institute")),
        migrations.RunPython(split, migrations.RunPython.noop),
    ]
