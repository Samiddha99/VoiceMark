"""The rules of the five feedback apps, of student and alumni accounts, and of what HoI and HoD may do."""
import datetime
import io
import json
import re
import shutil
import tempfile
import zipfile
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from core import schema as sc
from core.features import all_features, feedback_sites
from core.feedback.samples import EXCELLENT_TO_POOR, grid, numbered, section, suggestions
from core.models import Department, Institute, Organization, User
from core.services import people_excel
from core.services.pdf import P

MEDIA = tempfile.mkdtemp()
PASSWORD = "Tr1cky-pass"
SITES = {s.key: s for s in feedback_sites()}
TEACHING, FACILITIES, COURSE, PROGRAM, ALUMNI = (SITES[k] for k in (
    "teaching_feedback", "facilities_feedback", "course_exit_feedback", "program_exit_feedback", "alumni_feedback"))


def table_schema(rows=11):
    """Statements rated in one table with "not applicable", as the facilities form was before."""
    statements = numbered([f"Statement {n}" for n in range(1, rows + 1)])
    return {"sections": [section("facilities", "Feedback on Institutional Facilities", grid("facilities", "Feedback on Institutional Facilities", statements, EXCELLENT_TO_POOR, na=True)),
                         suggestions()]}


def full_answers(schema, score=4):
    answers = {}
    for _, field in sc.iter_fields(schema):
        if field["type"] == "scale":
            answers[field["id"]] = score
        elif field["type"] == "grid":
            answers[field["id"]] = {row["id"]: score for row in field["rows"]}
        elif field["type"] == "longtext":
            answers[field["id"]] = "More laboratory time"
    return answers


@override_settings(MEDIA_ROOT=MEDIA, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        place = dict(address="Road", city="Durgapur", state="WB", pincode="713212", phone="9876543210")
        self.group = Organization.objects.create(name="One Trust", **place)
        self.org = Institute.objects.create(name="One College", organization=self.group, **place)
        self.cse = Department.objects.create(institute=self.org, name="Computer Science and Engineering", code="CSE")
        self.ece = Department.objects.create(institute=self.org, name="Electronics", code="ECE")
        self.admin = User.objects.create_user("admin@one.edu", PASSWORD, organization=self.group, role="admin", full_name="Admin", fills_appraisal=False)
        self.hoi = self.staff("hoi@one.edu", self.cse, "hoi")
        self.hod = self.staff("hod@one.edu", self.cse, "hod")
        self.hod2 = self.staff("hod2@one.edu", self.ece, "hod")
        self.teacher = self.staff("teacher@one.edu", self.cse)
        self.students = [self.student(f"2790012300{i}", self.cse) for i in range(1, 5)]
        self.outsider = self.student("27900323001", self.ece)
        self.alum = User.objects.create_user("alum@mail.com", PASSWORD, institute=self.org, role="alumni", full_name="Alum One", department=self.cse,
                                             passing_year=2022, contact_no="9000000001", programme="B.Tech in CSE")

    def staff(self, email, department, authority=""):
        return User.objects.create_user(email, PASSWORD, institute=self.org, full_name=email.split("@")[0].title(), employee_code=email[:9], department=department,
                                        designation="Professor", authority=authority)

    def student(self, roll, department, **extra):
        return User.objects.create_user("", PASSWORD, institute=self.org, role="student", full_name=f"Student {roll[-3:]}", roll_no=roll, department=department,
                                        **{"batch": "2023-27", "programme": "B.Tech in CSE", **extra})

    def as_(self, user):
        self.client.force_login(user)
        return self.client

    def form(self, site, maker=None, status="published", **extra):
        today = timezone.localdate()
        data = {"institute": self.org, "title": site.default_title, "academic_year": "2026-27", "opens_on": today, "closes_on": today + datetime.timedelta(5),
                "status": status, "schema": type(site).sample(), "created_by": maker or self.hod, "department": self.cse, **extra}
        if site in (TEACHING, COURSE, PROGRAM):
            data.setdefault("batch", "2023-27")
        if site is TEACHING:
            data.setdefault("semester", 7)
        if site is COURSE:
            data = {"course_name": "Networks", "course_code": "PCC-CS602", "faculty": self.teacher, "semester": 7, **data,
                    "schema": COURSE.new_schema({"outcomes": ["Explain layers", "Design a network"]})}
        form = site.Form.objects.create(**data)
        if site is TEACHING:
            for name, person in (("Networks", self.teacher), ("Cryptography", self.hod)):
                site.models.TaughtCourse.objects.create(form=form, name=name, code=name[:3].upper(), faculty=person)
            form = site.Form.objects.get(pk=form.pk)
        return form

    def answer(self, user, site, form, target=0, anonymous=False, score=4, answers=None):
        return self.as_(user).post(site.url("submit", form.pk, target), json.dumps({
            "answers": full_answers(form.schema, score) if answers is None else answers, "anonymous": anonymous}), content_type="application/json")

    def content(self, reply):
        return b"".join(reply.streaming_content)


class SignInTests(Base):
    def sign_in(self, kind, text, password=PASSWORD):
        self.client.logout()
        return self.client.post(reverse("login"), {"as": kind, "identifier": text, "password": password})

    def test_each_kind_has_its_own_way_in(self):
        for kind, text, user in (("student", "27900123001", self.students[0]), ("alumni", "ALUM@mail.com", self.alum), ("alumni", "+91 90000 00001", self.alum),
                                 ("staff", "hod@one.edu", self.hod), ("staff", "hoi@one.edu", self.hoi), ("admin", "admin@one.edu", self.admin)):
            self.sign_in(kind, text)
            self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk), text)
        for kind, text in (("staff", "alum@mail.com"), ("student", "alum@mail.com"), ("alumni", "27900123001"), ("student", ""), ("alumni", "hello"),
                           ("staff", "admin@one.edu"), ("admin", "hoi@one.edu"), ("admin", "alum@mail.com")):
            self.sign_in(kind, text)
            self.assertNotIn("_auth_user_id", self.client.session, (kind, text))

    def test_the_right_password_on_the_wrong_tab_is_explained(self):
        self.assertContains(self.sign_in("staff", "admin@one.edu"), "Choose Administrator above")
        self.assertContains(self.sign_in("admin", "teacher@one.edu"), "Choose Faculty above")
        self.assertNotContains(self.sign_in("staff", "admin@one.edu", "wrong"), "Choose Administrator above")

    def test_registration_is_offered_to_administrators_only(self):
        for kind in ("admin", "staff", "student", "alumni"):
            page = self.client.get(reverse("login") + f"?as={kind}")
            (self.assertContains if kind == "admin" else self.assertNotContains)(page, "Register your organisation")

    def test_same_roll_in_two_institutes(self):
        other = Institute.objects.create(name="Two", organization=self.group, address="A", city="B", state="C", pincode="700001", phone="9876543210")
        twin = User.objects.create_user("", "Other-pass-1", institute=other, role="student", full_name="Twin", roll_no="27900123001")
        self.sign_in("student", "27900123001", "Other-pass-1")
        self.assertEqual(self.client.session["_auth_user_id"], str(twin.pk))

    def test_many_people_without_email(self):
        self.assertEqual(User.objects.filter(email=None).count(), 5)

    def test_wrong_attempts_lock(self):
        for _ in range(5):
            self.assertContains(self.sign_in("student", "27900123001", "wrong"), "not correct")
        self.assertContains(self.sign_in("student", "27900123001"), "Too many wrong attempts")


class HomeTests(Base):
    def test_all_options_for_everyone(self):
        names = [f.name for f in all_features()]
        self.assertEqual(len(names), 7)
        for user in (None, self.admin, self.hoi, self.hod, self.teacher, self.students[0], self.alum):
            self.client.logout()
            if user:
                self.as_(user)
            page = self.client.get("/")
            for name in names:
                self.assertContains(page, name)
            for feature in all_features():
                self.assertEqual(self.client.get(feature.url).status_code, 200, (user, feature.key))
            if user:
                self.assertEqual(self.client.get(reverse("dashboard"), follow=True).status_code, 200, user)

    def test_waiting_count(self):
        self.form(TEACHING)
        self.form(FACILITIES, department=None)
        self.assertContains(self.as_(self.students[0]).get("/"), "2 waiting for you")
        self.assertContains(self.client.get("/"), "1 waiting for you")
        self.assertContains(self.client.get(reverse("dashboard")), "Cryptography")


