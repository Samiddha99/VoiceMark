"""python manage.py test : the rules that must keep holding."""
import datetime
import io
import json
import shutil
import tempfile
import zipfile

from unittest.mock import patch

from django.core import mail
from django.core.management import CommandError, call_command
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from core import schema as sc
from core.services.pdf import signature
from core.models import Department, Institute, Organization, User, academic_year_of
from core.services.faculty_excel import COLUMNS
from self_appraisal.models import AppraisalCycle, Attachment, Submission
from self_appraisal.sample_form import default_schema, default_stages

MEDIA = tempfile.mkdtemp()
PASSWORD = "Tr1cky-pass"


def full_answers():
    return {
        "responsibilities": "Teaching and laboratory work", "theory": [
            {"subject": "Surveying", "working_days": "90", "classes_taken": 84}, {"subject": "Estimating", "working_days": 80, "classes_taken": 70}],
        "labs": [], "tutorials": 12, "weaknesses": ["a", "b", "c"], "strengths": ["d", "e", "f"],
        "extra_responsibility": {"value": "yes", "details": "Placement"},
    }


@override_settings(MEDIA_ROOT=MEDIA, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.org, self.admin = self.organisation("One Polytechnic", "admin@one.edu")
        self.civil = Department.objects.create(institute=self.org, name="Civil Engineering")
        self.other_dept = Department.objects.create(institute=self.org, name="Mechanical Engineering")
        self.member = self.person("member@one.edu", "F1", self.civil)
        self.colleague = self.person("colleague@one.edu", "F2", self.other_dept)
        self.hod = self.person("hod@one.edu", "F3", self.civil, authority="hod")
        self.hoi = self.person("hoi@one.edu", "F4", self.civil, authority="hoi", fills_appraisal=False)
        self.group = self.org.organization
        self.director, self.chairman = (User.objects.create_user(f"{role}@one.edu", PASSWORD, organization=self.group, role=role, full_name=role.title(),
                                                                 designation=role.title(), fills_appraisal=False) for role in ("director", "chairman"))
        today = timezone.localdate()
        self.cycle = AppraisalCycle.objects.create(
            organization=self.group, academic_year="2026-27", opens_on=today, closes_on=today + datetime.timedelta(days=10),
            status="published", schema=default_schema(), stages=default_stages())
        self.cycle.institutes.add(self.org)

    def organisation(self, name, email):
        place = dict(address="Road", city="Durgapur", state="WB", pincode="713212", phone="9876543210")
        org = Institute.objects.create(name=name, organization=Organization.objects.create(name=name + " Trust", **place), **place)
        return org, User.objects.create_user(email, PASSWORD, organization=org.organization, role="admin", full_name="Admin " + name, fills_appraisal=False)

    def person(self, email, code, department, **extra):
        return User.objects.create_user(email, PASSWORD, institute=department.institute, full_name=email.split("@")[0].title(), employee_code=code,
                                        department=department, designation="Lecturer", contact_no="9876543210", qualification="M.Tech",
                                        date_of_joining=datetime.date(2015, 7, 1), date_of_birth=datetime.date(1985, 1, 1), **extra)

    def as_(self, user):
        self.client.force_login(user)
        return self.client

    def post_json(self, name, body, *args):
        return self.client.post(reverse(name, args=args), json.dumps(body), content_type="application/json")

    def submitted(self, user=None):
        self.as_(user or self.member)
        reply = self.post_json("my_submit", {"answers": full_answers(), "declaration": True}, self.cycle.pk)
        self.assertEqual(reply.status_code, 200, reply.content)
        return Submission.objects.get(user=user or self.member, cycle=self.cycle)

    def sign(self, user, form, stage, **extra):
        return self.as_(user).post(reverse("submission_review", args=[form.pk]), {"stage": stage, "remark": "Recommended", **extra})


class AccountTests(Base):
    @override_settings(ALLOW_REGISTRATION=False)
    def test_registration_can_be_switched_off(self):
        self.assertRedirects(self.client.get(reverse("register")), reverse("login"))

    def test_login_ignores_case_and_locks_after_wrong_attempts(self):
        good = {"identifier": "MEMBER@one.edu", "password": PASSWORD}
        self.assertRedirects(self.client.post(reverse("login"), good), reverse("dashboard"), target_status_code=302)
        self.client.logout()
        for _ in range(5):
            self.assertContains(self.client.post(reverse("login"), {**good, "password": "wrong"}), "not correct")
        self.assertContains(self.client.post(reverse("login"), good), "Too many wrong attempts")

    def test_login_never_redirects_to_another_site(self):
        reply = self.client.post(reverse("login"), {"identifier": "member@one.edu", "password": PASSWORD, "next": "https://evil.example/"})
        self.assertRedirects(reply, reverse("dashboard"), target_status_code=302)

    def test_default_password_must_be_changed_first(self):
        User.objects.filter(pk=self.member.pk).update(must_change_password=True)
        self.member.refresh_from_db()
        self.as_(self.member)
        self.assertRedirects(self.client.get(reverse("my_forms")), reverse("password_change"))
        same = {"old_password": PASSWORD, "new_password1": PASSWORD, "new_password2": PASSWORD}
        self.assertContains(self.client.post(reverse("password_change"), same), "different from the current")
        new = {**same, "new_password1": "Another-9-pass", "new_password2": "Another-9-pass"}
        self.assertRedirects(self.client.post(reverse("password_change"), new), reverse("dashboard"), target_status_code=302)

    def test_deactivated_people_cannot_sign_in(self):
        User.objects.filter(pk=self.member.pk).update(is_active=False)
        self.assertContains(self.client.post(reverse("login"), {"identifier": "member@one.edu", "password": PASSWORD}), "not correct")

    def test_password_reset_by_email(self):
        self.client.post(reverse("password_reset"), {"email": "member@one.edu"})
        self.assertIn("/password/reset/", mail.outbox[0].body)


class FacultyTests(Base):
    def details(self, **changes):
        return {"institute": self.org.pk, "full_name": "New Person", "email": "New@One.edu", "default_password": "Welcome1", "employee_code": "F9", "designation": "Lecturer",
                "department": self.civil.pk, "date_of_joining": "2020-07-01", "date_of_birth": "1990-05-05", "contact_no": "9876543210",
                "qualification": "M.Tech", "fills_appraisal": "on", **changes}

    def test_add_edit_and_required_details(self):
        self.as_(self.admin)
        self.client.post(reverse("faculty_add"), self.details())
        person = User.objects.get(email="new@one.edu")
        self.assertTrue(person.must_change_password and person.check_password("Welcome1") and person.role == "employee")
        for name in ("institute", "employee_code", "department", "date_of_joining", "designation", "contact_no", "date_of_birth", "qualification", "default_password"):
            reply = self.client.post(reverse("faculty_add"), self.details(email="z@one.edu", **{"employee_code": "F99", name: ""}))
            self.assertTrue(reply.context["form"].errors.get(name), name)
        self.assertTrue(self.client.post(reverse("faculty_add"), self.details(email="z@one.edu", employee_code="f9")).context["form"].errors["employee_code"])
        self.client.post(reverse("faculty_edit", args=[person.pk]), self.details(designation="Senior Lecturer"))
        person.refresh_from_db()
        self.assertEqual(person.designation, "Senior Lecturer")
        self.assertTrue(person.check_password("Welcome1"))

    def sheet(self, *rows, headings=None):
        book = Workbook()
        book.active.append(headings or [c[1] for c in COLUMNS])
        for row in rows:
            book.active.append(row)
        buffer = io.BytesIO()
        book.save(buffer)
        return SimpleUploadedFile("faculty.xlsx", buffer.getvalue())

    def row(self, name, email, code, **c):
        return [c.get("inst", "One Polytechnic"), c.get("dept", "Civil Engineering"), name, email, c.get("password", "Welcome@1"), code, c.get("doj", datetime.datetime(2018, 7, 2)), "Lecturer",
                c.get("phone", 9876543210), c.get("dob", "21-03-1988"), "M.Tech"]

    def test_excel_check_saves_nothing_then_adds_good_rows(self):
        self.as_(self.admin)
        rows = [self.row("A One", "a@one.edu", "X1"), self.row("B Two", "b@one.edu", 102, dept="Physics", password=12345678),
                self.row("C Bad", "not-an-email", "X3", dob="31-02-1990"), self.row("D Same", "a@one.edu", "X4"), self.row("Member", "member@one.edu", "F1")]
        before = User.objects.count()
        result = self.client.post(reverse("faculty_import_check"), {"file": self.sheet(*rows)}).json()
        self.assertEqual(result["counts"], {"new": 2, "update": 0, "exists": 1, "error": 2})
        self.assertEqual(result["new_departments"], ["Physics"])
        self.assertEqual(User.objects.count(), before)
        self.assertFalse(Department.objects.filter(name="Physics").exists())
        self.client.post(reverse("faculty_import_check"), {"file": self.sheet(*rows), "save": "1"})
        self.assertEqual(User.objects.count(), before + 2)
        second = User.objects.get(email="b@one.edu")
        self.assertEqual((second.employee_code, second.contact_no, second.department.name), ("102", "9876543210", "Physics"))
        self.assertTrue(second.check_password("12345678") and second.must_change_password)
        self.assertEqual(User.objects.get(email="a@one.edu").date_of_birth, datetime.date(1988, 3, 21))

    def test_excel_update_keeps_password_and_reviewing_role(self):
        self.as_(self.admin)
        row = self.row("Head Renamed", "hod@one.edu", "F3")
        self.client.post(reverse("faculty_import_check"), {"file": self.sheet(row), "save": "1", "update": "1"})
        self.hod.refresh_from_db()
        self.assertEqual((self.hod.full_name, self.hod.authority), ("Head Renamed", "hod"))
        self.assertTrue(self.hod.check_password(PASSWORD))

    def test_excel_cannot_give_a_post(self):
        rows = [self.row("New Head", "newhead@one.edu", "X9") + ["", "HoD"], self.row("The Boss", "boss2@one.edu", "X8") + ["", "HoI"]]
        headings = [c[1] for c in COLUMNS] + ["Reviewing Role"]
        result = self.as_(self.admin).post(reverse("faculty_import_check"), {"file": self.sheet(*rows, headings=headings)}).json()
        self.assertEqual([r["status"] for r in result["rows"]], ["error", "error"])
        self.assertIn("leave this empty", result["rows"][0]["errors"][0])

    def test_excel_problems_are_explained(self):
        self.as_(self.admin)
        send = lambda file: self.client.post(reverse("faculty_import_check"), {"file": file}).json()["error"]
        self.assertIn("could not be opened", send(SimpleUploadedFile("x.xlsx", b"nonsense")))
        self.assertIn(".xlsx", send(SimpleUploadedFile("x.csv", b"a,b")))
        self.assertIn("missing", send(self.sheet(["x"], headings=["Name", "Email", "Employee Code", "Department"])))
        self.assertIn("no people", send(self.sheet()))

    def test_downloaded_format_can_be_filled_and_uploaded(self):
        self.as_(self.admin)
        content = b"".join(self.client.get(reverse("faculty_import_format")).streaming_content)
        book = load_workbook(io.BytesIO(content))
        for i, value in enumerate(self.row("From Format", "format@one.edu", "0042"), 1):
            book["Faculty"].cell(2, i, value)
        buffer = io.BytesIO()
        book.save(buffer)
        result = self.client.post(reverse("faculty_import_check"), {"file": SimpleUploadedFile("f.xlsx", buffer.getvalue()), "save": "1"}).json()
        self.assertEqual(result["counts"]["new"], 1, result)
        self.assertEqual(User.objects.get(email="format@one.edu").employee_code, "0042")

    def test_one_excel_file_for_several_institutes(self):
        two = Institute.objects.create(name="Second College", short_name="SC2", organization=self.group, address="R", city="C", state="S", pincode="700001", phone="9876543210")
        Department.objects.create(institute=two, name="Physics")
        self.as_(self.admin)
        rows = [self.row("A One", "a@one.edu", "X1"), self.row("B Two", "b@one.edu", "X1", inst="sc2", dept="Physics"),  # the same code in another institute is fine
                self.row("C Three", "c@one.edu", "X3", inst="Second College", dept="Civil Engineering"), self.row("D Four", "d@one.edu", "X4", inst="Nowhere"),
                self.row("E Five", "e@one.edu", "X5", inst=""), self.row("Member", "member@one.edu", "F1", inst="SC2")]
        send = lambda **extra: self.client.post(reverse("faculty_import_check"), {"file": self.sheet(*rows), **extra}).json()
        result = send()
        self.assertEqual([r["status"] for r in result["rows"]], ["new", "new", "new", "error", "error", "error"])
        self.assertEqual([r["errors"][0].split(":")[0] for r in result["rows"][3:]], ["Institute"] * 3)
        self.assertIn("on record in", result["rows"][5]["errors"][0])
        self.assertEqual(result["new_departments"], ["Civil Engineering (SC2)"])
        send(save="1")
        found = {u.email: (u.institute, u.department.name) for u in User.objects.filter(email__in=["a@one.edu", "b@one.edu", "c@one.edu"])}
        self.assertEqual(found, {"a@one.edu": (self.org, "Civil Engineering"), "b@one.edu": (two, "Physics"), "c@one.edu": (two, "Civil Engineering")})
        self.assertEqual(two.departments.count(), 2)
        headings = [c[1] for c in COLUMNS][1:]
        self.assertIn("missing: Institute", self.client.post(reverse("faculty_import_check"), {"file": self.sheet(rows[0][1:], headings=headings)}).json()["error"])

    def test_format_lists_institutes_and_their_departments(self):
        two = Institute.objects.create(name="Second College", organization=self.group, address="R", city="C", state="S", pincode="700001", phone="9876543210")
        Department.objects.create(institute=two, name="Physics")
        book = load_workbook(io.BytesIO(b"".join(self.as_(self.admin).get(reverse("faculty_import_format")).streaming_content)))
        self.assertEqual([c.value for c in book["Faculty"][1]][:3], ["Institute *", "Department *", "Name *"])
        self.assertEqual([[c.value for c in row[3:5]] for row in book["Lists"].iter_rows(min_row=2)],
                         [["One Polytechnic", "Civil Engineering"], ["One Polytechnic", "Mechanical Engineering"], ["Second College", "Physics"]])
        rules = {str(v.sqref): v.formula1 for v in book["Faculty"].data_validations.dataValidation}
        self.assertEqual(rules["A2:A501"], "Lists!$A$2:$A$3")
        self.assertIn("COUNTIF(Lists!$D$2:$D$4,$A2)", rules["B2:B501"])

    def test_format_without_institute_works_for_a_single_institute(self):
        self.as_(self.admin)
        sheet = self.sheet(self.row("A One", "a@one.edu", "X1")[1:], headings=[c[1] for c in COLUMNS][1:])
        self.assertEqual(self.client.post(reverse("faculty_import_check"), {"file": sheet}).json()["counts"]["new"], 1)

    def test_exported_list_can_be_uploaded_again(self):
        self.as_(self.admin)
        content = b"".join(self.client.get(reverse("faculty_export")).streaming_content)
        heads = [c.value for c in load_workbook(io.BytesIO(content)).active[1]]
        self.assertEqual(heads[:3] + heads[-2:], ["Institute", "Department", "Name", "Head Of", "Status"])

    def test_people_with_forms_are_not_deleted(self):
        self.submitted()
        self.as_(self.admin).post(reverse("faculty_delete", args=[self.member.pk]))
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())


