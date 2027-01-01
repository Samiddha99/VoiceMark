"""The institute changed its form. Forms that nobody has answered yet, and still have the former questions unchanged, get the new ones."""
from django.db import migrations

# The questions of the former form
PARAMETERS = [
    "Adequacy and quality of classrooms, furniture, lighting, ventilation and ICT facilities.",
    "Availability, adequacy and maintenance of laboratories, equipment and technical support.",
    "Availability of computing facilities, internet connectivity, Wi-Fi and software resources.",
    "Availability of library books, journals, digital resources and reading facilities.",
    "Cleanliness and maintenance of the campus, classrooms and washrooms.",
    "Availability and quality of drinking water, canteen and cafeteria facilities.",
    "Adequacy of sports, recreational and extracurricular activity facilities.",
    "Effectiveness of campus security, fire safety, medical and first-aid facilities.",
    "Availability and quality of hostel and transportation facilities, wherever applicable.",
    "Effectiveness of training, placement, career guidance and entrepreneurship support facilities.",
    "Accessibility of campus facilities for students with disabilities and overall campus environment.",
]


def renew(apps, schema_editor):
    from facilities_feedback.sample_form import sample_schema
    for form in apps.get_model("facilities_feedback", "FeedbackForm").objects.exclude(status="closed").filter(responses=None):
        fields = [field for section in form.schema.get("sections", []) for field in section["fields"]]
        if fields and fields[0]["id"] == "facilities" and [row["label"] for row in fields[0].get("rows", [])] == PARAMETERS:
            form.schema = sample_schema()
            form.save(update_fields=["schema"])


class Migration(migrations.Migration):

    dependencies = [("facilities_feedback", "0002_forms_belong_to_an_institute")]

    operations = [migrations.RunPython(renew, migrations.RunPython.noop)]
