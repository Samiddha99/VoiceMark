"""Used by the migrations that send student forms by batch. Before that, a form could name only a semester."""
from collections import Counter


def common(rows):
    """The batch most of these rows have."""
    found = Counter(batch for batch in rows if batch)
    return min(found, key=lambda batch: (-found[batch], batch)) if found else ""


def give_batches(app):
    """Give each form with a semester and no batch the batch it was sent to, or the one that is in that semester."""
    def run(apps, schema_editor):
        Form, Participation = apps.get_model(app, "FeedbackForm"), apps.get_model(app, "Participation")
        students = apps.get_model("core", "User").objects.filter(role="student").order_by()
        for form in Form.objects.filter(batch="").exclude(semester=None).order_by():
            own = students.filter(institute_id=form.institute_id)
            if form.department_id:
                own = own.filter(department_id=form.department_id)
            start = int(form.academic_year[:4]) - (form.semester + 1) // 2 + 1
            form.batch = (common(Participation.objects.filter(form=form).order_by().values_list("user__batch", flat=True))
                          or common(own.filter(semester=form.semester).values_list("batch", flat=True))
                          or common(own.filter(batch__startswith=f"{start}-").values_list("batch", flat=True))
                          or f"{start}-{(start + 4) % 100:02}")
            form.save(update_fields=["batch"])
    return run