class FormTests(Base):
    def test_standard_form_is_valid_and_ids_are_kept(self):
        self.assertEqual(sc.clean_schema(default_schema()), default_schema())

    def test_editor_saves_and_reports_problems(self):
        self.as_(self.admin)
        schema = default_schema()
        schema["sections"][0]["title"] = ""
        schema["sections"][1]["fields"].append({"type": "choice", "label": "Pick", "options": ["Only one"]})
        reply = self.post_json("form_save", {"schema": schema, "stages": []}, self.cycle.pk)
        self.assertEqual(reply.status_code, 400)
        self.assertEqual(len(reply.json()["errors"]), 2)
        for junk in ({}, {"schema": 5}, {"schema": {"sections": ["x"]}}, []):
            self.assertEqual(self.post_json("form_save", junk, self.cycle.pk).status_code, 400, junk)
        schema = default_schema()
        schema["sections"][1]["fields"].append({"type": "rating", "label": "Rate yourself", "max": 5})
        stages = default_stages()
        stages[3]["enabled"] = False
        self.assertEqual(self.post_json("form_save", {"schema": schema, "stages": stages}, self.cycle.pk).status_code, 200)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.schema["sections"][1]["fields"][1]["label"], "Rate yourself")
        self.assertEqual([s["key"] for s in self.cycle.active_stages], ["hod", "hoi", "director"])

    def test_create_publish_close_and_copy(self):
        self.as_(self.admin)
        today = timezone.localdate()
        data = {"institutes": [self.org.pk], "academic_year": "2027-28", "title": "T", "opens_on": today, "closes_on": today, "start_from": str(self.cycle.pk)}
        self.client.post(reverse("cycle_add"), data)
        cycle = AppraisalCycle.objects.get(academic_year="2027-28")
        self.assertEqual((cycle.status, cycle.schema), ("draft", self.cycle.schema))
        self.as_(self.member)
        self.assertEqual(self.client.get(reverse("my_fill", args=[cycle.pk])).status_code, 404)
        self.as_(self.admin).post(reverse("cycle_state", args=[cycle.pk]), {"action": "publish"})
        self.assertEqual(self.member.notifications.count(), 1)
        self.assertEqual(self.director.notifications.count(), 0)
        self.assertEqual(self.as_(self.member).get(reverse("my_fill", args=[cycle.pk])).status_code, 200)
        self.as_(self.admin).post(reverse("cycle_state", args=[cycle.pk]), {"action": "close"})
        self.as_(self.member)
        self.assertEqual(self.post_json("my_save", {"answers": {}}, cycle.pk).status_code, 409)
        self.as_(self.admin)
        self.assertTrue(self.client.post(reverse("cycle_add"), data).context["form"].errors["institutes"])
        self.assertTrue(self.client.post(reverse("cycle_add"), {**data, "academic_year": "2027-29"}).context["form"].errors["academic_year"])

    def test_academic_year(self):
        self.assertEqual(academic_year_of(datetime.date(2026, 6, 30)), "2025-26")
        self.assertEqual(academic_year_of(datetime.date(2099, 7, 1)), "2099-00")


