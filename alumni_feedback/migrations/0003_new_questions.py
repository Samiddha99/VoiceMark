"""The institute changed its form. Forms that nobody has answered yet, and still have the former questions unchanged, get the new ones."""
from django.db import migrations

# The questions of the former form
PARAMETERS = [
    "Relevance of the curriculum to industry requirements and emerging technologies.",
    "Ability to apply engineering knowledge to professional and technical problems.",
    "Development of analytical, problem-solving and research skills.",
    "Ability to design and develop solutions to complex engineering problems.",
    "Competency in using modern engineering tools, programming languages and technologies.",
    "Effectiveness of laboratory work, projects, internships and industrial exposure.",
    "Awareness of societal responsibilities, environmental sustainability and professional ethics.",
    "Development of individual working ability, teamwork and leadership skills.",
    "Development of professional communication and interpersonal skills.",
    "Development of project management, financial awareness and entrepreneurial skills.",
    "Ability to pursue lifelong learning and adapt to technological advancements.",
    "Effectiveness of the programme in supporting employment, higher education and professional growth.",
]


def renew(apps, schema_editor):
    from alumni_feedback.sample_form import sample_schema
    for form in apps.get_model("alumni_feedback", "FeedbackForm").objects.exclude(status="closed").filter(responses=None):
        fields = [field for section in form.schema.get("sections", []) for field in section["fields"]]
        if fields and fields[0]["id"] == "teaching" and [row["label"] for row in fields[0].get("rows", [])] == PARAMETERS:
            form.schema = sample_schema()
            form.save(update_fields=["schema"])


class Migration(migrations.Migration):

    dependencies = [("alumni_feedback", "0002_forms_belong_to_an_institute")]

    operations = [migrations.RunPython(renew, migrations.RunPython.noop)]
