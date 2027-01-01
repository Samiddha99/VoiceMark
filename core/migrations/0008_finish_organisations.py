"""Drops the institutes that were only a registered organisation, and closes the gaps left open in 0007."""
import django.core.validators
import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


def drop_unused(apps, schema_editor):
    Institute = apps.get_model("core", "Institute")
    for institute in Institute.objects.all():
        if not institute.users.exists() and not institute.departments.exists():
            institute.activity.update(institute=None)
            institute.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_organisations_and_institutes"),
        ("self_appraisal", "0003_finish_organisations"),
        ("teaching_feedback", "0002_forms_belong_to_an_institute"),
        ("facilities_feedback", "0002_forms_belong_to_an_institute"),
        ("course_exit_feedback", "0002_forms_belong_to_an_institute"),
        ("program_exit_feedback", "0002_forms_belong_to_an_institute"),
        ("alumni_feedback", "0002_forms_belong_to_an_institute"),
    ]

    operations = [
        migrations.RunPython(drop_unused, migrations.RunPython.noop),
        migrations.AlterModelOptions(
            name='institute',
            options={'ordering': ['name']},
        ),
        migrations.AlterField(
            model_name='activitylog',
            name='organization',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='activity', to='core.organization'),
        ),
        migrations.AlterField(
            model_name='institute',
            name='kind',
            field=models.CharField(choices=[('polytechnic', 'Polytechnic'), ('engineering', 'Engineering college'), ('college', 'General degree college'), ('university', 'University'), ('school', 'School'), ('other', 'Other')], default='polytechnic', max_length=20, verbose_name='type of institute'),
        ),
        migrations.AlterField(
            model_name='institute',
            name='name',
            field=models.CharField(max_length=200),
        ),
        migrations.AlterField(
            model_name='institute',
            name='organization',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='institutes', to='core.organization'),
        ),
        migrations.AlterField(
            model_name='institute',
            name='short_name',
            field=models.CharField(blank=True, help_text='For example DIATM. Leave empty to use the first letters of the name.', max_length=20, validators=[django.core.validators.RegexValidator('^[A-Za-z0-9][A-Za-z0-9-]+$', 'Use letters, digits and hyphens, without spaces.')]),
        ),
        migrations.AlterField(
            model_name='user',
            name='authority',
            field=models.CharField(blank=True, choices=[('', 'None'), ('hod', 'Head of department'), ('hoi', 'Head of Institute')], default='', max_length=10, verbose_name='head of'),
        ),
        migrations.AlterField(
            model_name='user',
            name='organization',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='users', to='core.organization'),
        ),
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.CharField(choices=[('admin', 'Administrator'), ('director', 'Director'), ('chairman', 'Chairman'), ('employee', 'Faculty'), ('student', 'Student'), ('alumni', 'Alumni')], default='employee', max_length=10),
        ),
        migrations.AddConstraint(
            model_name='department',
            constraint=models.UniqueConstraint(models.F('institute'), django.db.models.functions.text.Lower('name'), name='unique_department_name', violation_error_message='A department with this name already exists.'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(models.F('institute'), django.db.models.functions.text.Lower('employee_code'), condition=models.Q(('employee_code', ''), _negated=True), name='unique_employee_code', violation_error_message='This employee code is already in use.'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(models.F('institute'), django.db.models.functions.text.Upper('roll_no'), condition=models.Q(('roll_no', ''), _negated=True), name='unique_roll_no', violation_error_message='This university roll number is already on record.'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(condition=models.Q(('role', 'alumni'), models.Q(('contact_no', ''), _negated=True)), fields=('institute', 'contact_no'), name='unique_alumni_mobile', violation_error_message='This mobile number already belongs to another alumni record.'),
        ),
    ]