class PeopleTests(Base):
    def sheet(self, kind, *rows, headings=None):
        book = Workbook()
        # without the Institute column, like the files made before it was added
        book.active.append(headings or [c[1] for c in people_excel.KINDS[kind]["columns"] if c[0] != "institute"])
        for row in rows:
            book.active.append(row)
        buffer = io.BytesIO()
        book.save(buffer)
        return SimpleUploadedFile("people.xlsx", buffer.getvalue())

    def upload(self, kind, file, **data):
        return self.client.post(reverse("people_import_check", args=[kind]), {"file": file, **data}).json()

    def test_hoi_and_hod_share_one_list(self):
        self.as_(self.hod).post(reverse("people_add", args=["students"]), {
            "full_name": "Made by HoD", "roll_no": "27900123050", "department": self.cse.pk, "programme": "B.Tech", "batch": "2023-27",
            "default_password": "Welcome1"})
        made = User.objects.get(roll_no="27900123050")
        self.assertEqual((made.added_by, made.role, made.must_change_password), (self.hod, "student", True))
        self.as_(self.hoi)
        self.assertContains(self.client.get(reverse("people", args=["students"])), "Made by HoD")
        self.client.post(reverse("person_edit", args=["students", made.pk]), {
            "full_name": "Changed by HoI", "roll_no": "27900123050", "department": self.cse.pk, "programme": "B.Tech", "batch": "2023-27"})
        self.assertContains(self.as_(self.hod).get(reverse("person", args=["students", made.pk])), "Changed by HoI")
        self.assertContains(self.client.get(reverse("feedback_activity")), "Changed by HoI")
        self.assertEqual(self.as_(self.hod2).get(reverse("person", args=["students", made.pk])).status_code, 404)
        self.as_(self.hoi).post(reverse("people_bulk", args=["students"]), {"action": "remove", "person": made.pk})
        self.assertFalse(User.objects.filter(pk=made.pk).exists())

    def test_who_reads_and_who_changes_people(self):
        pages = [reverse("people", args=["students"]), reverse("people", args=["alumni"]), reverse("faculty"), reverse("person", args=["students", self.students[0].pk]),
                 reverse("faculty_detail", args=[self.teacher.pk])]
        changes = [reverse("people_add", args=["students"]), reverse("people_import", args=["alumni"]), reverse("people_export", args=["students"]), reverse("faculty_add"),
                   reverse("faculty_import"), reverse("faculty_export"), reverse("person_edit", args=["students", self.students[0].pk]),
                   reverse("faculty_edit", args=[self.teacher.pk])]
        for user, reads, writes in ((self.admin, 200, 200), (self.hoi, 200, 200), (self.hod, 200, 200), (self.teacher, 200, 403), (self.students[0], 403, 403), (self.alum, 403, 403)):
            self.as_(user)
            for page in pages:
                self.assertEqual(self.client.get(page).status_code, reads, (user, page))
            for page in changes:
                self.assertEqual(self.client.get(page).status_code, writes, (user, page))
        self.as_(self.teacher)
        for name, args in (("people_bulk", ["students"]), ("person_password", ["students", self.students[0].pk]), ("faculty_password", [self.hod.pk]), ("faculty_active", [self.hod.pk]),
                           ("faculty_delete", [self.hod.pk]), ("faculty_import_check", []), ("people_import_check", ["students"])):
            self.assertEqual(self.client.post(reverse(name, args=args)).status_code, 403, name)
        for page in pages[:3]:
            self.assertNotContains(self.client.get(page), "/add/")
        self.assertEqual(self.client.get(reverse("person", args=["students", self.outsider.pk])).status_code, 404)  # another department
        self.assertEqual(self.client.get(reverse("faculty_detail", args=[self.hod2.pk])).status_code, 404)

    def test_everyone_has_the_three_lists_in_the_menu(self):
        for user in (self.admin, self.hoi, self.hod, self.teacher):
            page = self.as_(user).get(reverse("dashboard"), follow=True)
            for address in (reverse("people", args=["students"]), reverse("people", args=["alumni"]), reverse("faculty")):
                self.assertContains(page, f'<a href="{address}"><i', msg_prefix=str(user))
        self.assertNotContains(self.as_(self.students[0]).get(reverse("dashboard")), reverse("faculty"))

    def test_administrator_chooses_the_institute(self):
        other = Institute.objects.create(name="Two", organization=self.group, address="A", city="B", state="C", pincode="700001", phone="9876543210")
        there = Department.objects.create(institute=other, name="Civil")
        data = {"full_name": "By Admin", "roll_no": "77", "programme": "B.Tech", "batch": "2023-27", "default_password": "Welcome1"}
        self.as_(self.admin)
        self.assertContains(self.client.post(reverse("people_add", args=["students"]), {**data, "institute": other.pk, "department": self.cse.pk}), "Choose a department of Two")
        self.client.post(reverse("people_add", args=["students"]), {**data, "institute": other.pk, "department": there.pk})
        made = User.objects.get(roll_no="77")
        self.assertEqual((made.institute, made.department, made.organization, made.added_by), (other, there, self.group, self.admin))
        self.assertIn("Choose the institute", self.client.post(reverse("people_import_check", args=["students"]), {"file": self.sheet("students", ["x"])}).json()["error"])
        row = ["By File", "78", "Welcome1", "Civil", "B.Tech", "2023-27", None, None, None]
        reply = self.client.post(reverse("people_import_check", args=["students"]) + f"?institute={other.pk}", {"file": self.sheet("students", row), "save": "1"}).json()
        self.assertEqual(reply["counts"]["new"], 1, reply)
        self.assertEqual(User.objects.get(roll_no="78").institute, other)
        self.assertContains(self.client.get(reverse("people", args=["students"]) + f"?institute={other.pk}"), "By File")
        self.assertNotContains(self.as_(self.hoi).get(reverse("people", args=["students"])), "By File")

    def test_hod_cannot_add_to_another_department(self):
        reply = self.as_(self.hod).post(reverse("people_add", args=["students"]), {
            "full_name": "X", "roll_no": "1", "department": self.ece.pk, "programme": "B.Tech", "batch": "2023-27", "default_password": "Welcome1"})
        self.assertIn("department", reply.context["form"].errors)

    def test_student_excel(self):
        self.as_(self.hod)
        file = lambda: self.sheet(
            "students", ["New One", 27900123060, None, "CSE", "B.Tech in CSE", "2023-2027", "a", None, None],
            ["New Two", "27900123061", "Own-pass", None, "B.Tech in CSE", "2023-27", None, "two@one.edu", None],
            ["Wrong place", "27900123062", None, "Electronics", "B.Tech", "2023-27", None, None, None],
            ["No batch", "27900123063", None, "CSE", "B.Tech", "", None, None, None],
            ["Known", "27900123001", None, "CSE", "B.Tech", "2023-27", None, None, None])
        result = self.upload("students", file(), password="Class-pass")
        self.assertEqual(result["counts"], {"new": 2, "update": 0, "exists": 1, "error": 2}, result["rows"])
        self.assertEqual(self.upload("students", file())["counts"]["new"], 1)  # no password for the first row
        self.upload("students", file(), password="Class-pass", save="1")
        one, two = User.objects.get(roll_no="27900123060"), User.objects.get(roll_no="27900123061")
        self.assertEqual((one.batch, one.section, one.department), ("2023-27", "A", self.cse))
        self.assertTrue(one.check_password("Class-pass") and two.check_password("Own-pass"))

    def test_excel_names_the_institute_and_department(self):
        """Full or short names, and nobody reaches another institute or department by writing it in the file."""
        two = Institute.objects.create(name="Second College", short_name="SEC", organization=self.group, address="A", city="B", state="C", pincode="700001", phone="9876543210")
        Department.objects.create(institute=two, name="Nursing", code="NUR")
        own, full = self.org.short_name, self.org.name
        cases = [  # institute, department, allowed for the HoI, allowed for the HoD
            (own, self.cse.code, True, True), (full.upper(), f" {self.cse.name.lower()} ", True, True), (None, self.cse.code, True, True),
            ("SEC", self.cse.code, False, False), ("Second College", "Nursing", False, False), ("Unknown", self.cse.code, False, False),
            (own, "Nursing", False, False), (own, self.ece.name, True, False)]
        for kind, headings in (("students", ["Institute", "Department", "Name", "University Roll No", "Default Password", "Programme", "Batch"]),
                               ("alumni", ["Institute", "Department", "Name", "Email", "Default Password", "Programme", "Year of Passing"])):
            for user, allowed in ((self.hoi, 2), (self.hod, 3)):
                rows = [[c[0], c[1], f"P{n}", f"p{n}@x.edu" if kind == "alumni" else f"55{n}", "Welcome1", "B.Tech", "2022" if kind == "alumni" else "2023-27"] for n, c in enumerate(cases)]
                self.as_(user)
                result = self.upload(kind, self.sheet(kind, *rows, headings=headings))
                self.assertEqual([r["status"] == "new" for r in result["rows"]], [c[allowed] for c in cases], (kind, user, result["rows"]))
                self.assertIn("only, not “SEC”", result["rows"][3]["errors"][0])
        self.upload("students", self.sheet("students", ["SEC", "Nursing", "Away", "991", "Welcome1", "B.Tech", "2023-27"], headings=[
            "Institute", "Department", "Name", "University Roll No", "Default Password", "Programme", "Batch"]), save="1")
        self.assertFalse(User.objects.filter(full_name="Away").exists())

    def test_a_short_name_of_two_departments_is_refused(self):
        Department.objects.create(institute=self.org, name="Control Systems", code=self.cse.code)
        result = self.as_(self.hoi) and self.upload("students", self.sheet("students", ["A", "551", "Welcome1", self.cse.code, "B.Tech", "2023-27", None, None, None]))
        self.assertIn("short name of 2 departments", result["rows"][0]["errors"][0])

    def test_alumni_excel_needs_email_or_mobile(self):
        self.as_(self.hoi)
        result = self.upload("alumni", self.sheet(
            "alumni", ["A", "a@mail.com", None, "Welcome1", "CSE", "B.Tech", "2018-22", 2022], ["B", None, "+91-9123456789", "Welcome1", "ECE", "B.Tech", None, 2021],
            ["C", None, None, "Welcome1", "CSE", "B.Tech", None, 2022], ["D", None, "09000000001", "Welcome1", "CSE", "B.Tech", None, 2022]), save="1")
        self.assertEqual(result["counts"], {"new": 2, "update": 0, "exists": 1, "error": 1}, result["rows"])
        self.assertEqual(User.objects.get(full_name="B").contact_no, "9123456789")

    def test_formats_can_be_filled(self):
        for kind in ("students", "alumni"):
            book = load_workbook(io.BytesIO(self.content(self.as_(self.hoi).get(reverse("people_import_format", args=[kind])))))
            sheet = book[people_excel.KINDS[kind]["sheet"]]
            for i, column in enumerate(people_excel.KINDS[kind]["columns"], 1):
                sheet.cell(2, i, {"department": "CSE", "roll_no": "27900199001"}.get(column[0], column[5]))
            buffer = io.BytesIO()
            book.save(buffer)
            result = self.upload(kind, SimpleUploadedFile("f.xlsx", buffer.getvalue()))
            self.assertEqual(result["counts"]["new"], 1, result)
            self.assertTrue(self.content(self.client.get(reverse("people_export", args=[kind]))))

    def test_make_alumni(self):
        first, second = self.students[:2]
        User.objects.filter(pk=first.pk).update(contact_no="98765 43210")
        ids = [first.pk, second.pk]
        reply = self.as_(self.hod).post(reverse("people_bulk", args=["students"]), {"action": "alumni", "person": ids, "passing_year": "2027"}, follow=True)
        self.assertContains(reply, "Not moved")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.role, first.contact_no, first.passing_year, second.role), ("alumni", "9876543210", 2027, "student"))

    def test_mark_a_batch_as_alumni(self):
        one, two, three, four = self.students
        User.objects.filter(pk=one.pk).update(contact_no="98765 43210")
        User.objects.filter(pk=two.pk).update(email="two@mail.com")
        User.objects.filter(pk=three.pk).update(contact_no=self.alum.contact_no)  # belongs to an alumni already
        other = self.student("27900124001", self.cse, batch="2024-28")
        form = self.form(FACILITIES)
        self.answer(one, FACILITIES, form)
        form.sync_audience()
        url = reverse("make_alumni") + "?batch=2023-27"
        self.assertContains(self.as_(self.hod).get(reverse("people", args=["alumni"])), reverse("make_alumni"))
        page = self.client.get(reverse("make_alumni"))
        self.assertEqual(([(b["value"], b["count"]) for b in page.context["batches"]], page.context["students"]), ([("2023-27", 4), ("2024-28", 1)], []))
        page = self.client.get(url)
        self.assertEqual(([s.pk for s in page.context["students"]], page.context["year"]), ([s.pk for s in self.students], 2027))
        self.assertContains(page, f'name="contact_{three.pk}"')
        self.assertNotContains(page, f'name="contact_{one.pk}"')
        # the other department and another batch are not touched, whatever is sent
        ids = [one.pk, two.pk, three.pk, self.outsider.pk, other.pk]
        reply = self.client.post(url, {"person": ids, "passing_year": "2027"}, follow=True)
        self.assertContains(reply, "2 students are now alumni")
        self.assertContains(reply, "Not moved")
        role = lambda person: User.objects.get(pk=person.pk).role
        self.assertEqual([role(p) for p in (one, two, three, four, self.outsider, other)], ["alumni", "alumni", "student", "student", "student", "student"])
        self.assertEqual((User.objects.get(pk=one.pk).passing_year, User.objects.get(pk=one.pk).batch), (2027, "2023-27"))
        # the answer given stays, and a form not answered is no longer waiting
        self.assertEqual(set(FACILITIES.Participation.objects.values_list("user", "submitted")), {(one.pk, True), (three.pk, False), (four.pk, False), (self.outsider.pk, False), (other.pk, False)} - (
            set() if form.department_id is None else {(self.outsider.pk, False)}))
        reply = self.client.post(url, {"person": [three.pk, four.pk], "passing_year": "2027", f"contact_{three.pk}": "three@mail.com", f"contact_{four.pk}": "+91 91234 56789"}, follow=True)
        self.assertRedirects(reply, reverse("people", args=["alumni"]) + "?passing_year=2027")
        self.assertEqual([(p.role, p.email, p.contact_no) for p in (User.objects.get(pk=three.pk), User.objects.get(pk=four.pk))],
                         [("alumni", "three@mail.com", ""), ("alumni", None, "9123456789")])
        self.assertNotContains(self.client.get(reverse("people", args=["students"])), three.full_name)
        self.client.logout()
        self.assertContains(self.client.post(reverse("login"), {"as": "student", "identifier": four.roll_no, "password": PASSWORD}), "You are on the alumni list now")
        self.client.post(reverse("login"), {"as": "alumni", "identifier": "9123456789", "password": PASSWORD})
        self.assertEqual(self.client.session["_auth_user_id"], str(four.pk))

    def test_who_marks_alumni(self):
        two = Institute.objects.create(name="Two", organization=self.group, address="A", city="B", state="C", pincode="700001", phone="9876543210")
        url = reverse("make_alumni")
        for user, status in ((self.admin, 200), (self.hoi, 200), (self.hod, 200), (self.teacher, 403), (self.students[0], 403), (self.alum, 403)):
            self.assertEqual(self.as_(user).get(url).status_code, status, user)
        page = self.as_(self.admin).get(url)
        self.assertEqual((page.context["institute"], page.context["batches"]), (None, []))
        self.assertEqual(self.client.get(url + f"?institute={two.pk}").context["batches"], [])
        page = self.client.get(url + f"?institute={self.org.pk}&batch=2023-27")
        self.assertEqual(len(page.context["students"]), 5)
        self.assertEqual(len(self.client.get(url + f"?institute={self.org.pk}&batch=2023-27&department=999999").context["students"]), 5)
        self.assertEqual(len(self.as_(self.hoi).get(url + f"?batch=2023-27&department={self.ece.pk}").context["students"]), 1)
        User.objects.filter(pk=self.outsider.pk).update(email="out@mail.com")
        self.as_(self.admin).post(url + f"?institute={self.org.pk}&batch=2023-27", {"person": self.outsider.pk, "passing_year": "20"})
        self.assertEqual(User.objects.get(pk=self.outsider.pk).role, "student")
        self.client.post(url + f"?institute={self.org.pk}&batch=2023-27", {"person": self.outsider.pk, "passing_year": "2027"})
        self.assertEqual(User.objects.get(pk=self.outsider.pk).role, "alumni")

    def test_people_who_answered_are_kept(self):
        form = self.form(FACILITIES)
        self.answer(self.students[0], FACILITIES, form)
        self.as_(self.hod).post(reverse("people_bulk", args=["students"]), {"action": "remove", "person": [s.pk for s in self.students[:2]]})
        self.assertFalse(User.objects.get(pk=self.students[0].pk).is_active)
        self.assertFalse(User.objects.filter(pk=self.students[1].pk).exists())

    def test_alumni_keep_one_way_to_sign_in(self):
        self.as_(self.alum)
        self.assertContains(self.client.post(reverse("profile"), {"email": "", "contact_no": ""}), "Keep your email or your mobile")
        self.client.post(reverse("profile"), {"email": "", "contact_no": "9000000002", "present_status": "Employed", "employer": "Works"})
        self.alum.refresh_from_db()
        self.assertEqual((self.alum.email, self.alum.contact_no, self.alum.employer), (None, "9000000002", "Works"))