class FillingTests(Base):
    def test_autosave_then_submit(self):
        self.as_(self.member)
        reply = self.post_json("my_save", {"answers": {"tutorials": "?", "achievements": "Prize", "unknown": 1}}, self.cycle.pk).json()
        self.assertIn("tutorials", reply["errors"])
        form = Submission.objects.get(user=self.member)
        self.assertEqual((form.status, form.answers), ("draft", {"achievements": "Prize"}))
        reply = self.post_json("my_submit", {"answers": {"weaknesses": ["a", "", ""]}, "declaration": True}, self.cycle.pk)
        self.assertEqual(reply.status_code, 422)
        self.assertEqual(set(reply.json()["errors"]), {"responsibilities", "theory", "weaknesses", "strengths", "extra_responsibility"})
        self.assertEqual(self.post_json("my_submit", {"answers": full_answers()}, self.cycle.pk).status_code, 422)
        form = self.submitted()
        self.assertEqual((form.status, form.revision, form.is_late), ("submitted", 1, False))
        self.assertEqual(self.post_json("my_save", {"answers": {}}, self.cycle.pk).status_code, 409)
        self.assertTrue(self.admin.notifications.exists() and self.hod.notifications.exists())

    def test_submitted_form_is_frozen(self):
        form = self.submitted()
        self.cycle.schema = sc.blank_schema()
        self.cycle.save()
        User.objects.filter(pk=self.member.pk).update(designation="Professor")
        page = self.as_(self.admin).get(reverse("submission", args=[form.pk]))
        self.assertContains(page, "Surveying")
        self.assertEqual(page.context["profile"]["designation"], "Lecturer")

    def test_last_date(self):
        yesterday = timezone.localdate() - datetime.timedelta(days=1)
        AppraisalCycle.objects.filter(pk=self.cycle.pk).update(opens_on=yesterday, closes_on=yesterday)
        self.as_(self.member)
        self.assertEqual(self.post_json("my_submit", {"answers": full_answers(), "declaration": True}, self.cycle.pk).status_code, 409)
        AppraisalCycle.objects.filter(pk=self.cycle.pk).update(allow_late=True)
        self.assertTrue(self.submitted().is_late)

    def test_take_back_until_someone_signs(self):
        form = self.submitted()
        self.client.post(reverse("my_recall", args=[self.cycle.pk]))
        form.refresh_from_db()
        self.assertEqual(form.status, "draft")
        form = self.submitted()
        self.sign(self.hod, form, "hod")
        self.as_(self.member).post(reverse("my_recall", args=[self.cycle.pk]))
        form.refresh_from_db()
        self.assertEqual(form.status, "submitted")

    def test_extra_sheets(self):
        self.as_(self.member)
        send = lambda name, section="research": self.client.post(reverse("my_upload", args=[self.cycle.pk]), {"section": section, "file": SimpleUploadedFile(name, b"data")})
        self.assertEqual(send("paper.pdf").status_code, 200)
        self.assertEqual(send("virus.exe").status_code, 400)
        self.assertEqual(send("paper.pdf", "self_review").status_code, 400)
        item = Attachment.objects.get()
        url = reverse("attachment", args=[item.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.as_(self.colleague).get(url).status_code, 403)
        self.assertEqual(self.as_(self.admin).get(url).status_code, 403)  # not submitted yet
        self.submitted()
        self.assertEqual(self.as_(self.admin).get(url).status_code, 200)
        self.as_(self.member)
        self.assertEqual(self.client.post(reverse("my_file_delete", args=[item.pk])).status_code, 409)


class ChosenInstitutesTests(Base):
    """An appraisal goes only to the faculty of the institutes the administrator chooses."""

    def setUp(self):
        super().setUp()
        self.two = Institute.objects.create(name="Second College", short_name="SC2", organization=self.group, address="R", city="C", state="S", pincode="700001", phone="9876543210")
        physics = Department.objects.create(institute=self.two, name="Physics")
        self.far = self.person("far@two.edu", "F1", physics)
        self.far_hoi = self.person("hoi@two.edu", "F2", physics, authority="hoi", fills_appraisal=False)

    def data(self, *institutes, **extra):
        today = timezone.localdate()
        return {"institutes": [i.pk for i in institutes], "academic_year": "2026-27", "title": "T", "opens_on": today, "closes_on": today + datetime.timedelta(5), "start_from": "standard", **extra}

    def test_only_the_chosen_institutes_get_the_form(self):
        self.assertEqual(set(self.cycle.participants()), {self.member, self.colleague, self.hod})
        self.assertContains(self.as_(self.member).get(reverse("appraisal_home")), "Start the form")
        self.assertNotContains(self.as_(self.far).get(reverse("appraisal_home")), "Start the form")
        self.assertNotContains(self.client.get(reverse("my_forms")), "2026-27")
        for name in ("my_fill", "blank_form"):
            self.assertEqual(self.client.get(reverse(name, args=[self.cycle.pk])).status_code, 404)
        self.assertEqual(self.post_json("my_save", {"answers": {}}, self.cycle.pk).status_code, 404)
        self.assertEqual(self.as_(self.far_hoi).get(reverse("cycle_report", args=[self.cycle.pk])).status_code, 404)
        self.assertIsNone(self.client.get(reverse("reviews")).context["cycle"])

    def test_another_form_for_the_other_institute_in_the_same_year(self):
        self.as_(self.admin)
        self.assertContains(self.client.get(reverse("appraisal_home")), "No 2026-27 appraisal yet for SC2")
        self.assertIn("institutes", self.client.post(reverse("cycle_add"), self.data()).context["form"].errors)
        self.assertContains(self.client.post(reverse("cycle_add"), self.data(self.org, self.two)), "OP already has an appraisal for 2026-27")
        self.client.post(reverse("cycle_add"), self.data(self.two))
        second = AppraisalCycle.objects.exclude(pk=self.cycle.pk).get()
        self.assertEqual((list(second.institutes.all()), second.institutes_text), ([self.two], "SC2"))
        self.client.post(reverse("cycle_state", args=[second.pk]), {"action": "publish"})
        self.assertEqual([u.notifications.count() for u in (self.far, self.member)], [1, 0])
        page = self.client.get(reverse("appraisal_home"))
        self.assertEqual([row["progress"]["total"] for row in page.context["running"]], [1, 3])
        self.assertContains(self.client.get(reverse("cycles")), "SC2")
        self.assertEqual({r["person"] for r in self.as_(self.director).get(reverse("reviews") + f"?cycle={second.pk}").context["rows"]}, {self.far})
        self.assertEqual(self.as_(self.far).get(reverse("my_fill", args=[second.pk])).status_code, 200)
        self.assertEqual(self.as_(self.member).get(reverse("my_fill", args=[second.pk])).status_code, 404)

    def test_adding_and_taking_away_an_institute_later(self):
        self.submitted()
        self.as_(self.admin)
        url = reverse("cycle_edit", args=[self.cycle.pk])
        self.client.post(url, self.data(self.org, self.two))
        self.assertEqual(self.cycle.institutes.count(), 2)
        self.assertEqual([u.notifications.filter(title__contains="2026-27").count() for u in (self.far, self.colleague)], [1, 0])  # only the new ones are told
        self.assertContains(self.client.post(url, self.data(self.two)), "Faculty of OP have already started this form")
        self.client.post(url, self.data(self.org))
        self.assertEqual(list(self.cycle.institutes.all()), [self.org])

    def test_a_foreign_institute_cannot_be_chosen(self):
        other, _ = self.organisation("Elsewhere", "admin@else.edu")
        self.assertIn("institutes", self.as_(self.admin).post(reverse("cycle_add"), self.data(other, academic_year="2030-31")).context["form"].errors)

    def test_an_institute_comes_first(self):
        Institute.objects.filter(organization=self.group).update(is_active=False)
        self.assertRedirects(self.as_(self.admin).get(reverse("cycle_add")), reverse("institute_add"))


class ReviewTests(Base):
    def test_signing_in_order_completes_the_form(self):
        form = self.submitted()
        self.sign(self.hod, form, "hod")
        for person in (self.hod, self.hoi):
            self.assertEqual(self.sign(person, form, "director").status_code, 403)
        self.sign(self.hoi, form, "hoi")
        self.sign(self.director, form, "director")
        form.refresh_from_db()
        self.assertEqual(form.status, "submitted")
        self.sign(self.admin, form, "chairman", signed_name="R. Chair", signed_on="2026-01-05")
        form.refresh_from_db()
        self.assertEqual(form.status, "completed")
        chair = form.reviews.get(stage="chairman")
        self.assertTrue(chair.on_behalf and chair.signed_name == "R. Chair")
        self.assertEqual(self.sign(self.hod, form, "hod").status_code, 403)

    def test_nobody_signs_below_or_at_the_own_post(self):
        self.hoi.fills_appraisal = True
        self.hoi.save()
        for person, stages in ((self.member, ["hod", "hoi", "director", "chairman"]), (self.hod, ["hoi", "director", "chairman"]), (self.hoi, ["director", "chairman"])):
            form = self.submitted(person)
            self.assertEqual([s["key"] for s in form.stage_rows()], stages, person)
            for signer in (self.hod, self.hoi, self.director, self.chairman):
                expected = 302 if signer.signs_as in stages and signer != person else 403
                self.assertEqual(self.sign(signer, form, signer.signs_as).status_code, expected, (person, signer))
            form.refresh_from_db()
            self.assertEqual(form.status, "completed", person)

    def test_officers_sign_for_every_institute_and_the_hoi_for_one(self):
        two = Institute.objects.create(name="Second", organization=self.group, address="R", city="C", state="S", pincode="700001", phone="9876543210")
        self.cycle.institutes.add(two)
        far = self.person("far@two.edu", "F1", Department.objects.create(institute=two, name="Physics"))
        form = self.submitted(far)
        self.assertEqual(self.sign(self.hoi, form, "hoi").status_code, 403)
        self.assertEqual(self.sign(self.director, form, "director").status_code, 302)
        for user, names in ((self.director, {"Far", "Member", "Colleague", "Hod"}), (self.hoi, {"Member", "Colleague", "Hod"}), (self.hod, {"Member"})):
            rows = self.as_(user).get(reverse("reviews")).context["rows"]
            self.assertEqual({r["person"].full_name for r in rows}, names)
        self.assertContains(self.as_(self.director).get(reverse("submission", args=[form.pk])), "Second")

    def test_director_signs_in_own_name_and_enters_others_on_paper(self):
        form = self.submitted()
        self.sign(self.director, form, "director")
        self.sign(self.director, form, "hod", signed_name="Dr. Paper", signed_on="2026-01-05")
        own, other = form.reviews.get(stage="director"), form.reviews.get(stage="hod")
        self.assertEqual((own.signed_name, own.on_behalf, other.signed_name, other.on_behalf, other.recorded_by), ("Director", False, "Dr. Paper", True, self.director))
        page = self.client.get(reverse("submission", args=[form.pk]))
        self.assertContains(page, "Enter a remark received on paper", count=2)

    def test_return_correct_and_sign_again(self):
        form = self.submitted()
        self.sign(self.hod, form, "hod")
        self.as_(self.director).post(reverse("submission_return", args=[form.pk]), {"reason": "Add lab classes"})
        form.refresh_from_db()
        self.assertEqual(form.status, "returned")
        self.assertEqual(self.client.get(reverse("submission", args=[form.pk])).status_code, 403)
        AppraisalCycle.objects.filter(pk=self.cycle.pk).update(opens_on="2020-01-01", closes_on="2020-01-02")
        self.assertContains(self.as_(self.member).get(reverse("my_fill", args=[self.cycle.pk])), "Add lab classes")
        form = self.submitted()
        self.assertEqual((form.revision, form.is_late), (2, False))
        first = form.stage_rows()[0]
        self.assertTrue(first["stale"] and not first["done"])

    def test_who_can_see_a_form(self):
        form = self.submitted()
        page, pdf = reverse("submission", args=[form.pk]), reverse("submission_pdf", args=[form.pk])
        stranger_org, stranger = self.organisation("Two College", "admin@two.edu")
        for user, code in ((self.member, 200), (self.admin, 200), (self.hod, 200), (self.director, 200), (self.colleague, 403), (stranger, 404)):
            self.as_(user)
            self.assertEqual((self.client.get(page).status_code, self.client.get(pdf).status_code), (code, code), user)
        other = self.submitted(self.colleague)
        self.assertEqual(self.as_(self.hod).get(reverse("submission", args=[other.pk])).status_code, 403)
        self.as_(self.member)
        self.assertEqual(self.post_json("my_save", {"answers": {}}, self.cycle.pk).status_code, 409)

    def test_exports_say_when_a_form_was_submitted_and_signed(self):
        form = self.submitted()
        self.as_(self.hod).post(reverse("submission_review", args=[form.pk]), {"stage": "hod", "remark": "Recommended"})
        Submission.objects.filter(pk=form.pk).update(submitted_at=datetime.datetime(2024, 3, 9, 10, 35, tzinfo=datetime.timezone.utc))
        signed = f"{form.reviews.get().signed_on:%d %b %Y}"
        self.as_(self.admin)
        with patch("self_appraisal.services.pdf.signature", side_effect=signature) as written:
            self.client.get(reverse("submission_pdf", args=[form.pk]))
        self.assertEqual(written.call_args_list[0].args[0], ["Signature of the faculty member", "Submitted on 09 Mar 2024, 04:05 PM"])
        self.assertIn(f"Date: {signed}", written.call_args_list[1].args[0])
        book = load_workbook(io.BytesIO(b"".join(self.client.get(reverse("cycle_excel", args=[self.cycle.pk])).streaming_content)))
        head = [c.value for c in book["Status"][1]]
        row = next(dict(zip(head, [c.value for c in r])) for r in book["Status"].iter_rows(min_row=2) if r[head.index("Submitted on")].value)
        self.assertEqual((row["Submitted on"], row[f"{self.cycle.active_stages[0]['short']} date"]), ("09 Mar 2024, 04:05 PM", signed))

    def test_head_cannot_sign_own_form(self):
        form = self.submitted(self.hod)
        self.assertEqual(self.sign(self.hod, form, "hod").status_code, 403)

    def test_remarks_stay_private_unless_shared(self):
        form = self.submitted()
        self.as_(self.hod).post(reverse("submission_review", args=[form.pk]), {"stage": "hod", "remark": "Secret remark"})
        url = reverse("submission", args=[form.pk])
        self.assertNotContains(self.as_(self.member).get(url), "Secret remark")
        self.as_(self.admin).post(reverse("submission_complete", args=[form.pk]))
        self.assertNotContains(self.as_(self.member).get(url), "Secret remark")
        AppraisalCycle.objects.filter(pk=self.cycle.pk).update(share_remarks=True)
        self.assertContains(self.as_(self.member).get(url), "Secret remark")

    def test_other_peoples_averages_are_not_sent_to_faculty(self):
        form = self.submitted()
        self.submitted(self.colleague)
        data = self.as_(self.member).get(reverse("submission", args=[form.pk])).context["data"]
        self.assertTrue(all(set(m["institute"]) == {None} for m in data["metrics"]))


class ReportTests(Base):
    def test_figures(self):
        values = sc.metric_values(default_schema(), sc.clean_answers(default_schema(), full_answers())[0])
        self.assertEqual((values["theory.classes_taken"], values["theory#"], values["labs#"], values["tutorials"]), (154, 2, 0, 12))
        self.assertNotIn("projects_guided", values)

    def test_exports(self):
        answers = full_answers()
        answers["achievements"] = "=1+1"
        self.as_(self.member)
        self.post_json("my_submit", {"answers": answers, "declaration": True}, self.cycle.pk)
        self.as_(self.admin)
        read = lambda name: b"".join(self.client.get(reverse(name, args=[self.cycle.pk])).streaming_content)
        book = load_workbook(io.BytesIO(read("cycle_excel")))
        cells = [c for row in book["Answers"].iter_rows() for c in row if c.value == "=1+1"]
        self.assertEqual(cells[0].data_type, "s")
        self.assertEqual(book["Theory"].max_row, 3)
        archive = zipfile.ZipFile(io.BytesIO(read("cycle_pdfs")))
        self.assertEqual(archive.namelist(), ["Self-Appraisal-2026-27-F1-Member.pdf"])
        self.assertTrue(archive.read(archive.namelist()[0]).startswith(b"%PDF"))
        self.assertTrue(read("blank_form").startswith(b"%PDF"))

    def test_year_report_reach(self):
        self.submitted()
        self.submitted(self.colleague)
        url, answers = reverse("cycle_report", args=[self.cycle.pk]), reverse("cycle_answers", args=[self.cycle.pk]) + "?question=responsibilities"
        self.assertEqual(self.as_(self.member).get(url).status_code, 403)
        self.assertEqual({p["name"] for p in self.as_(self.hod).get(url).context["data"]["people"]}, {"Member"})
        self.assertEqual(set(self.client.get(answers).json()["answers"]), {str(self.member.pk)})
        self.assertEqual(len(self.as_(self.admin).get(answers).json()["answers"]), 2)

    def test_every_page_opens(self):
        form = self.submitted()
        pages = {
            self.admin: ["home", "appraisal_home", "faculty", "faculty_add", "faculty_import", "faculty_export", "departments", "organisation", "institutes", "institute_add", "activity", "cycles", "cycle_add", "profile", "notifications", "password_change"],
            self.member: ["home", "appraisal_home", "my_forms", "profile", "notifications"], self.hod: ["dashboard", "appraisal_home", "reviews"], self.hoi: ["dashboard", "reviews", "own_institute", "departments"],
            self.director: ["home", "appraisal_home", "reviews", "profile"], self.chairman: ["home", "appraisal_home", "reviews"],
        }
        for user, names in pages.items():
            self.as_(user)
            for name in names:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, (user, name))
        self.as_(self.admin)
        for name in ("cycle", "cycle_edit", "form_editor", "cycle_report"):
            self.assertEqual(self.client.get(reverse(name, args=[self.cycle.pk])).status_code, 200, name)
        for name, pk in (("faculty_detail", self.member.pk), ("faculty_edit", self.member.pk), ("submission", form.pk)):
            self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 200, name)
        admin_only = ["organisation", "institute_add", "activity", "cycles"]
        for user in (self.member, self.hod, self.hoi):
            self.as_(user)
            for name in admin_only:
                self.assertEqual(self.client.get(reverse(name)).status_code, 403, (user, name))


