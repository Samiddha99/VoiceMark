"""The Django admin panel can correct the dates Django fills in by itself."""
from datetime import datetime, timedelta

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.db.models.fields.files import FieldFile
from django.urls import reverse
from django.utils import timezone

from core.admin import EditableDates
from core.models import ActivityLog, Institute, Notification, User
from core.tests.test_feedback import TEACHING, Base
from self_appraisal import sample_form
from self_appraisal.models import AppraisalCycle, Review, Submission


class AdminDateTests(Base):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_superuser("boss@one.edu", "Tr1cky-pass", organization=self.group, full_name="Boss")
        self.client.force_login(self.boss)
        self.when = timezone.make_aware(datetime(2025, 3, 4, 10, 30))

    def page(self, record, name="change"):
        return reverse(f"admin:{record._meta.app_label}_{record._meta.model_name}_{name}", args=[record.pk])

    def values(self, record):
        """What the browser would send back for the open page, as it is."""
        context = self.client.get(self.page(record)).context
        data = {}
        for form in [context["adminform"].form, *(f for s in context["inline_admin_formsets"] for f in [s.formset.management_form, *s.formset.forms])]:
            for field in form:
                value = field.value()
                if hasattr(field.field.widget, "decompress"):
                    parts = value if isinstance(value, list) else field.field.widget.decompress(value)
                    data.update({f"{field.html_name}_{i}": "" if part is None else str(part) for i, part in enumerate(parts)})
                elif isinstance(value, (list, tuple)):
                    data[field.html_name] = [getattr(v, "pk", v) for v in value]
                elif value is not None and value is not False and not isinstance(value, FieldFile):
                    data[field.html_name] = field.field.prepare_value(value) if not isinstance(value, str) else value
        return data

    def change(self, record, **given):
        data = self.values(record)
        for name, value in given.items():
            data.update({f"{name}_0": "2025-03-04", f"{name}_1": "10:30:00"} if value is self.when else {name: value})
        reply = self.client.post(self.page(record), data)
        self.assertEqual(reply.status_code, 302, reply.context and (reply.context["errors"], reply.context["adminform"].form.errors))
        record.refresh_from_db()

    def records(self):
        cycle = AppraisalCycle.objects.create(organization=self.group, academic_year="2026-27", title="Appraisal", opens_on=timezone.localdate(),
                                              closes_on=timezone.localdate() + timedelta(days=5), schema=sample_form.default_schema(), stages=sample_form.default_stages())
        cycle.institutes.add(self.org)
        submission = Submission.objects.create(cycle=cycle, user=self.teacher)
        review = Review.objects.create(submission=submission, stage="hod", remark="Good", signed_name="H", signed_on=timezone.localdate())
        note = Notification.objects.create(user=self.teacher, title="Hello")
        return [self.group, self.org, self.teacher, note, cycle, submission, review, self.form(TEACHING)]

    def test_every_automatic_date_can_be_changed(self):
        for record in self.records():
            names = [f.name for f in admin.site._registry[type(record)].automatic_dates()]
            self.assertTrue(names, record)
            self.change(record, **{name: self.when for name in names})
            self.assertEqual([getattr(record, n) for n in names], [self.when] * len(names), type(record))

    def test_other_dates_of_the_record_can_be_changed(self):
        *_, cycle, submission, review, form = self.records()
        for record, name in ((cycle, "published_at"), (form, "published_at"), (submission, "submitted_at"), (submission, "saved_at"), (self.teacher, "last_login")):
            self.change(record, **{name: self.when})
            self.assertEqual(getattr(record, name), self.when, name)

    def test_a_date_that_is_not_touched_works_as_before(self):
        form = self.form(TEACHING)
        type(form).objects.filter(pk=form.pk).update(created_at=self.when, updated_at=self.when)
        self.change(form, title="Another title")
        self.assertEqual((form.title, form.created_at), ("Another title", self.when))
        self.assertGreater(form.updated_at, timezone.now() - timedelta(minutes=1))

    def test_the_history_keeps_both_values(self):
        Institute.objects.filter(pk=self.org.pk).update(created_at=self.when + timedelta(days=1))
        self.change(self.org, created_at=self.when)
        self.assertIn("Created at (from 05 Mar 2025 10:30:00 to 04 Mar 2025 10:30:00)", LogEntry.objects.first().get_change_message())
        self.assertContains(self.client.get(self.page(self.org, "history")), "from 05 Mar 2025 10:30:00")

    def test_an_empty_or_wrong_date_is_refused(self):
        before = Institute.objects.get(pk=self.org.pk).created_at
        for day in ("", "31 Feb"):
            reply = self.client.post(self.page(self.org), {**self.values(self.org), "created_at_0": day, "created_at_1": ""})
            self.assertIn("created_at", reply.context["adminform"].form.errors)
        self.assertEqual(Institute.objects.get(pk=self.org.pk).created_at, before)

    def test_new_records_and_records_that_stay_locked(self):
        for model, options in admin.site._registry.items():
            if isinstance(options, EditableDates) and options.has_add_permission(type("R", (), {"user": self.boss})()):
                self.assertEqual(self.client.get(reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_add")).status_code, 200, model)
        entry = ActivityLog.objects.create(institute=self.org, organization=self.group, actor=self.boss, actor_name="Boss", text="Did it")
        made = entry.created_at
        self.assertEqual(self.client.post(self.page(entry), {"created_at_0": "2025-03-04", "created_at_1": "10:30:00"}).status_code, 403)
        entry.refresh_from_db()
        self.assertEqual(entry.created_at, made)