class FormTests(Base):
    def settings(self, site, **extra):
        today = timezone.localdate()
        data = {"title": site.default_title, "academic_year": "2026-27", "department": self.cse.pk, "programme": "B.Tech in CSE", "opens_on": today,
                "closes_on": today + datetime.timedelta(7), "allow_anonymous": "on", "start_from": "sample", **extra}
        if site is FACILITIES:
            data = {"term": "odd", **data}
        if site is TEACHING:
            data = {"batch": "2023-27", "semester": 7, "courses-TOTAL_FORMS": 2, "courses-INITIAL_FORMS": 0, "courses-0-name": "Networks", "courses-0-code": "CS602",
                    "courses-0-faculty": self.teacher.pk, "courses-1-name": "Crypto", "courses-1-faculty": self.hod.pk, **data}
        if site in (COURSE, PROGRAM):
            data = {"target_rating": 3, "level_1": 50, "level_2": 60, "level_3": 70, **data}
        if site is COURSE:
            data = {"course_name": "Networks", "course_code": "CS602", "faculty": self.teacher.pk, "batch": "2023-27", "semester": 7, "outcomes": "CO1: Explain layers\n2) Design a network\n", **data}
        if site is PROGRAM:
            data = {"batch": "2023-27", **data}
        return data

    def test_samples_are_valid_and_complete(self):
        counts = {}
        for site in SITES.values():
            schema = type(site).sample()
            self.assertEqual(sc.clean_schema(schema), schema, site.key)
            counts[site.key] = sum(len(f["rows"]) if f["type"] == "grid" else f["type"] == "scale" for _, f in sc.iter_fields(schema))
        self.assertEqual(counts, {"teaching_feedback": 22, "facilities_feedback": 16, "course_exit_feedback": 6, "program_exit_feedback": 11, "alumni_feedback": 13})

    def test_make_edit_publish_in_every_app(self):
        for site in SITES.values():
            self.as_(self.hod)
            reply = self.client.post(site.url("new"), self.settings(site))
            form = site.Form.objects.get()
            self.assertRedirects(reply, site.url("questions", form.pk))
            self.assertEqual((form.status, form.created_by, form.department), ("draft", self.hod, self.cse))
            schema = form.schema
            schema["sections"][0]["title"] = "Changed"
            reply = self.client.post(site.url("save_questions", form.pk), json.dumps({"schema": schema}), content_type="application/json")
            self.assertEqual(reply.status_code, 200, reply.content)
            person = self.alum if site is ALUMNI else self.students[0]
            self.client.post(site.url("state", form.pk), {"action": "publish"})
            form.refresh_from_db()
            self.assertEqual(form.status, "published")
            self.assertTrue(person.notifications.exists())
            for page in ("form", "edit", "questions", "results", "blank", "excel", "report"):
                self.assertEqual(self.client.get(site.url(page, form.pk)).status_code, 200, (site.key, page))
            self.client.post(site.url("state", form.pk), {"action": "close"})
            self.assertEqual(self.answer(person, site, form, form.targets()[0].pk).status_code, 409)

    def test_course_outcomes_from_settings_and_placeholders_block_publishing(self):
        self.as_(self.hod).post(COURSE.url("new"), self.settings(COURSE))
        rows = COURSE.Form.objects.get().schema["sections"][0]["fields"][0]["rows"]
        self.assertEqual([(r["code"], r["label"]) for r in rows], [("CO1", "Explain layers"), ("CO2", "Design a network")])
        self.client.post(COURSE.url("new"), self.settings(COURSE, outcomes="", course_code="CS700"))
        form = COURSE.Form.objects.get(course_code="CS700")
        self.assertContains(self.client.post(COURSE.url("state", form.pk), {"action": "publish"}, follow=True), "CO1, CO2, CO3, CO4, CO5, CO6")
        form.refresh_from_db()
        self.assertEqual(form.status, "draft")

    def test_start_blank_or_from_an_earlier_form(self):
        old = self.form(FACILITIES, schema={"sections": [{**type(FACILITIES).sample()["sections"][0], "title": "Mine"}]})
        self.as_(self.hod).post(FACILITIES.url("new"), self.settings(FACILITIES, title="Copy", start_from=str(old.pk)))
        self.client.post(FACILITIES.url("new"), self.settings(FACILITIES, title="Blank", start_from="blank"))
        self.assertEqual(FACILITIES.Form.objects.get(title="Copy").schema, old.schema)
        self.assertEqual(len(FACILITIES.Form.objects.get(title="Blank").schema["sections"]), 1)

    def test_hoi_reaches_forms_of_a_hod_and_other_hods_do_not(self):
        form = self.form(TEACHING, self.hod)
        self.as_(self.hoi)
        self.assertContains(self.client.get(TEACHING.url("home")), "Hod")
        for page in ("form", "edit", "questions", "results"):
            self.assertEqual(self.client.get(TEACHING.url(page, form.pk)).status_code, 200)
        self.client.post(TEACHING.url("state", form.pk), {"action": "close"})
        form.refresh_from_db()
        self.assertEqual((form.status, form.updated_by), ("closed", self.hoi))
        self.as_(self.hod2)
        for page in ("form", "edit", "results"):
            self.assertEqual(self.client.get(TEACHING.url(page, form.pk)).status_code, 404)
        for user in (self.teacher, self.students[0]):
            self.assertEqual(self.as_(user).get(TEACHING.url("form", form.pk)).status_code, 403)

    def test_the_organisation_reads_every_institute_and_changes_nothing(self):
        place = dict(address="A", city="B", state="C", pincode="700001", phone="9876543210")
        two = Institute.objects.create(name="Second College", organization=self.group, **place)
        far = Institute.objects.create(name="Elsewhere", organization=Organization.objects.create(name="Other", **place), **place)
        officers = [User.objects.create_user(f"{r}@one.edu", PASSWORD, organization=self.group, role=r, full_name=r.title(), fills_appraisal=False) for r in ("director", "chairman")]
        forms = {site: self.form(site, department=None if site is FACILITIES else self.cse) for site in feedback_sites()}
        for person in self.students:
            self.answer(person, FACILITIES, forms[FACILITIES], anonymous=True)
        self.answer(self.outsider, FACILITIES, forms[FACILITIES], anonymous=True)  # alone in the department, so held back
        other = self.form(FACILITIES, self.hoi, institute=two, department=None)
        foreign = self.form(FACILITIES, self.hoi, institute=far, department=None)
        for user in (self.admin, *officers):
            self.as_(user)
            for site, form in forms.items():
                home = self.client.get(site.url("home"))
                self.assertContains(home, "Second College")
                self.assertNotContains(home, "New form")
                for page in ("form", "results", "excel", "report", "blank"):
                    self.assertEqual(self.client.get(site.url(page, form.pk)).status_code, 200, (user, site.key, page))
                self.assertNotContains(self.client.get(site.url("form", form.pk)), "<form method=\"post\" action=\"" + site.url("home"))
                self.assertNotContains(self.client.get(site.url("results", form.pk)), "Save action taken")
                self.assertEqual(self.client.get(site.url("new")).status_code, 403)
                for page in ("edit", "questions"):
                    self.assertEqual(self.client.get(site.url(page, form.pk)).status_code, 403, (site.key, page))
                for page in ("save_questions", "state", "remind", "remove", "restore", "action"):
                    self.assertEqual(self.client.post(site.url(page, form.pk), {"action": "close"}).status_code, 403, (site.key, page))
            listed = lambda query="": {f.pk for f in self.client.get(FACILITIES.url("home") + query).context["page"]}
            self.assertEqual(listed(), {forms[FACILITIES].pk, other.pk})
            self.assertEqual(listed(f"?institute={two.pk}"), {other.pk})
            self.assertEqual(self.client.get(FACILITIES.url("form", foreign.pk)).status_code, 404)
            page = self.client.get(FACILITIES.url("results", forms[FACILITIES].pk))
            self.assertEqual((page.context["held"], len(page.context["responses"])), (1, len(self.students)))
            self.assertEqual(self.client.get(TEACHING.url("faculty") + f"?institute={self.org.pk}").context["chosen"], self.org)
        forms[FACILITIES].refresh_from_db()
        self.assertEqual((forms[FACILITIES].status, forms[FACILITIES].removed_at), ("published", None))

    def test_hod_reads_but_does_not_change_forms_for_all_departments(self):
        form = self.form(FACILITIES, self.hoi, department=None)
        for person in (*self.students, self.outsider):
            self.answer(person, FACILITIES, form)
        self.as_(self.hod2)
        page = self.client.get(FACILITIES.url("results", form.pk))
        self.assertEqual(page.context["summary"]["responses"], 1)
        self.assertEqual(self.client.get(FACILITIES.url("edit", form.pk)).status_code, 403)
        self.assertEqual(self.client.post(FACILITIES.url("remove", form.pk)).status_code, 403)
        other = FACILITIES.Response.objects.get(respondent=self.students[0])
        self.assertEqual(self.client.get(FACILITIES.url("response", form.pk, other.pk)).status_code, 404)

    def test_remove_and_restore(self):
        empty, used = self.form(FACILITIES, self.hod), self.form(FACILITIES, self.hod)
        self.answer(self.students[0], FACILITIES, used)
        self.as_(self.hoi)
        self.client.post(FACILITIES.url("remove", empty.pk))
        self.client.post(FACILITIES.url("remove", used.pk))
        self.assertEqual(list(FACILITIES.Form.objects.values_list("pk", flat=True)), [used.pk])
        self.assertEqual(self.client.get(FACILITIES.url("form", used.pk)).status_code, 404)
        self.assertEqual(self.as_(self.students[0]).get(FACILITIES.url("home")).context["past"], [])
        self.as_(self.hod).post(FACILITIES.url("restore", used.pk))
        self.assertEqual(self.client.get(FACILITIES.url("form", used.pk)).status_code, 200)

    def test_courses_with_responses_stay(self):
        form = self.form(TEACHING)
        course = form.targets()[0]
        self.answer(self.students[0], TEACHING, form, course.pk)
        data = self.settings(TEACHING)
        data.update({"courses-INITIAL_FORMS": 2, "courses-0-id": course.pk, "courses-1-id": form.targets()[1].pk, "courses-0-DELETE": "on"})
        self.assertContains(self.as_(self.hod).post(TEACHING.url("edit", form.pk), data), "already has responses")

    def test_narrower_settings_drop_people_who_have_not_answered(self):
        form = self.form(FACILITIES)
        self.answer(self.students[0], FACILITIES, form)
        self.as_(self.hod).get(FACILITIES.url("form", form.pk))
        self.assertEqual(form.participations.count(), 4)
        self.client.post(FACILITIES.url("edit", form.pk), self.settings(FACILITIES, batch="2024-28"))
        self.assertEqual(form.participations.count(), 4)  # no student has that batch, so it is not accepted
        self.student("27900124001", self.cse, batch="2024-28")
        self.client.post(FACILITIES.url("edit", form.pk), self.settings(FACILITIES, batch="2024-28"))
        self.client.get(FACILITIES.url("form", form.pk))
        self.assertEqual({p.user.batch for p in form.participations.filter(submitted=False)}, {"2024-28"})
        self.assertEqual(form.participations.count(), 2)

    def test_student_forms_go_to_a_batch(self):
        junior = self.student("27900124001", self.cse, batch="2024-28")
        for site in (TEACHING, COURSE, PROGRAM):
            page = self.as_(self.hod).get(site.url("new"))
            self.assertContains(page, '<option value="2024-28">', html=False)
            self.assertNotContains(page, "2022-26")
            reply = self.client.post(site.url("new"), self.settings(site, batch=""))
            self.assertIn("batch", reply.context["form"].errors, site.key)
            self.client.post(site.url("new"), self.settings(site, batch="2024-28"))
            form = site.Form.objects.get()
            self.assertEqual(set(form.audience()), {junior}, site.key)
            reply = self.as_(self.hoi).post(site.url("new"), self.settings(site, batch="2024-28", department=self.ece.pk))
            self.assertIn("It has 2023-27", str(reply.context["form"].errors["batch"]))
            form.batch = ""  # an incomplete form asks nobody, instead of everybody
            form.save()
            self.assertFalse(form.audience().exists())
            self.assertContains(self.as_(self.hod).post(site.url("state", form.pk), {"action": "publish"}, follow=True), "Choose the batch")
        everyone, one = self.form(FACILITIES, department=None), self.form(FACILITIES, department=None, batch="2024-28")
        self.assertEqual((everyone.audience().count(), list(one.audience())), (6, [junior]))
        self.assertEqual(set(FACILITIES.Form.for_person(junior)), {everyone, one})
        self.assertEqual(set(FACILITIES.Form.for_person(self.outsider)), {everyone})

    def test_year_and_semester_come_from_the_batch(self):
        from core.models import year_of_study
        self.assertEqual([year_of_study("2023-27", y) for y in ("2022-23", "2023-24", "2026-27", "2027-28", "")], [None, 1, 4, None, None])
        self.assertEqual(year_of_study("", "2026-27"), None)
        for term, semester in (("odd", 7), ("even", 8)):
            form = self.form(FACILITIES, term=term)
            details = {key: value for key, _, value in FACILITIES.person_details(self.students[0], form)}
            self.assertEqual((details["batch"], details["year"], details["semester"]), ("2023-27", "Year 4", semester))
        boxes = lambda form: [box["value"] for line in FACILITIES.paper_parts(form, {"name": "Anonymous"}, department=self.cse)[0]["lines"] for box in line]
        self.assertEqual(boxes(self.form(FACILITIES, term="even", batch="2024-28"))[2:4], [6, "3rd"])  # the same for everyone who is asked

    def test_students_have_no_semester(self):
        self.as_(self.hod)
        self.assertNotContains(self.client.get(reverse("people_add", args=["students"])), "emester")
        self.assertNotContains(self.client.get(reverse("people", args=["students"])), "emester")
        book = load_workbook(io.BytesIO(self.content(self.client.get(reverse("people_import_format", args=["students"])))))
        self.assertNotIn("Semester", str([c.value for c in book["Students"][1]]))

    def test_forms_by_semester_are_given_their_batch(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from core.feedback.batches import common, give_batches
        self.assertEqual(common(["2023-27", "", "2022-26", "2022-26"]), "2022-26")
        self.assertEqual(common([]), "")
        form = self.form(TEACHING, batch="", semester=5)
        self.student("27900124001", self.cse, batch="2024-28")
        people = MagicMock()
        own = User.objects.filter(role="student", department=self.cse)
        people.objects.filter.return_value.order_by.return_value.filter.return_value.filter.return_value.filter = (
            lambda **k: own.none() if "semester" in k else own.filter(**k))  # nobody is in that semester any more
        tables = {"FeedbackForm": TEACHING.Form, "Participation": TEACHING.Participation, "User": people}
        give_batches("teaching_feedback")(SimpleNamespace(get_model=lambda app, name: tables[name]), None)
        form.refresh_from_db()
        self.assertEqual(form.batch, "2024-28")


class AnswerTests(Base):
    def test_only_the_people_asked_can_answer(self):
        form = self.form(TEACHING)
        course = form.targets()[0].pk
        for person in (self.outsider, self.alum, self.teacher, self.admin):
            self.assertEqual(self.answer(person, TEACHING, form, course).status_code, 404, person)
        self.assertEqual(self.as_(self.students[0]).get(TEACHING.url("fill", form.pk, course)).status_code, 200)
        self.assertEqual(self.client.get(TEACHING.url("fill", form.pk, 999)).status_code, 404)
        late = self.student("27900123099", self.cse)  # added after publishing
        self.assertEqual(self.answer(late, TEACHING, form, course).status_code, 200)

    def test_alumni_form_reaches_alumni_only(self):
        form = self.form(ALUMNI, passed_from=2020, passed_to=2022, allow_anonymous=False)
        self.assertEqual(self.answer(self.students[0], ALUMNI, form).status_code, 404)
        self.assertEqual(self.answer(self.alum, ALUMNI, form, anonymous=True).status_code, 422)
        self.assertEqual(self.answer(self.alum, ALUMNI, form).status_code, 200)

    def test_modal_offers_both_ways(self):
        form = self.form(FACILITIES)
        page = self.as_(self.students[0]).get(FACILITIES.url("fill", form.pk, 0))
        self.assertContains(page, "Submit anonymously")
        self.assertContains(page, "Submit with my name")

    def test_missing_answers_are_named(self):
        form = self.form(FACILITIES, schema=table_schema())
        reply = self.answer(self.students[0], FACILITIES, form, answers={"facilities": {"r1": 5, "r2": "na"}})
        self.assertEqual(reply.status_code, 422)
        self.assertIn("9 rows are left", reply.json()["errors"]["facilities"])
        self.assertEqual(self.answer(self.students[0], FACILITIES, form, answers={"facilities": {"r1": 9}}).status_code, 422)

    def test_with_name_read_change_and_print(self):
        form = self.form(TEACHING)
        course = form.targets()[0].pk
        url = self.answer(self.students[0], TEACHING, form, course).json()["next"]
        self.assertContains(self.client.get(url), "Very Good (4)")
        self.answer(self.students[0], TEACHING, form, course, score=2)
        response = TEACHING.Response.objects.get()
        self.assertEqual((response.respondent, response.details["roll_no"], response.score), (self.students[0], "27900123001", 2.0))
        self.assertTrue(self.content(self.client.get(TEACHING.url("mine_pdf", response.pk))).startswith(b"%PDF"))
        self.assertEqual(self.as_(self.students[1]).get(url).status_code, 404)

    def test_anonymous_answer_has_no_trace_of_the_person(self):
        form, person = self.form(TEACHING), self.students[0]
        course = form.targets()[0].pk
        receipt = self.answer(person, TEACHING, form, course, anonymous=True).json()["receipt"]
        response = TEACHING.Response.objects.get()
        self.assertEqual((response.respondent, response.submitted_at, response.details, response.is_anonymous), (None, None, {}, True))
        stored = json.dumps({f.name: str(getattr(response, f.name)) for f in response._meta.fields})
        for trace in (person.full_name, person.roll_no, receipt, receipt.replace("-", "")):
            self.assertNotIn(trace, stored)
        self.assertNotIn(receipt, json.dumps(dict(self.client.session)))
        self.assertEqual(self.answer(person, TEACHING, form, course).status_code, 409)  # only once
        self.assertEqual(self.answer(person, TEACHING, form, course, anonymous=True).status_code, 409)
        self.assertContains(self.client.post(TEACHING.url("receipt"), {"code": receipt.lower()}), "Very Good (4)")
        self.assertTrue(self.content(self.client.post(TEACHING.url("receipt"), {"code": receipt, "pdf": "1"})).startswith(b"%PDF"))
        self.assertContains(self.client.post(TEACHING.url("receipt"), {"code": "AAAA-BBBB-CCCC"}), "No answer here has this code")
        self.assertFalse(self.org.activity.filter(text__contains=person.full_name).exists())

    def test_named_answers_cannot_turn_anonymous_later(self):
        form = self.form(FACILITIES)
        self.answer(self.students[0], FACILITIES, form)
        self.answer(self.students[0], FACILITIES, form, anonymous=True)
        self.assertFalse(FACILITIES.Response.objects.get().is_anonymous)


class ResultTests(Base):
    def test_small_anonymous_groups_are_held_back(self):
        form = self.form(FACILITIES)
        for person in self.students[:2]:
            self.answer(person, FACILITIES, form, anonymous=True)
        self.answer(self.students[2], FACILITIES, form)
        page = self.as_(self.hod).get(FACILITIES.url("results", form.pk))
        self.assertEqual((page.context["summary"]["responses"], page.context["held"]), (1, 2))
        hidden = FACILITIES.Response.objects.filter(is_anonymous=True).first()
        self.assertEqual(self.client.get(FACILITIES.url("response", form.pk, hidden.pk)).status_code, 404)
        self.answer(self.students[3], FACILITIES, form, anonymous=True)
        page = self.as_(self.hod).get(FACILITIES.url("results", form.pk))
        self.assertEqual((page.context["summary"]["responses"], page.context["held"]), (4, 0))
        self.assertNotContains(self.client.get(FACILITIES.url("form", form.pk)), "anonymous=")

    def test_a_rated_hod_does_not_see_names(self):
        form = self.form(TEACHING)
        own, other = form.targets()[1], form.targets()[0]
        self.answer(self.students[0], TEACHING, form, own.pk)
        self.answer(self.students[1], TEACHING, form, other.pk)
        about_own = TEACHING.Response.objects.get(target=own.pk)
        self.as_(self.hod)
        self.assertNotContains(self.client.get(TEACHING.url("results", form.pk) + f"?about={own.pk}"), "Student 001")
        self.assertNotContains(self.client.get(TEACHING.url("response", form.pk, about_own.pk)), "Student 001")
        book = load_workbook(io.BytesIO(self.content(self.client.get(TEACHING.url("excel", form.pk)))))
        names = [c.value for c in book["Responses"]["D"]]
        self.assertIn("Name hidden", names)
        self.assertIn("Student 002", names)
        self.assertContains(self.as_(self.hoi).get(TEACHING.url("response", form.pk, about_own.pk)), "Student 001")

    def test_attainment(self):
        form = self.form(COURSE, target_rating=3)
        for person, score in zip(self.students, (5, 4, 3, 2)):
            self.answer(person, COURSE, form, score=score)
        page = self.as_(self.hod).get(COURSE.url("results", form.pk))
        row = page.context["attainment"]["rows"][0]
        self.assertEqual((row["code"], row["average"], row["reached"], row["share"], row["level"]), ("CO1", 3.5, 3, 75.0, 3))
        book = load_workbook(io.BytesIO(self.content(self.client.get(COURSE.url("excel", form.pk)))))
        self.assertEqual([c.value for c in book["Attainment"][2]], ["CO1", "Explain layers", 3.5, 4, 3, 75, 3])

    def test_not_applicable_is_left_out_of_averages(self):
        form = self.form(FACILITIES, schema=table_schema())
        answers = {"facilities": {f"r{i}": "na" if i == 1 else 4 for i in range(1, 12)}}
        self.answer(self.students[0], FACILITIES, form, answers=answers)
        first = self.as_(self.hod).get(FACILITIES.url("results", form.pk)).context["summary"]["ratings"][0]
        self.assertEqual((first["average"], first["na_count"], first["answers"]), (None, 1, 0))
        self.assertEqual(FACILITIES.Response.objects.get().score, 4)

    def test_faculty_see_own_result_only_after_closing_and_without_names(self):
        form = self.form(TEACHING, share_with_faculty=True)
        course = form.targets()[0]
        for person in self.students[:3]:
            self.answer(person, TEACHING, form, course.pk)
        url = TEACHING.url("shared", form.pk, course.pk)
        self.assertEqual(self.as_(self.teacher).get(url).status_code, 404)
        TEACHING.Form.objects.filter(pk=form.pk).update(status="closed")
        page = self.client.get(url)
        self.assertContains(page, "More laboratory time")
        self.assertNotContains(page, "Student 00")
        self.assertContains(self.client.get(TEACHING.url("home")), "Networks")
        self.assertEqual(self.client.get(TEACHING.url("shared", form.pk, form.targets()[1].pk)).status_code, 404)

    def test_faculty_read_every_exit_result_without_names(self):
        outsider = self.staff("physics@one.edu", self.ece)
        for site in (COURSE, PROGRAM):
            form = self.form(site)
            form.schema["sections"].append(suggestions())
            form.save()
            draft = self.form(site, status="draft", title="Not ready")
            url, listed = site.url("shared", form.pk, 0), site.url("home")
            for person in self.students[:2]:
                self.answer(person, site, form)
            for user in (self.teacher, outsider):
                page = self.as_(user).get(listed)
                self.assertEqual([f.pk for f in page.context["page"]], [form.pk])
                self.assertContains(page, "Fewer than 3 answers")
                self.assertNotContains(page, "See result")
                self.assertEqual(self.client.get(url).status_code, 404)
            self.answer(self.students[2], site, form)
            page = self.as_(self.teacher).get(url)
            self.assertContains(page, "Result so far")
            self.assertNotContains(page, "More laboratory time")
            self.assertContains(page, "not shown while the form is running")
            site.Form.objects.filter(pk=form.pk).update(status="closed")
            for user in (self.teacher, outsider, self.hod2):
                self.assertContains(self.as_(user).get(site.url("open_results")), "See result")
                page = self.client.get(url)
                self.assertEqual((page.status_code, page.context["summary"]["overall"]), (200, 4.0), (site.key, user))
                self.assertNotContains(page, "Student 00")
                self.assertNotContains(page, 'id="responses"')
                self.assertNotContains(page, "Action taken")
                seen = site is PROGRAM or user == self.teacher
                (self.assertContains if seen else self.assertNotContains)(page, "More laboratory time")
            self.as_(outsider)
            self.assertEqual(self.client.get(site.url("shared", draft.pk, 0)).status_code, 404)
            for name in ("form", "results", "excel", "report", "zip"):
                self.assertEqual(self.client.get(site.url(name, form.pk)).status_code, 403, name)
            self.assertContains(self.client.get(site.url("open_results") + f"?department={self.ece.pk}"), "No result matches")
            for user in (self.students[0], self.alum, self.admin):
                self.assertEqual(self.as_(user).get(url).status_code, 403)
                self.assertEqual(self.client.get(site.url("open_results")).status_code, 403)
            away = Institute.objects.create(name=f"Away {site.key}", organization=self.group, address="A", city="B", state="C", pincode="700001", phone="9876543210")
            site.Form.objects.filter(pk=form.pk).update(institute=away)
            self.assertEqual(self.as_(outsider).get(url).status_code, 404)
        COURSE.Form.objects.update(institute=self.org, share_with_faculty=False)
        self.assertNotContains(self.as_(self.teacher).get(COURSE.url("shared", COURSE.Form.objects.get(status="closed").pk, 0)), "More laboratory time")
        self.assertEqual(self.client.get(FACILITIES.url("open_results")).status_code, 403)

    def test_faculty_summary_and_exports(self):
        form = self.form(TEACHING)
        for person in self.students[:3]:
            for course in form.targets():
                self.answer(person, TEACHING, form, course.pk, anonymous=True)
        self.as_(self.hoi)
        page = self.client.get(TEACHING.url("faculty"))
        self.assertEqual({r["person"].full_name: r["average"] for r in page.context["rows"]}, {"Teacher": 4.0, "Hod": 4.0})
        archive = zipfile.ZipFile(io.BytesIO(self.content(self.client.get(TEACHING.url("zip", form.pk)))))
        self.assertEqual(len(archive.namelist()), 6)
        self.assertTrue(all("Anonymous" in n for n in archive.namelist()))
        self.assertTrue(self.content(self.client.get(TEACHING.url("report", form.pk) + f"?about={form.targets()[0].pk}")).startswith(b"%PDF"))

    def written(self, address):
        """The text of a PDF, as it is handed to the printer."""
        with patch("core.feedback.pdf.P", side_effect=P) as calls:
            reply = self.client.get(address)
            self.assertTrue(self.content(reply).startswith(b"%PDF"))
        return [str(call.args[0]) for call in calls.call_args_list]

    def test_alumni_and_facilities_follow_the_printed_forms(self):
        User.objects.filter(pk=self.alum.pk).update(present_status="Higher Studies", batch="2016-20")
        expected = {ALUMNI: (self.alum, ["A.1. Programme Details", "A.2. Alumni Details", "B. Feedback on the Programme", "1. Curriculum and Practical Exposure", "*1", "3", "*13",
                                         "Very relevant (5)", "C. Suggestions for Improvement", "Signature of Alumni", "2016-20", "Alum One"]),
                    FACILITIES: (self.students[0], ["A.1. Programme Details", "A.2. Student Details", "B. Feedback on Institutional Facilities", "7. Overall", "*1", "12", "*16",
                                                    "Needs improvement (1)", "C. Suggestions for Improvement", "Student 001", "27900123001"])}
        for site, (person, texts) in expected.items():
            form = self.form(site)
            page = self.as_(person).get(site.url("fill", form.pk, 0))
            self.assertContains(page, texts[0])
            self.assertContains(page, '"partB"')
            self.answer(person, site, form)
            response = site.Response.objects.get(form=form)
            page = self.client.get(site.url("mine", response.pk))
            for text in texts:
                self.assertContains(page, text, msg_prefix=site.key)
            text = self.written(site.url("mine_pdf", response.pk))
            for each in texts:
                self.assertIn(each, text, site.key)
            self.as_(self.hod)
            blank = self.written(site.url("blank", form.pk))
            self.assertIn("A.2. Student Details (Optional, skip it if you like to give anonymous feedback)" if site is FACILITIES else "A.2. Alumni Details", " ".join(blank))
            self.assertNotIn(person.full_name, blank)

    def test_anonymous_printed_form_says_nothing_about_the_person(self):
        form = self.form(FACILITIES)
        for person in self.students:
            self.answer(person, FACILITIES, form, anonymous=True)
        response = FACILITIES.Response.objects.first()
        page = self.as_(self.hod).get(FACILITIES.url("response", form.pk, response.pk))
        self.assertContains(page, "Anonymous")
        self.assertNotContains(page, "tickbox on\">3rd")
        text = " ".join(self.written(FACILITIES.url("response_pdf", form.pk, response.pk)))
        for trace in ("Student 00", "27900123"):
            self.assertNotIn(trace, text)
        parts = FACILITIES.paper_parts(form, {"name": "Anonymous"}, department=self.cse)
        self.assertEqual([box["value"] for line in parts[0]["lines"] for box in line], [self.cse.name, "2026-27", "", "", ""])

    def test_answers_to_the_former_questions_use_the_new_layout(self):
        form = self.form(FACILITIES, schema=table_schema())
        self.answer(self.students[0], FACILITIES, form, answers={"facilities": {f"r{i}": "na" if i == 2 else 5 for i in range(1, 12)}})
        response = FACILITIES.Response.objects.get()
        page = self.client.get(FACILITIES.url("mine", response.pk))
        self.assertEqual([q["number"] for q in page.context["rated"][0]["questions"]], list(range(1, 12)))
        self.assertContains(page, "Not applicable<span class=\"visually-hidden\"> (chosen)")
        self.assertIn("Statement 11", self.written(FACILITIES.url("mine_pdf", response.pk)))

    def test_unanswered_forms_get_the_new_questions(self):
        from importlib import import_module

        from django.apps import apps
        for site, id, title in ((FACILITIES, "facilities", "Classrooms and Laboratories"), (ALUMNI, "teaching", "Curriculum and Practical Exposure")):
            step = import_module(f"{site.key}.migrations.0003_new_questions")
            former = {"sections": [section(id, "Former", grid(id, "Former", numbered(step.PARAMETERS), EXCELLENT_TO_POOR, na=True)), suggestions()]}
            changed = {"sections": [section(id, "Former", grid(id, "Former", numbered(["Our own", *step.PARAMETERS[1:]]), EXCELLENT_TO_POOR, na=True))]}
            fresh, own, used, closed = (self.form(site, schema=schema, status=status) for schema, status in ((former, "draft"), (changed, "draft"), (former, "published"), (former, "closed")))
            self.answer(self.alum if site is ALUMNI else self.students[0], site, used)
            step.renew(apps, None)
            titles = [site.Form.objects.get(pk=f.pk).schema["sections"][0]["title"] for f in (fresh, own, used, closed)]
            self.assertEqual(titles, [title, "Former", "Former", "Former"], site.key)

    def test_exports_say_when_an_answer_came(self):
        at = datetime.datetime(2024, 3, 9, 10, 35, tzinfo=datetime.timezone.utc)  # 04:05 in the afternoon in India
        for site in SITES.values():
            form = self.form(site, published_at=at - datetime.timedelta(days=2))
            person = self.alum if site is ALUMNI else self.students[0]
            self.answer(person, site, form, form.targets()[0].pk)
            site.Response.objects.update(submitted_at=at, submitted_on=at.date())
            response = site.Response.objects.get()
            self.as_(self.hod)
            self.assertIn("09 Mar 2024, 04:05 PM", self.written(site.url("response_pdf", form.pk, response.pk)), site.key)
            report = self.written(site.url("report", form.pk))
            for text in ("First response", "Last response", "Report prepared", "Published"):
                self.assertIn(f"{text}\u00a0:", report, site.key)
            self.assertIn("09 Mar 2024, 04:05 PM", report)
            self.assertIn("07 Mar 2024, 04:05 PM", report)
            book = load_workbook(io.BytesIO(self.content(self.client.get(site.url("excel", form.pk)))))
            row = dict(zip([c.value for c in book["Responses"][1]], [c.value for c in book["Responses"][2]]))
            self.assertEqual((row["Date"], row["Time"]), ("09 Mar 2024", "04:05 PM"), site.key)
            self.assertIn("Exported", book["Summary"]["A3"].value)
            self.assertContains(self.as_(person).get(site.url("mine", response.pk)), "09 Mar 2024, 04:05 PM")

    def test_time_never_points_to_a_person(self):
        """An anonymous answer has a date only, and someone who is rated sees no time either."""
        today = f"{timezone.localdate():%d %b %Y}"
        for site in (TEACHING, FACILITIES):
            form = self.form(site)
            target = form.targets()[-1].pk  # in the teaching form this is the HoD's own course
            for person in self.students[:3]:
                self.answer(person, site, form, target, anonymous=True)
            self.assertFalse(site.Response.objects.exclude(submitted_at=None).exists())
            self.answer(self.students[3], site, form, target)
            self.as_(self.hod)
            book = load_workbook(io.BytesIO(self.content(self.client.get(site.url("excel", form.pk)))))
            head = [c.value for c in book["Responses"][1]]
            rows = [dict(zip(head, [c.value for c in row])) for row in book["Responses"].iter_rows(min_row=2)]
            self.assertEqual({r["Date"] for r in rows}, {today})
            self.assertEqual(sum(r["Time"] == "Not stored" for r in rows), 3)
            if site is TEACHING:
                self.assertEqual(sum(r["Time"] == "Not shown" for r in rows), 1)
            for response in site.Response.objects.all():
                if response.is_anonymous or site is TEACHING:
                    self.assertIn(today, self.written(site.url("response_pdf", form.pk, response.pk)))

    def test_action_taken_reaches_students_when_shared(self):
        form = self.form(FACILITIES)
        self.answer(self.students[0], FACILITIES, form)
        self.as_(self.hod).post(FACILITIES.url("action", form.pk), {"action_taken": "New Wi-Fi"})
        self.assertNotContains(self.as_(self.students[0]).get(reverse("dashboard")), "New Wi-Fi")
        self.as_(self.hod).post(FACILITIES.url("action", form.pk), {"action_taken": "New Wi-Fi", "share_action": "on"})
        self.assertContains(self.as_(self.students[0]).get(reverse("dashboard")), "New Wi-Fi")

    def test_django_admin_does_not_connect_people_to_anonymous_answers(self):
        form = self.form(FACILITIES)
        self.answer(self.students[0], FACILITIES, form, anonymous=True)
        User.objects.filter(pk=self.admin.pk).update(is_staff=True, is_superuser=True)
        self.as_(User.objects.get(pk=self.admin.pk))
        response, entry = FACILITIES.Response.objects.get(), FACILITIES.Participation.objects.get(user=self.students[0])
        page = self.client.get(reverse("admin:facilities_feedback_response_change", args=[response.pk]))
        self.assertContains(page, "Anonymous")
        self.assertNotContains(page, "Student 001")
        page = self.client.get(reverse("admin:facilities_feedback_participation_change", args=[entry.pk]))
        self.assertFalse(re.search("anonymous", page.content.decode(), re.I))


class InstituteTests(Base):
    """The institute's name and logo, before and after signing in."""

    def second(self, name="Two Institute of Technology"):
        return Institute.objects.create(name=name, organization=self.group, address="A", city="Asansol", state="C", pincode="700001", phone="9876543210")

    def logo(self, org):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new("RGB", (900, 600), "red").save(buffer, "PNG")
        org.logo = SimpleUploadedFile("logo.png", buffer.getvalue())
        org.save()

    def test_short_names(self):
        name = "Durgapur Institute of Advanced Technology and Management"
        self.assertEqual([self.second(name).short_name, self.second(name).short_name, self.second("Rahul").short_name], ["DIATM", "DIATM2", "RAHUL"])

    def test_home_shows_the_platform_and_no_institute(self):
        self.logo(self.org)
        for user in (None, self.admin, self.students[0]):
            if user:
                self.as_(user)
            page = self.client.get("/")
            self.assertContains(page, "VoiceMark")
            self.assertContains(page, "img/logo-on-dark")
            self.assertNotContains(page, "One College")
            self.assertNotContains(page, self.org.logo_url)

    def test_pages_before_sign_in_show_only_the_platform(self):
        self.logo(self.org)
        self.second()
        self.as_(self.students[0]).get("/profile/")  # someone of this institute used the browser before
        self.client.post(reverse("logout"))
        for address in ("/", "/login/", "/login/?as=student", "/password/reset/", "/teaching-feedback/", "/register/"):
            page = self.client.get(address)
            self.assertContains(page, "VoiceMark", msg_prefix=address)
            for trace in ("One College", self.org.logo_url, "Institute:", "Choose your institute"):
                self.assertNotContains(page, trace, msg_prefix=address)

    def test_old_institute_links_open_the_sign_in_page(self):
        for address in ("/at/", "/at/OC/"):
            self.assertRedirects(self.client.get(address), "/login/")

    def test_every_signed_in_page_has_name_and_logo(self):
        self.logo(self.org)
        self.second()
        for user in (self.hoi, self.hod, self.teacher, self.students[0], self.alum):
            self.as_(user)
            for address in ("/profile/", "/notifications/", "/teaching-feedback/", "/alumni-feedback/", "/self-appraisal/"):
                page = self.client.get(address)
                self.assertContains(page, "One College")
                self.assertContains(page, self.org.logo_url)

    def test_logo_is_open_and_small(self):
        self.assertEqual(self.client.get(reverse("logo", args=["institute", self.org.pk])).status_code, 404)
        self.logo(self.org)
        from PIL import Image
        reply = self.client.get(self.org.logo_url)
        self.assertEqual((reply["Content-Type"], max(Image.open(io.BytesIO(reply.content)).size)), ("image/png", 256))
        self.org.logo.storage.delete(self.org.logo.name)
        self.assertEqual(self.org.logo_url, "")
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_same_roll_and_password_asks_for_the_institute(self):
        twin = User.objects.create_user("", PASSWORD, institute=self.second(), role="student", full_name="Twin", roll_no="27900123001")
        data = {"as": "student", "identifier": "27900123001", "password": PASSWORD}
        self.assertNotContains(self.client.post(reverse("login"), {**data, "password": "wrong"}), "Which institute")
        page = self.client.post(reverse("login"), data)
        self.assertContains(page, "Which institute are you from?")
        self.assertNotIn("_auth_user_id", self.client.session)
        token = page.context["token"]
        for bad in ({"token": token, "pick": self.hoi.pk}, {"token": token + "x", "pick": twin.pk}, {"pick": twin.pk}):
            self.client.post(reverse("login"), bad)
            self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post(reverse("login"), {"token": token, "pick": twin.pk})
        self.assertEqual(self.client.session["_auth_user_id"], str(twin.pk))

    def test_same_roll_with_another_password_signs_in_directly(self):
        twin = User.objects.create_user("", "Other-pass-9", institute=self.second(), role="student", full_name="Twin", roll_no="27900123001")
        self.client.post(reverse("login"), {"as": "student", "identifier": "27900123001", "password": "Other-pass-9"})
        self.assertEqual(self.client.session["_auth_user_id"], str(twin.pk))

    def test_hoi_changes_the_short_name(self):
        self.logo(self.org)
        self.second()
        self.as_(self.hoi)
        data = {"name": "One College", "kind": "college", "address": "Road", "city": "Durgapur", "state": "WB", "pincode": "713212", "phone": "9876543210"}
        self.assertContains(self.client.post(reverse("own_institute"), {**data, "short_name": "tit"}), "already uses this short name")
        self.assertContains(self.client.post(reverse("own_institute"), {**data, "short_name": "ONE-1"}, follow=True), 'value="ONE-1"')

    def test_django_admin_shows_the_organisation(self):
        User.objects.filter(pk=self.admin.pk).update(is_staff=True, is_superuser=True)
        self.assertContains(self.as_(self.admin).get("/admin/"), "One Trust")


class OrganisationTests(Base):
    """Organisation (administrator, Director, Chairman), its institutes (HoI), their departments (HoD)."""

    PLACE = {"address": "A", "city": "B", "state": "C", "pincode": "713212", "phone": "0343 2520000"}

    def picture(self):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new("RGB", (300, 300), "blue").save(buffer, "PNG")
        return SimpleUploadedFile("logo.png", buffer.getvalue())

    def officer(self, key, name, **extra):
        data = {"full_name": name, "designation": key.title(), "email": f"{name.lower()}@new.edu", "contact_no": "9876543210", "password": "Welcome1", **extra}
        return {f"{key}-{k}": v for k, v in data.items()}

    def registration(self, **extra):
        return {"name": "New Trust", **self.PLACE, "full_name": "Boss", "designation": "Registrar", "admin_contact": "9876543210", "admin_email": "Boss@New.edu",
                "password1": PASSWORD, "password2": PASSWORD, **self.officer("director", "Dora"), **self.officer("chairman", "Charu"), **extra}

    def institute(self, **extra):
        return {"name": "New College", "short_name": "NC", "kind": "college", "affiliation": "State University", **self.PLACE, "logo": self.picture(),
                **self.officer("hoi", "Hema", designation="Principal"), **extra}

    def new_head(self, **extra):
        return {"full_name": "Dr. New Head", "email": "New.Head@one.edu", "designation": "Head of Department", "contact_no": "9876543210",
                "new_department": "Civil Engineering", "default_password": "Welcome1", **extra}

    def test_from_registration_to_a_working_hod(self):
        page = self.client.post(reverse("register"), self.registration(), follow=True)
        boss = User.objects.get(email="boss@new.edu")
        trust = boss.organization
        self.assertEqual((boss.role, boss.institute, trust.name, trust.institutes.count()), ("admin", None, "New Trust", 0))
        self.assertEqual([trust.officer(r).full_name for r in ("director", "chairman")], ["Dora", "Charu"])
        self.assertContains(page, "Add your institutes")
        self.assertRedirects(self.client.get(reverse("faculty_add")), reverse("institute_add"))
        self.client.post(reverse("institute_add"), self.institute())
        college = trust.institutes.get()
        hoi = college.head
        self.assertEqual((hoi.full_name, hoi.is_hoi, hoi.organization, college.short_name), ("Hema", True, trust, "NC"))
        self.assertContains(self.client.get(reverse("institutes")), "Hema")
        self.assertEqual(self.client.get(reverse("head_add")).status_code, 403)
        User.objects.filter(pk=hoi.pk).update(must_change_password=False)
        self.as_(User.objects.get(pk=hoi.pk)).post(reverse("head_add"), self.new_head())
        head = User.objects.get(email="new.head@one.edu")
        self.assertEqual((head.is_hod, head.department.name, head.added_by, head.institute, head.organization), (True, "Civil Engineering", hoi, college, trust))
        self.client.logout()
        self.client.post(reverse("login"), {"as": "staff", "identifier": "new.head@one.edu", "password": "Welcome1"})
        self.assertRedirects(self.client.get("/dashboard/"), reverse("password_change"))
        self.client.post(reverse("password_change"), {"old_password": "Welcome1", "new_password1": PASSWORD, "new_password2": PASSWORD})
        for address in ("/dashboard/", "/people/students/", "/people/alumni/add/", "/teaching-feedback/forms/new/"):
            page = self.client.get(address)
            self.assertContains(page, "New College")
            self.assertContains(page, college.logo_url)

    def test_registration_needs_the_director_and_the_chairman(self):
        for extra, message in (({"name": "one  trust"}, "already registered"), ({"admin_email": "hoi@one.edu"}, "already exists"), ({"director-full_name": ""}, "This field is required"),
                               ({"chairman-password": ""}, "This field is required"), ({"chairman-email": "dora@new.edu"}, "Each person needs a different email"),
                               ({"director-email": "hod@one.edu"}, "already in use")):
            self.assertContains(self.client.post(reverse("register"), self.registration(**extra)), message)
        self.assertEqual(Organization.objects.count(), 1)

    def test_officers_sign_in_as_administrator_and_use_the_same_portal(self):
        director = User.objects.create_user("d@one.edu", PASSWORD, organization=self.group, role="director", full_name="Dir", designation="Director", fills_appraisal=False)
        login = {"identifier": "d@one.edu", "password": PASSWORD}
        self.assertContains(self.client.post(reverse("login"), {**login, "as": "staff"}), "signs in under Administrator")
        self.client.post(reverse("login"), {**login, "as": "admin"})
        self.assertEqual(self.client.session["_auth_user_id"], str(director.pk))
        page = self.client.get("/dashboard/", follow=True)
        for text in ("One Trust", "Forms to review", "Institutions", "Waiting for your remark"):
            self.assertContains(page, text)
        for name in ("institutes", "institute_add", "organisation", "departments", "faculty", "faculty_add", "cycles", "activity"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name in ("heads", "own_institute"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.get(reverse("people", args=["students"])).status_code, 200)
        # a new password for oneself does not end the session
        self.client.post(reverse("organisation"), {"form": "director", **self.officer("director", "Dir", email="d@one.edu")})
        self.assertEqual(self.client.get(reverse("institutes")).status_code, 200)
        director.refresh_from_db()
        self.assertTrue(director.check_password("Welcome1"))

    def test_departments_are_assigned_to_an_institute(self):
        self.as_(self.admin)
        page = self.client.get(reverse("departments"))
        self.assertContains(page, "One College")
        two = Institute.objects.create(name="Second", organization=self.group, **self.PLACE)
        self.assertIn("institute", self.client.post(reverse("departments"), {"name": "Physics"}).context["form"].errors)
        self.client.post(reverse("departments"), {"name": "Physics", "institute": two.pk})
        physics = two.departments.get()
        self.assertEqual({d.name for d, _ in self.client.get(reverse("departments")).context["rows"]}, {"Physics", self.cse.name, "Electronics"})
        self.assertEqual({d.name for d, _ in self.client.get(reverse("departments") + f"?institute={two.pk}").context["rows"]}, {"Physics"})
        # an empty department can move to another institute, one with people cannot
        self.client.post(reverse("departments"), {"id": physics.pk, "name": "Physics", "institute": self.org.pk})
        self.client.post(reverse("departments"), {"id": self.cse.pk, "name": "Computing", "institute": two.pk})
        physics.refresh_from_db()
        self.cse.refresh_from_db()
        self.assertEqual((physics.institute, self.cse.institute, self.cse.name), (self.org, self.org, "Computing"))
        self.assertContains(self.client.post(reverse("departments"), {"name": "physics", "institute": self.org.pk}), "already has a department with this name")
        foreign = Institute.objects.create(name="Elsewhere", organization=Organization.objects.create(name="Other", **self.PLACE), **self.PLACE)
        self.client.post(reverse("departments"), {"name": "Chemistry", "institute": foreign.pk})
        self.assertFalse(foreign.departments.exists())

    def test_staff_and_students_read_the_organisation(self):
        two = Institute.objects.create(name="Second", organization=self.group, **self.PLACE)
        closed = Institute.objects.create(name="Closed One", organization=self.group, is_active=False, **self.PLACE)
        Department.objects.create(institute=two, name="Physics")
        Institute.objects.create(name="Elsewhere", organization=Organization.objects.create(name="Other", **self.PLACE), **self.PLACE)
        User.objects.filter(pk=self.hod.pk).update(contact_no="9876500099")
        for user in (self.hoi, self.hod, self.teacher, self.students[0]):
            page = self.as_(user).get(reverse("institutes"))
            self.assertEqual([i.name for i in page.context["institutes"]], ["One College", "Second"], user)
            for text in (closed.name, "Elsewhere", "<form method=\"post\" action=\"/inst", "/institutions/add/", f"/institutions/{self.org.pk}/"):
                self.assertNotContains(page, text)
            self.assertContains(page, f'<a href="{reverse("departments")}"><i')
            page = self.client.get(reverse("departments"))
            self.assertEqual({d.name for d, _ in page.context["rows"]}, {self.cse.name, "Electronics"})
            self.assertContains(page, "hod@one.edu")
            self.assertContains(page, "9876500099")
            self.assertEqual({d.name for d, _ in self.client.get(reverse("departments") + "?institute=").context["rows"]}, {self.cse.name, "Electronics", "Physics"})
            if user != self.hoi:
                self.assertNotContains(page, "Add a department")
                self.assertNotContains(page, "edit=")
                self.assertEqual(self.client.post(reverse("departments"), {"name": "Botany", "institute": self.org.pk}).status_code, 403)
                self.assertEqual(self.client.post(reverse("department_delete", args=[self.ece.pk])).status_code, 403)
            for name, args in (("institute_add", []), ("institute_edit", [self.org.pk])):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)
            self.assertEqual(self.client.post(reverse("institute_remove", args=[two.pk])).status_code, 403)
        for name in ("institutes", "departments"):
            self.assertEqual(self.as_(self.alum).get(reverse(name)).status_code, 403)

    def test_hoi_keeps_the_departments_of_the_own_institute(self):
        two = Institute.objects.create(name="Second", organization=self.group, **self.PLACE)
        there = Department.objects.create(institute=two, name="Physics")
        self.as_(self.hoi)
        self.client.post(reverse("departments"), {"name": "Botany", "code": "BOT", "institute": two.pk})  # always the own institute
        made = Department.objects.get(name="Botany")
        self.assertEqual((made.institute, made.code), (self.org, "BOT"))
        self.client.post(reverse("departments"), {"id": made.pk, "name": "Plant Science", "code": "PS"})
        made.refresh_from_db()
        self.assertEqual((made.institute, made.name, made.code), (self.org, "Plant Science", "PS"))
        self.assertContains(self.client.post(reverse("departments"), {"name": "electronics"}), "already has a department with this name")
        page = self.client.get(reverse("departments") + "?institute=")
        self.assertContains(page, f"edit={made.pk}")
        self.assertNotContains(page, f"edit={there.pk}")
        self.assertEqual(self.client.post(reverse("departments"), {"id": there.pk, "name": "Mine"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("department_delete", args=[there.pk])).status_code, 404)
        self.client.post(reverse("department_delete", args=[made.pk]))
        self.assertFalse(Department.objects.filter(pk=made.pk).exists())

    def test_new_department_gets_a_short_name(self):
        self.as_(self.hoi)
        page = self.client.post(reverse("head_add"), self.new_head(new_department="", new_department_code="CE"))
        self.assertIn("new_department", page.context["form"].errors)
        self.client.post(reverse("head_add"), self.new_head(new_department_code="CE"))
        self.assertEqual(self.org.departments.get(name="Civil Engineering").code, "CE")

    def test_activity_is_last_in_the_menu(self):
        for user, name in ((self.admin, "activity"), (self.hoi, "feedback_activity"), (self.hod, "feedback_activity")):
            page = self.as_(user).get(reverse("dashboard"), follow=True).content.decode()
            menu = page[page.index("<nav data-nav>"):page.index("</nav>")]
            self.assertEqual(menu[menu.rindex('href="') + 6:].split('"')[0], reverse(name), user)

    def test_departments_need_an_institute_first(self):
        Institute.objects.filter(pk=self.org.pk).update(is_active=False)
        self.assertRedirects(self.as_(self.admin).get(reverse("departments")), reverse("institute_add"))

    def test_administrator_changes_the_director(self):
        self.as_(self.admin)
        send = lambda **extra: self.client.post(reverse("organisation"), {"form": "director", **self.officer("director", "Dora", **extra)}, follow=True)
        send()
        first = self.group.officer("director")
        self.assertTrue(first.check_password("Welcome1") and first.must_change_password)
        send(full_name="Dora Sen", password="")
        first.refresh_from_db()
        self.assertEqual((first.full_name, first.check_password("Welcome1")), ("Dora Sen", True))
        self.assertContains(send(replace="on"), "email of the present person")
        self.assertContains(send(full_name="Dev", email="dev@new.edu", replace="on", password=""), "first password")
        send(full_name="Dev", email="dev@new.edu", replace="on")
        first.refresh_from_db()
        self.assertEqual((self.group.officer("director").full_name, first.is_active), ("Dev", False))

    def test_edit_an_institute_and_its_hoi(self):
        self.as_(self.admin)
        url = reverse("institute_edit", args=[self.org.pk])
        same = self.institute(name="One College", short_name="OC", **self.officer("hoi", "Hoi", email="hoi@one.edu", designation="Principal", password=""))
        self.client.post(url, {**same, "affiliation": "MAKAUT", "hoi-contact_no": "9000000009"})
        self.hoi.refresh_from_db()
        self.org.refresh_from_db()
        self.assertEqual((self.org.affiliation, self.hoi.contact_no, self.hoi.check_password(PASSWORD)), ("MAKAUT", "9000000009", True))
        # someone from the faculty list takes over
        self.client.post(url, {**same, "logo": self.picture(), "hoi-full_name": "Teacher", "hoi-email": "teacher@one.edu", "hoi-replace": "on"})
        self.assertEqual((self.org.head, User.objects.get(pk=self.hoi.pk).authority), (self.teacher, ""))
        self.assertTrue(User.objects.get(pk=self.teacher.pk).check_password(PASSWORD))

    def test_remove_and_bring_back_an_institute(self):
        self.as_(self.admin).post(reverse("institute_add"), self.institute())
        empty = Institute.objects.get(name="New College")
        self.client.post(reverse("institute_remove", args=[empty.pk]))
        self.assertFalse(Institute.objects.filter(pk=empty.pk).exists() or User.objects.filter(email="hema@new.edu").exists())
        browser = self.client_class()
        browser.force_login(self.students[0])
        self.client.post(reverse("institute_remove", args=[self.org.pk]))
        self.org.refresh_from_db()
        self.assertFalse(self.org.is_active)
        self.assertRedirects(browser.get("/dashboard/"), reverse("login"))
        browser.post(reverse("login"), {"as": "student", "identifier": self.students[0].roll_no, "password": PASSWORD})
        self.assertNotIn("_auth_user_id", browser.session)
        self.client.post(reverse("institute_restore", args=[self.org.pk]))
        browser.post(reverse("login"), {"as": "student", "identifier": self.students[0].roll_no, "password": PASSWORD})
        self.assertIn("_auth_user_id", browser.session)

    def test_an_administrator_keeps_only_the_own_organisation(self):
        other = Institute.objects.create(name="Elsewhere", organization=Organization.objects.create(name="Other", **self.PLACE), **self.PLACE)
        dept = Department.objects.create(institute=other, name="X")
        self.as_(self.admin)
        self.assertEqual(self.client.get(reverse("institute_edit", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("institute_remove", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("department_delete", args=[dept.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("departments") + f"?institute={other.pk}").context["chosen"], None)

    def test_faculty_and_departments_of_two_institutes(self):
        two = Institute.objects.create(name="Second", organization=self.group, **self.PLACE)
        self.as_(self.admin)
        self.client.post(reverse("departments"), {"institute": two.pk, "name": "Computer Science and Engineering"})
        dept = two.departments.get()
        person = {"institute": two.pk, "full_name": "T", "email": "t@one.edu", "employee_code": "teacher@o", "designation": "Lecturer", "department": dept.pk,
                  "date_of_joining": "2015-07-01", "date_of_birth": "1985-01-01", "contact_no": "9876543210", "qualification": "M.Tech", "default_password": "Welcome1", "authority": "hod"}
        self.assertIn("department", self.client.post(reverse("faculty_add"), {**person, "department": self.cse.pk}).context["form"].errors)
        self.client.post(reverse("faculty_add"), person)
        added = User.objects.get(email="t@one.edu")
        self.assertEqual((added.institute, added.authority), (two, ""))
        listed = lambda query: {p.full_name for p in self.client.get(reverse("faculty") + query).context["page"]}
        self.assertEqual(listed(f"?institute={two.pk}"), {"T"})
        self.assertIn("Teacher", listed(""))
        self.assertEqual({r["person"].full_name for r in self.as_(self.hoi).get(TEACHING.url("faculty")).context["rows"]}, set())


class FacultyByHeadsTests(Base):
    """The Head of Institute and the heads of department add faculty too."""

    def new(self, **extra):
        return {"full_name": "New Teacher", "email": "new@one.edu", "employee_code": "N1", "designation": "Lecturer", "department": self.cse.pk, "date_of_joining": "2020-07-01",
                "date_of_birth": "1990-01-01", "contact_no": "9876500001", "qualification": "M.Tech", "default_password": "Welcome1", "fills_appraisal": "on", **extra}

    def test_hoi_adds_to_any_department(self):
        self.as_(self.hoi).post(reverse("faculty_add"), self.new(department=self.ece.pk))
        made = User.objects.get(email="new@one.edu")
        self.assertEqual((made.institute, made.department, made.added_by, made.role, made.authority, made.must_change_password), (self.org, self.ece, self.hoi, "employee", "", True))
        self.client.post(reverse("faculty_add"), self.new(email="n2@one.edu", employee_code="N2", department="", new_department="Physics", new_department_code="PHY"))
        self.assertEqual(User.objects.get(email="n2@one.edu").department.short, "PHY")
        self.assertContains(self.client.get(reverse("feedback_activity")), "New Teacher")

    def test_hod_adds_to_the_own_department_only(self):
        reply = self.as_(self.hod).post(reverse("faculty_add"), self.new(department=self.ece.pk))
        self.assertIn("department", reply.context["form"].errors)
        self.client.post(reverse("faculty_add"), self.new(new_department="Physics"))
        made = User.objects.get(email="new@one.edu")
        self.assertEqual((made.department, made.added_by), (self.cse, self.hod))
        self.client.post(reverse("faculty_edit", args=[made.pk]), self.new(full_name="Changed Name"))
        made.refresh_from_db()
        self.assertEqual(made.full_name, "Changed Name")
        self.assertEqual(self.client.post(reverse("faculty_password", args=[made.pk]), {"new_password": "Other-77"}).status_code, 302)
        made.refresh_from_db()
        self.assertTrue(made.check_password("Other-77"))
        self.assertEqual(self.client.post(reverse("faculty_delete", args=[made.pk])).status_code, 302)
        self.assertFalse(User.objects.filter(pk=made.pk).exists())

    def test_nobody_changes_an_equal_or_higher_office(self):
        for user, person in ((self.hod, self.hod), (self.hod, self.hoi), (self.hoi, self.hoi)):
            for name in ("faculty_edit", "faculty_password", "faculty_active", "faculty_delete"):
                self.assertEqual(self.as_(user).post(reverse(name, args=[person.pk])).status_code, 403, (user, person, name))
        self.assertEqual(self.as_(self.hod).post(reverse("faculty_active", args=[self.hod2.pk])).status_code, 404)
        self.assertEqual(self.as_(self.hoi).get(reverse("faculty_edit", args=[self.hod.pk])).status_code, 200)

    def upload(self, *rows, **data):
        from core.services.faculty_excel import COLUMNS
        book = Workbook()
        book.active.append([c[1] for c in COLUMNS])
        for row in rows:
            book.active.append(row)
        buffer = io.BytesIO()
        book.save(buffer)
        return self.client.post(reverse("faculty_import_check"), {"file": SimpleUploadedFile("f.xlsx", buffer.getvalue()), **data}).json()

    def test_a_short_name_makes_no_second_department(self):
        self.ece.code = "ECE"
        self.ece.save()
        before = self.org.departments.count()
        base = ["Welcome1", "01-07-2020", "Lecturer", "9876500001", "01-01-1990", "M.Tech", None]
        rows = [[self.org.short_name, dept, f"F{n}", f"f{n}@one.edu", base[0], f"Y{n}", *base[1:]] for n, dept in enumerate(("ece", "Electronics", "ECE"))]
        result = self.as_(self.hoi) and self.upload(*rows, save="1")
        self.assertEqual((result["counts"]["new"], result["new_departments"]), (3, []), result)
        self.client.post(reverse("faculty_add"), self.new(department="", new_department="ece"))
        self.assertEqual((self.org.departments.count(), self.ece.members.filter(role="employee", added_by=self.hoi).count()), (before, 4))
        result = self.upload([self.org.short_name, "Physics", "G", "g@one.edu", "Welcome1", "G1", *base[1:]], ["Elsewhere", "ECE", "H", "h@one.edu", "Welcome1", "H1", *base[1:]])
        self.assertEqual((result["new_departments"], [r["status"] for r in result["rows"]]), (["Physics"], ["new", "error"]))

    def test_excel(self):
        def row(name, department, code, email=None):
            return [None, department, name, email or f"{code.lower()}@one.edu", "Welcome1", code, "01-07-2020", "Lecturer", "9876500001", "01-01-1990", "M.Tech", None]
        self.as_(self.hod)
        reply = self.upload(row("One", "CSE", "X1"), row("Two", None, "X2"), row("Three", "Electronics", "X3"), row("Head", "CSE", "X4", "hod@one.edu"), update="1", save="1")
        self.assertEqual([r["status"] for r in reply["rows"]], ["new", "new", "error", "error"], reply)
        made = User.objects.get(email="x2@one.edu")
        self.assertEqual((made.department, made.added_by), (self.cse, self.hod))
        self.assertFalse(Department.objects.filter(name="CSE").exists())
        book = load_workbook(io.BytesIO(self.content(self.client.get(reverse("faculty_import_format")))))
        self.assertEqual([c.value for c in book["Lists"]["E"] if c.value][1:], [self.cse.name])
        reply = self.as_(self.hoi) and self.upload(row("Four", "Electronics", "X5"), save="1")
        self.assertEqual(reply["counts"]["new"], 1, reply)


class TeachingPerformanceTests(Base):
    """What the students said about the teaching is for the person and the offices above, never for colleagues."""

    def setUp(self):
        super().setUp()
        self.taught = self.form(TEACHING, title="T1")
        self.course = next(t for t in self.taught.targets() if t.faculty == self.teacher)
        for person, score in zip(self.students, (5, 4, 3, 4)):
            self.answer(person, TEACHING, self.taught, self.course.pk, score=score, anonymous=person is self.students[0])

    def close(self):
        TEACHING.Form.objects.update(status="closed")

    def page(self, user, person=None, query=""):
        return self.as_(user).get(reverse("faculty_detail", args=[(person or self.teacher).pk]) + query)

    def test_offices_above_see_it_and_colleagues_do_not(self):
        colleague = self.staff("colleague@one.edu", self.cse)
        for user in (self.admin, self.hoi, self.hod):
            data = self.page(user).context["performance"]
            self.assertEqual((data["responses"], data["average"]), (3, 3.67), user)  # the single anonymous answer is held back
            self.assertEqual(self.client.get(reverse("faculty_performance", args=[self.teacher.pk])).status_code, 200)
        page = self.page(colleague)
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(page.context["performance"])
        for text in ("Student feedback on teaching", "Date of birth", "Self-appraisals", "Reset password"):
            self.assertNotContains(page, text)
        self.assertEqual(self.client.get(reverse("faculty_performance", args=[self.teacher.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("faculty")), "Teaching (of 5)")
        self.assertIsNone(self.page(self.hod, self.hoi).context["performance"])

    def test_own_performance_after_the_last_date(self):
        data = self.page(self.teacher).context["performance"]
        self.assertEqual((data["average"], data["courses"][0]["reason"][:20]), (None, "Shown after the last"))
        self.close()
        page = self.page(self.teacher)
        data = page.context["performance"]
        self.assertEqual((data["own"], data["responses"], data["average"]), (True, 4, 4.0))
        self.assertTrue(data["sections"] and data["strong"] and data["questions"])
        self.assertEqual((data["comments"], data["hidden_comments"]), ([], True))
        for person in self.students:
            self.assertNotContains(page, person.full_name)
        TEACHING.Form.objects.update(share_with_faculty=True)
        self.assertEqual(len(self.page(self.teacher).context["performance"]["comments"]) > 0, True)
        self.assertTrue(self.content(self.client.get(reverse("faculty_performance", args=[self.teacher.pk]))).startswith(b"%PDF"))

    def test_too_few_answers_are_not_shown_to_the_person(self):
        TEACHING.Response.objects.filter(pk__in=list(TEACHING.Response.objects.values_list("pk", flat=True)[:2])).delete()
        self.close()
        data = self.page(self.teacher).context["performance"]
        self.assertEqual((data["average"], data["courses"][0]["reason"]), (None, "Too few responses to show"))

    def test_years_and_department(self):
        self.close()
        old = self.form(TEACHING, title="T0", academic_year="2025-26", status="closed")
        self.assertEqual(self.page(self.hoi).context["performance"]["years"], ["2026-27", "2025-26"])
        self.assertIsNone(self.page(self.hoi, query="?year=2025-26").context["performance"]["average"])
        self.assertIsNone(self.page(self.teacher).context["performance"]["others"])
        self.assertEqual(old.targets()[0].faculty, self.teacher)
        self.assertEqual(self.as_(self.hoi).get(reverse("faculty")).status_code, 200)
        self.assertContains(self.client.get(reverse("faculty")), '<td class="text-end num fw-semibold">4.0</td>')


class HeadOfInstituteTests(Base):
    """The Head of Institute adds the heads of department."""

    new_head = OrganisationTests.new_head

    def test_only_the_hoi_reaches_the_heads(self):
        for user in (self.admin, self.hod, self.teacher, self.students[0], self.alum):
            for address in (reverse("heads"), reverse("head_add"), reverse("head_edit", args=[self.hod.pk])):
                self.assertEqual(self.as_(user).get(address).status_code, 403, (user, address))
        self.as_(self.hoi)
        self.assertContains(self.client.get(reverse("heads")), "Hod2")
        self.assertEqual(self.client.get(reverse("head_edit", args=[self.teacher.pk])).status_code, 404)

    def test_one_head_for_a_department(self):
        self.as_(self.hoi)
        self.assertContains(self.client.post(reverse("head_add"), self.new_head(new_department="", department=self.cse.pk)), "is already head of this department")
        self.assertContains(self.client.post(reverse("head_add"), {"form": "appoint", "person": self.teacher.pk}), "is already head of this department")

    def test_step_down_and_appoint_from_faculty(self):
        self.as_(self.hoi).post(reverse("head_change", args=[self.hod.pk]), {"action": "step_down"})
        self.client.post(reverse("head_add"), {"form": "appoint", "person": self.teacher.pk})
        self.assertEqual(User.objects.get(pk=self.teacher.pk).is_hod, True)
        self.assertTrue(self.teacher.notifications.exists())
        self.assertEqual(self.as_(self.hod).get(reverse("people_add", args=["students"])).status_code, 403)
        self.assertEqual(self.as_(self.teacher).get(reverse("people_add", args=["students"])).status_code, 200)

    def test_change_password_deactivate_and_delete(self):
        self.as_(self.hoi)
        self.client.post(reverse("head_password", args=[self.hod2.pk]), {"new_password": "Welcome2"})
        self.client.post(reverse("head_change", args=[self.hod2.pk]), {"action": "active"})
        self.hod2.refresh_from_db()
        self.assertTrue(self.hod2.check_password("Welcome2") and not self.hod2.is_active)
        self.client.post(reverse("head_add"), self.new_head(new_department="", department=self.ece.pk))
        self.assertContains(self.client.post(reverse("head_change", args=[self.hod2.pk]), {"action": "active"}, follow=True), "already has another head")
        self.client.post(reverse("head_change", args=[self.hod2.pk]), {"action": "delete"})
        self.assertFalse(User.objects.filter(pk=self.hod2.pk).exists())
        self.form(TEACHING)  # the HoD teaches a course in it
        self.client.post(reverse("head_change", args=[self.hod.pk]), {"action": "delete"})
        self.assertTrue(User.objects.filter(pk=self.hod.pk).exists())

    def test_hoi_does_not_keep_administrators(self):
        self.as_(self.hoi)
        office = {"form": "admin", "full_name": "Office", "email": "office@one.edu", "designation": "Clerk", "contact_no": "9876543210", "default_password": "Welcome1"}
        self.client.post(reverse("organisation"), office)
        self.assertFalse(User.objects.filter(email="office@one.edu").exists())
        self.assertEqual(self.client.post(reverse("admin_active", args=[self.admin.pk])).status_code, 403)
        self.as_(self.admin).post(reverse("organisation"), office)
        self.assertTrue(User.objects.get(email="office@one.edu").is_admin)


class SampleRecordsTests(Base):
    """seed_sample puts the records of a JSON file on the portal. The real file is cut down to one institute here."""

    def setUp(self):
        super().setUp()
        from pathlib import Path

        from django.conf import settings
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        data = json.loads((settings.BASE_DIR / "sample-records.json").read_text(encoding="utf-8"))
        group = data["organisations"][0]
        polytechnic = group["institutes"][1]
        polytechnic["departments"] = polytechnic["departments"][:1]
        department = polytechnic["departments"][0]
        department["students"], department["alumni"] = department["students"][::3], department["alumni"][:5]
        polytechnic["feedback_forms"] = [f for f in polytechnic["feedback_forms"] if f.get("department") in (None, department["name"])]
        rolls = {p["roll_no"] for p in department["students"]} | {p["employee_code"] for p in department["faculty"]}
        polytechnic["grievances"] = [g for g in polytechnic["grievances"] if g["submitted_by"] in rolls]
        group["institutes"], data["organisations"] = [polytechnic], [group]
        for year in group["self_appraisal_years"]:
            year["institutes"] = ["PDP"]
        (self.folder / "sample-logos").mkdir()
        for item in (group, polytechnic):
            shutil.copy(settings.BASE_DIR / item["logo"], self.folder / item["logo"])
        self.data, self.group, self.department = data, group, department

    def run_it(self, **options):
        from django.core.management import call_command
        file = self.folder / "records.json"
        file.write_text(json.dumps(self.data), encoding="utf-8")
        call_command("seed_sample", file=str(file), stdout=io.StringIO(), **options)

    def test_the_file_decides_what_is_loaded(self):
        before = (Organization.objects.count(), User.objects.count())
        self.department["students"][0].update(name="Changed In The File", batch="2025-29", password="Own-pass-7")
        self.run_it()
        institute = Institute.objects.get(short_name="PDP")
        self.assertTrue(institute.logo_url and institute.organization.logo_url)
        self.assertEqual(institute.organization.officer("director").email, "director@pet.example")
        student = User.objects.get(full_name="Changed In The File")
        self.assertEqual((student.batch, student.department.name, student.roll_no), ("2025-29", self.department["name"], self.department["students"][0]["roll_no"]))
        self.assertEqual([institute.users.filter(role=r).count() for r in ("student", "alumni", "employee")],
                         [len(self.department["students"]), 5, len(self.department["faculty"]) + 2])
        teacher = next(p for p in self.department["faculty"] if p["self_appraisals"] and p["self_appraisals"][0]["status"] == "completed")
        form = User.objects.get(email=teacher["login"]).submissions.get(cycle__academic_year=teacher["self_appraisals"][0]["year"])
        self.assertEqual({r.stage: r.signed_name for r in form.reviews.all()}, teacher["self_appraisals"][0]["signed_by"])
        self.assertEqual(institute.grievances.count(), len(self.data["organisations"][0]["institutes"][0]["grievances"]))
        for tab, login, password in (("admin", "chairman@pet.example", "Demo@12345"), ("staff", "hoi@pdp.example", "Demo@12345"), ("student", student.roll_no, "Own-pass-7")):
            browser = self.client_class()
            browser.post(reverse("login"), {"as": tab, "identifier": login, "password": password})
            self.assertIn("_auth_user_id", browser.session, login)
            self.assertEqual(browser.get("/dashboard/", follow=True).status_code, 200)
        self.run_it(remove=True)
        self.assertEqual((Organization.objects.count(), User.objects.count()), before)

    def test_mistakes_in_the_file_are_explained_and_nothing_is_loaded(self):
        from copy import deepcopy

        from django.core.management.base import CommandError
        good, before = deepcopy(self.data), User.objects.count()

        def refuse(change, message):
            self.data = deepcopy(good)
            change(self.data["organisations"][0])
            with self.assertRaisesMessage(CommandError, message):
                self.run_it()
            self.assertEqual(User.objects.count(), before)

        refuse(lambda g: g.pop("director"), 'Palashdanga Education Trust: "director" is missing.')
        refuse(lambda g: g["chairman"].update(login="hod@one.edu"), "already belong to someone on this portal: hod@one.edu")
        refuse(lambda g: g["chairman"].update(login=g["director"]["login"]), "more than once: director@pet.example")
        refuse(lambda g: g["institutes"][0].update(logo="sample-logos/none.png"), 'the logo "sample-logos/none.png" is not there')
        refuse(lambda g: g["institutes"][0]["departments"][0]["faculty"][0].update(date_of_joining="1/7/2015"), "Write dates as 2026-12-31")
        refuse(lambda g: g["institutes"][0]["departments"][0]["students"][1].update(roll_no=g["institutes"][0]["departments"][0]["students"][0]["roll_no"]), "Nothing was loaded")
        refuse(lambda g: g["self_appraisal_years"][0].update(institutes=["XYZ"]), '"institutes" is "XYZ". Use one of: PDP')
        bad = {"level": "department", "category": "hostel", "submitted_by": "x", "subject": "x", "description": "x", "submitted_on": "2026-12-01"}
        refuse(lambda g: g["institutes"][0].update(grievances=[bad]), "does not belong to the level")
        refuse(lambda g: g["institutes"][0].update(grievances=[{**bad, "level": "institute"}]), "which is no roll number or employee code")
        refuse(lambda g: g.update(name="One Trust"), "Already on this portal: One Trust")

    def test_removing_never_takes_a_real_organisation_of_the_same_name(self):
        from django.core.management.base import CommandError
        self.group["name"] = "One Trust"
        with self.assertRaisesMessage(CommandError, "None of the organisations"):
            self.run_it(remove=True)
        self.assertTrue(Organization.objects.filter(name="One Trust").exists())