class DjangoAdminTests(Base):
    def superuser(self):
        call_command("make_superuser", "Admin@One.edu", stdout=io.StringIO())
        self.admin.refresh_from_db()
        return self.admin

    def test_only_superusers_get_in(self):
        self.submitted()
        for user in (self.member, self.hoi, self.director, self.admin):
            self.as_(user)
            self.assertRedirects(self.client.get("/admin/", follow=True), reverse("dashboard" if user == self.hoi else "appraisal_home"))
            self.assertEqual(self.client.get("/admin-files/logos/x.png").status_code, 404)
        with self.assertRaises(CommandError):
            call_command("make_superuser", "member@one.edu")
        self.client.logout()
        self.assertRedirects(self.client.get("/admin/", follow=True), reverse("login") + "?as=admin&next=/admin/")
        self.superuser()
        reply = self.client.post(reverse("login"), {"as": "admin", "identifier": "admin@one.edu", "password": PASSWORD, "next": "/admin/"})
        self.assertRedirects(reply, "/admin/")
        call_command("make_superuser", "admin@one.edu", "--remove", stdout=io.StringIO())
        self.assertRedirects(self.client.get("/admin/", follow=True), reverse("appraisal_home"))

    def test_every_table_opens(self):
        form = self.submitted()
        self.sign(self.hod, form, "hod")
        Attachment.objects.create(submission=form, section_id="research", file=SimpleUploadedFile("a.pdf", b"data"), name="a.pdf", size=4)
        self.as_(self.superuser())
        from django.contrib import admin
        from django.apps import apps
        self.assertEqual({m for m in admin.site._registry if m._meta.app_label == "core"}, set(apps.get_app_config("core").get_models()))
        for model, options in admin.site._registry.items():
            name = f"admin:{model._meta.app_label}_{model._meta.model_name}"
            self.assertEqual(self.client.get(reverse(name + "_changelist") + "?q=a").status_code, 200, name)
            closed = model in (Submission, Attachment, type(self.org.activity.model())) or model.__name__ in ("FeedbackForm", "Participation", "Response", "Grievance", "Forward", "PushSubscription")
            self.assertEqual(self.client.get(reverse(name + "_add")).status_code, 403 if closed else 200, name)
            item = model.objects.first()
            if item:
                self.assertEqual(self.client.get(reverse(name + "_change", args=[item.pk])).status_code, 200, name)
        page = self.client.get(reverse("admin:self_appraisal_submission_change", args=[form.pk]))
        self.assertContains(page, "Teaching and laboratory work")
        Submission.objects.filter(pk=form.pk).update(status="returned")
        self.assertNotContains(self.client.get(reverse("admin:self_appraisal_submission_change", args=[form.pk])), "Teaching and laboratory work")
        self.assertEqual(self.client.get("/admin-files/" + Attachment.objects.get().file.name).status_code, 200)

    def test_add_and_change_a_person(self):
        self.as_(self.superuser())
        data = {"full_name": "Via Panel", "email": "Via@One.edu", "password1": "Some-9-pass", "password2": "Some-9-pass", "organization": self.group.pk, "institute": self.org.pk,
                "department": self.civil.pk, "employee_code": "P1", "role": "employee", "previous_experience": "0", "fills_appraisal": "on"}
        self.client.post(reverse("admin:core_user_add"), data)
        person = User.objects.get(email="via@one.edu")
        self.assertTrue(person.check_password("Some-9-pass"))
        other, _ = self.organisation("Two", "admin@two.edu")
        foreign = Department.objects.create(institute=other, name="Elsewhere")
        reply = self.client.post(reverse("admin:core_user_add"), {**data, "email": "b@one.edu", "employee_code": "P2", "department": foreign.pk})
        self.assertContains(reply, "another institute")
        reply = self.client.post(reverse("admin:core_user_add"), {**data, "email": "c@one.edu"})
        self.assertContains(reply, "already in use")

    def test_change_a_form_and_a_submission(self):
        form = self.submitted()
        self.as_(self.superuser())
        url = reverse("admin:self_appraisal_appraisalcycle_change", args=[self.cycle.pk])
        data = {"organization": self.group.pk, "institutes": [self.org.pk], "academic_year": "2026-27", "title": "New title", "status": "published", "opens_on": self.cycle.opens_on,
                "closes_on": self.cycle.closes_on, "schema": json.dumps(self.cycle.schema), "stages": json.dumps(self.cycle.stages)}

        def dates(*names):  # every date has a box for the day and one for the time
            return {f"{n}_{i}": part for n in names for i, part in enumerate(("2026-12-01", "10:00:00"))}
        data.update(dates("created_at", "updated_at"))
        self.assertContains(self.client.post(url, {**data, "schema": '{"sections": []}'}), "at least one section")
        self.assertRedirects(self.client.post(url, data), reverse("admin:self_appraisal_appraisalcycle_changelist"))
        before = form.answers
        empty = {f"{p}-{k}": 0 for p in ("reviews", "attachments") for k in ("TOTAL_FORMS", "INITIAL_FORMS")}
        self.client.post(reverse("admin:self_appraisal_submission_change", args=[form.pk]), {"status": "completed", "return_reason": "", "answers": "{}", **dates("created_at", "saved_at", "submitted_at"), **empty})
        form.refresh_from_db()
        self.assertEqual((form.status, form.answers), ("completed", before))
        self.assertIsNotNone(form.completed_at)


class OldAddressTests(Base):
    def test_addresses_from_before_the_split_still_work(self):
        form = self.submitted()
        self.as_(self.admin)
        for old in (f"/submissions/{form.pk}/", f"/appraisals/{self.cycle.pk}/", "/appraisals/"):
            self.assertRedirects(self.client.get(old), "/self-appraisal" + old)
