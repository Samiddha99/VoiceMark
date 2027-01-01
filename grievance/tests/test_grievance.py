"""Who sees a grievance, what each office may do, and what stays hidden."""
import datetime
import io
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from core.models import Institute, Organization, User
from core.tests.test_feedback import PASSWORD, Base
from grievance import services, stats
from grievance.access import CONCERNED, HANDLER, destinations, find, handled_by, waiting_count, waiting_forwards
from grievance.models import Event, File, Grievance, working_days_after


def picture(name="Student 001.jpg"):
    buffer, image = io.BytesIO(), Image.new("RGB", (40, 30), "red")
    data = image.getexif()
    data[271] = "SecretPhone"
    image.save(buffer, "JPEG", exif=data)
    return SimpleUploadedFile(name, buffer.getvalue(), "image/jpeg")


class GrievanceBase(Base):
    def setUp(self):
        super().setUp()
        extra = {"organization": self.group, "fills_appraisal": False}
        self.director = User.objects.create_user("director@one.edu", PASSWORD, role="director", full_name="Director D", **extra)
        self.chairman = User.objects.create_user("chairman@one.edu", PASSWORD, role="chairman", full_name="Chairman C", **extra)
        self.make_student, self.student = self.student, self.students[0]

    def as_(self, user):
        if self.client.session.get("_auth_user_id") != str(user.pk):
            self.client = self.client_class()  # another person has another browser
        return super().as_(user)

    def data(self, **extra):
        return {"identity": "named", "level": "department", "category": "teaching", "subject": "Classes are not held", "description": "Three classes were not held in this month.",
                "contact": "9876500000", "honest": "on", "form_key": str(uuid.uuid4()), **extra}

    def send(self, person=None, **extra):
        """Submit through the page. Returns (grievance, code)."""
        known = set(Grievance.objects.values_list("pk", flat=True))
        reply = self.as_(person or self.student).post(reverse("grievance:new"), self.data(**extra), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(reply.status_code, 200, reply.content)
        return Grievance.objects.exclude(pk__in=known).get(), reply.json().get("code", "")

    def change(self, person, grievance, status="process", remark="Being checked", **extra):
        return self.as_(person).post(reverse("grievance:status", args=[grievance.pk]), {
            "status-status": status, "status-remark": remark, "status-priority": grievance.priority, "status-shared": "on", **extra})

    def pass_on(self, person, grievance, *to, remark="Please decide", **extra):
        return self.as_(person).post(reverse("grievance:forward", args=[grievance.pk]), {
            "forward-to": to, "forward-remark": remark, "forward-priority": 3, **extra})

    def page(self, person, grievance):
        return self.as_(person).get(grievance.get_absolute_url())

    def track(self, grievance, code, **extra):
        self.client.logout()
        return self.client.post(reverse("grievance:track"), {"reference": grievance.reference, "code": code, **extra})


class WhoSeesItTests(GrievanceBase):
    def test_departmental(self):
        g, _ = self.send()
        for person, code in ((self.student, 200), (self.hod, 200), (self.hoi, 200), (self.admin, 200), (self.director, 200), (self.chairman, 200),
                             (self.hod2, 404), (self.teacher, 404), (self.students[1], 404), (self.alum, 404)):
            self.assertEqual(self.page(person, g).status_code, code, person)
        self.client.logout()
        self.assertEqual(self.client.get(g.get_absolute_url()).status_code, 302)

    def test_institutional_reaches_an_hod_only_when_forwarded(self):
        g, _ = self.send(level="institute", category="hostel")
        self.assertEqual(self.page(self.hod, g).status_code, 404)
        self.assertEqual(self.change(self.hod, g).status_code, 404)
        self.pass_on(self.hoi, g, f"hod:{self.cse.pk}")
        self.assertEqual(self.page(self.hod, g).status_code, 200)
        self.assertEqual(self.page(self.hod2, g).status_code, 404)
        self.change(self.hod, g, "resolved", "Repaired")
        g.refresh_from_db()
        self.assertEqual(g.status, "resolved")

    def test_another_organisation_sees_nothing(self):
        g, _ = self.send()
        place = dict(address="Road", city="Durgapur", state="WB", pincode="713212", phone="9876543210")
        group = Organization.objects.create(name="Two Trust", **place)
        institute = Institute.objects.create(name="Two College", organization=group, **place)
        stranger = User.objects.create_user("a@two.edu", PASSWORD, organization=group, role="admin", full_name="Other Admin")
        head = User.objects.create_user("h@two.edu", PASSWORD, institute=institute, full_name="Other Head", authority="hoi")
        for person in (stranger, head):
            self.assertEqual(self.page(person, g).status_code, 404)
            self.assertNotContains(self.as_(person).get(reverse("grievance:home") + "?tab=departmental&state=all"), g.reference)

    def test_named_faculty_see_the_timeline_only(self):
        g, _ = self.send(concerned=[self.teacher.pk], files=[picture("proof.jpg")])
        self.change(self.hod, g, remark="Inner remark 77")
        page = self.page(self.teacher, g)
        for text in (g.reference, "Status changed to Under process", "Teaching and classes"):
            self.assertContains(page, text)
        for text in ("Classes are not held", "Three classes", self.student.full_name, self.student.roll_no, "Inner remark 77", "proof.jpg"):
            self.assertNotContains(page, text)
        self.assertEqual(self.client.get(reverse("grievance:file", args=[g.files.get().pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("grievance:pdf", args=[g.pk])).status_code, 404)
        self.assertEqual(self.change(self.teacher, g).status_code, 403)
        self.assertContains(self.as_(self.teacher).get(reverse("grievance:home")), g.reference)
        self.assertTrue(self.teacher.notifications.filter(title__contains="You are named").exists())

    def test_a_head_named_in_it_does_not_handle_it(self):
        g, _ = self.send(concerned=[self.hod.pk])
        self.assertEqual(find(self.hod, g.pk)[1], CONCERNED)
        self.assertNotContains(self.page(self.hod, g), "Three classes")
        self.assertEqual(self.change(self.hod, g).status_code, 403)
        self.assertIn(g, waiting_forwards(self.hoi))  # it went straight to the Head of Institute
        self.assertContains(self.page(self.student, g), "The head of department cannot handle this one.")
        h, _ = self.send(level="institute", category="office", concerned=[self.hoi.pk])
        self.assertEqual(find(self.hoi, h.pk)[1], CONCERNED)
        for person in (self.director, self.chairman, self.admin):
            self.assertIn(h, waiting_forwards(person))
        both, _ = self.send(concerned=[self.hoi.pk])
        self.assertEqual([v for v, _ in destinations(self.hod, both)], ["director", "chairman"])

    def test_a_vacant_post_is_passed_over(self):
        User.objects.filter(pk=self.hod.pk).update(is_active=False)
        g, _ = self.send()
        self.assertIn(g, waiting_forwards(self.hoi))
        self.assertContains(self.page(self.hoi, g), "no head now")

    def test_own_grievance_is_not_handled_by_its_author(self):
        g, _ = self.send(self.hod)
        self.assertEqual(self.change(self.hod, g).status_code, 403)
        self.assertIn(g, waiting_forwards(self.hoi))
        self.assertNotIn(g, handled_by(self.hod))


class SubmitTests(GrievanceBase):
    def test_who_may_submit(self):
        for person, code in ((self.student, 200), (self.teacher, 200), (self.hod, 200), (self.hoi, 403), (self.admin, 403), (self.director, 403), (self.alum, 403)):
            self.assertEqual(self.as_(person).get(reverse("grievance:new")).status_code, code, person)

    def test_checks(self):
        def errors(**extra):
            return self.as_(self.student).post(reverse("grievance:new"), self.data(**extra), HTTP_X_REQUESTED_WITH="fetch").json().get("errors", {})
        tomorrow = timezone.localdate() + datetime.timedelta(1)
        for extra, field in (({"category": "hostel"}, "category"), ({"level": "institute"}, "category"), ({"level": ""}, "level"), ({"identity": ""}, "identity"),
                             ({"subject": ""}, "subject"), ({"description": "short"}, "description"), ({"honest": ""}, "honest"), ({"incident_on": tomorrow}, "incident_on"),
                             ({"concerned": [self.student.pk]}, "concerned"), ({"files": [SimpleUploadedFile("a.exe", b"MZ")]}, "files"),
                             ({"files": [SimpleUploadedFile("a.pdf", b"no pdf")]}, "files"), ({"files": [SimpleUploadedFile("a.jpg", b"no picture")]}, "files"),
                             ({"files": [SimpleUploadedFile(f"{n}.txt", b"x") for n in range(6)]}, "files")):
            self.assertEqual(list(errors(**extra)), [field], extra)
        with self.settings(GRIEVANCE_MAX_MB={"document": 0, "image": 0, "audio": 0, "video": 0}):
            self.assertIn("files", errors(files=[SimpleUploadedFile("a.txt", b"hello")]))
        self.assertFalse(Grievance.objects.exists())

    def test_reference_numbers(self):
        year = timezone.localdate().year
        self.assertEqual([self.send()[0].reference for _ in range(2)], [f"GRV-OC-{year}-0001", f"GRV-OC-{year}-0002"])

    def test_one_form_is_sent_once(self):
        data = self.data()
        self.as_(self.student).post(reverse("grievance:new"), data)
        self.assertEqual(self.client.post(reverse("grievance:new"), data, HTTP_X_REQUESTED_WITH="fetch").status_code, 409)
        self.assertEqual(Grievance.objects.count(), 1)

    def test_who_is_told(self):
        def told():
            return {u.pk for u in User.objects.filter(notifications__isnull=False)}
        self.send()
        self.assertEqual(told(), {self.hod.pk})
        self.send(level="institute", category="hostel")
        self.assertEqual(told(), {self.hod.pk, self.hoi.pk})
        g, _ = self.send(level="institute", category="ragging")
        self.assertTrue(g.is_urgent)
        self.assertEqual(told(), {self.hod.pk, self.hoi.pk, self.admin.pk, self.director.pk, self.chairman.pk})

    def test_all_kinds_of_files(self):
        files = [picture(), SimpleUploadedFile("note.pdf", b"%PDF-1.4 x"), SimpleUploadedFile("talk.mp3", b"ID3xxxx"), SimpleUploadedFile("clip.mp4", b"\0\0\0\x18ftypmp42" + b"v" * 200),
                 SimpleUploadedFile("list.docx", b"PK\x03\x04xxxx")]
        g, _ = self.send(files=files)
        self.assertEqual([f.kind for f in g.files.all()], ["image", "document", "audio", "video", "document"])
        self.as_(self.hod)
        video = reverse("grievance:file", args=[g.files.get(kind="video").pk])
        part = self.client.get(video, HTTP_RANGE="bytes=4-7")
        self.assertEqual((part.status_code, self.content(part), part["Content-Range"]), (206, b"ftyp", "bytes 4-7/212"))
        self.assertEqual(self.client.get(video, HTTP_RANGE="bytes=900-").status_code, 416)
        self.assertIn("attachment", self.client.get(reverse("grievance:file", args=[g.files.get(name="list.docx").pk]))["Content-Disposition"])
        self.assertEqual(self.as_(self.students[1]).get(video).status_code, 404)


class AnonymousTests(GrievanceBase):
    def test_nothing_leads_to_the_person(self):
        g, code = self.send(identity="anonymous", files=[picture()], level="institute", category="ragging")
        self.assertEqual((g.submitter, g.details, g.department, g.is_anonymous, len(code)), (None, {}, None, True, 14))
        self.assertNotIn(code, str(Grievance.objects.values().get()))
        event, file = g.events.get(), g.files.get()
        self.assertEqual((event.actor, event.actor_name, event.at), (None, "", None))
        self.assertEqual(file.name, "Attachment 1.jpg")
        self.assertNotIn(b"SecretPhone", file.file.read())
        self.assertNotContains(self.as_(self.student).get(reverse("grievance:home")), g.reference)
        self.assertFalse(self.student.notifications.exists())
        self.assertEqual(self.page(self.student, g).status_code, 404)
        self.assertNotIn(g.reference, str(dict(self.client.session)))
        for person in (self.hoi, self.director):
            page = self.page(person, g)
            self.assertContains(page, "Anonymous")
            self.assertNotContains(page, self.student.full_name)
            self.assertNotContains(page, self.student.roll_no)

    def test_no_time_when_the_portal_passes_it_on(self):
        g, _ = self.send(identity="anonymous", concerned=[self.hod.pk])
        self.assertEqual({e.at for e in g.events.all()}, {None})

    def test_department_is_kept_for_a_departmental_one(self):
        g, _ = self.send(identity="anonymous")
        self.assertEqual(g.department, self.cse)
        self.assertEqual(find(self.hod, g.pk)[1], HANDLER)

    def test_tracking_with_the_code(self):
        g, code = self.send(identity="anonymous", files=[picture()])
        self.change(self.hod, g, "info", "Which room?")
        self.assertContains(self.track(g, "AAAA-BBBB-CCCC"), "No anonymous grievance has")
        named, _ = self.send()
        self.assertContains(self.track(named, ""), "No anonymous grievance has")
        page = self.track(g, code.lower())
        self.assertContains(page, "Which room?")
        link = f"{reverse('grievance:file', args=[g.files.get().pk])}?t={page.context['token']}"
        self.assertEqual(self.client.get(link).status_code, 200)
        self.assertEqual(self.client.get(link + "x").status_code, 404)
        self.assertEqual(self.client.get(link.split("?")[0]).status_code, 404)
        self.assertContains(self.track(g, code, action="reply", **{"reply-remark": "Room 204"}), "Room 204")
        g.refresh_from_db()
        self.assertEqual(g.status, "process")
        self.assertEqual(g.events.last().at, None)
        self.assertTrue(self.content(self.track(g, code, action="pdf")).startswith(b"%PDF"))
        self.assertTrue(self.hod.notifications.filter(title__contains="More information added").exists())


class HandlingTests(GrievanceBase):
    def setUp(self):
        super().setUp()
        self.g, _ = self.send()

    def again(self):
        self.g.refresh_from_db()
        return self.g

    def test_a_remark_is_needed_for_every_step(self):
        self.assertContains(self.change(self.hod, self.g, remark=""), "Write a remark.")
        self.assertContains(self.pass_on(self.hod, self.g, "hoi", remark=" "), "Write a remark.")
        self.assertContains(self.pass_on(self.hod, self.g), "Choose where to forward it.")
        self.assertEqual(self.again().status, "submitted")
        self.assertFalse(self.g.forwards.exists())

    def test_the_way_up(self):
        self.change(self.hod, self.g, **{"status-files": [SimpleUploadedFile("record.pdf", b"%PDF x")]})
        self.pass_on(self.hod, self.g, "hoi", remark="Needs money 55")
        self.assertEqual(self.pass_on(self.hod, self.g, "director").status_code, 200)  # not offered to an HoD
        self.assertEqual(self.again().priority, 3)
        self.assertEqual(waiting_count(self.hoi), 1)
        box = self.as_(self.hoi).get(reverse("grievance:home"))
        self.assertEqual(box.context["tab"]["key"], "forwarded")
        self.assertContains(box, "Needs money 55")
        page = self.page(self.hoi, self.g)
        hod = page.context["offices"][0]
        self.assertEqual((hod["office"], hod["name"], hod["count"], bool(hod["seen"])), ("Head of department", self.hod.full_name, 2, True))
        self.pass_on(self.hoi, self.g, "director", "chairman")
        self.assertEqual(waiting_count(self.hoi), 0)
        self.assertEqual([waiting_count(p) for p in (self.director, self.chairman, self.admin)], [1, 1, 1])
        self.change(self.director, self.g, "resolved", "Approved")
        self.assertEqual((self.again().status, self.g.settled_by, self.g.settled_on), ("resolved", "director", timezone.localdate()))
        self.assertEqual(self.change(self.hod, self.g, "process").status_code, 403)  # a higher office has settled it
        self.assertEqual(self.change(self.hoi, self.g, "process").status_code, 403)
        self.change(self.chairman, self.g, "closed", "Closed")
        self.assertEqual(self.again().status, "closed")

    def test_the_administrator_acts_for_both(self):
        self.pass_on(self.hoi, self.g, "director", "chairman")
        self.change(self.admin, self.g, "process", "Taken up")
        self.assertFalse(self.g.forwards.filter(acted_on=None).exists())

    def test_higher_offices_need_no_forwarding(self):
        for person in (self.hoi, self.director, self.chairman, self.admin):
            self.change(person, self.g, "process" if self.again().status != "process" else "info", f"By {person.full_name}")
            self.assertEqual(self.g.events.last().actor, person)

    def test_an_hoi_sees_whether_the_hod_has_opened_it(self):
        self.assertContains(self.page(self.hoi, self.g), "Not opened yet")
        self.page(self.hod, self.g)
        self.page(self.hod, self.g)
        self.assertEqual(self.g.events.filter(kind=Event.Kind.SEEN, actor=self.hod).count(), 1)
        self.assertNotContains(self.page(self.hoi, self.g), "Not opened yet")

    def test_what_the_student_reads(self):
        self.change(self.hod, self.g, remark="Shared words")
        self.pass_on(self.hod, self.g, "hoi", remark="Hidden words", **{"forward-files": [SimpleUploadedFile("inner.pdf", b"%PDF x")]})
        page = self.page(self.student, self.g)
        self.assertContains(page, "Shared words")
        self.assertContains(page, "Forwarded to Head of Institute")
        self.assertNotContains(page, "Hidden words")
        self.assertNotContains(page, "inner.pdf")
        self.assertEqual(self.client.get(reverse("grievance:file", args=[File.objects.get(name="inner.pdf").pk])).status_code, 404)
        self.assertTrue(self.student.notifications.filter(title__contains="under process").exists())

    def test_reply_rate_reopen_and_withdraw(self):
        def act(action, **extra):
            return self.as_(self.student).post(reverse("grievance:answer", args=[self.g.pk]), {"action": action, **{f"{action}-{k}": v for k, v in extra.items()}})
        self.change(self.hod, self.g, "info", "When?")
        self.assertEqual(waiting_count(self.student), 1)
        act("reply", remark="On Monday")
        self.assertEqual(self.again().status, "process")
        act("rate", stars=5)
        self.assertIsNone(self.again().rating)  # not settled yet
        self.change(self.hod, self.g, "resolved", "Done")
        act("rate", stars=2, comment="Slow")
        self.assertEqual((self.again().rating, self.g.rating_comment), (2, "Slow"))
        act("reopen", remark="It is back")
        self.assertEqual((self.again().status, self.g.reopened, self.g.rating, self.g.settled_on), ("reopened", 1, None, None))
        self.change(self.hod, self.g, "closed", "Done again")
        Grievance.objects.filter(pk=self.g.pk).update(settled_on=timezone.localdate() - datetime.timedelta(16))
        act("reopen", remark="Too late")
        self.assertEqual(self.again().status, "closed")
        self.g, _ = self.send()
        act("withdraw", remark="Settled already")
        self.assertEqual(self.again().status, "withdrawn")
        self.assertEqual(self.change(self.hod, self.g).status_code, 403)

    def test_tabs_keep_levels_apart(self):
        h, _ = self.send(level="institute", category="hostel")
        page = self.as_(self.hoi).get(reverse("grievance:home"))
        self.assertEqual([t["key"] for t in page.context["tabs"]], ["forwarded", "institutional", "departmental"])
        self.assertEqual(page.context["tab"]["key"], "institutional")
        self.assertContains(page, h.reference)
        self.assertNotContains(page, self.g.reference)
        self.assertContains(self.client.get(reverse("grievance:home") + "?tab=departmental"), self.g.reference)

    def test_most_urgent_first(self):
        low, _ = self.send()
        top, _ = self.send(category="safety")
        Grievance.objects.filter(pk=low.pk).update(priority=1)
        page = self.as_(self.hod).get(reverse("grievance:home"))
        self.assertEqual([g.pk for g in page.context["page"].object_list], [top.pk, self.g.pk, low.pk])

    def test_pdf_and_register(self):
        self.change(self.hod, self.g, remark="A long remark. " * 300)
        for person in (self.hod, self.student):
            self.assertTrue(self.content(self.as_(person).get(reverse("grievance:pdf", args=[self.g.pk]))).startswith(b"%PDF"))
        other, _ = self.send(level="institute", category="hostel")
        book = load_workbook(io.BytesIO(self.content(self.as_(self.hod).get(reverse("grievance:register")))))
        self.assertEqual([r[0].value for r in book["Register"].iter_rows(min_row=2)], [self.g.reference])
        self.assertEqual(self.as_(self.teacher).get(reverse("grievance:register")).status_code, 403)

    def test_people_in_grievances_are_not_deleted(self):
        self.as_(self.hod).post(reverse("people_bulk", args=["students"]), {"action": "remove", "person": [self.student.pk]})
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)


class PerformanceTests(GrievanceBase):
    def settled(self, days, took, category="teaching", rating=None, **extra):
        start = timezone.localdate() - datetime.timedelta(days)
        g = Grievance(institute=self.org, department=self.cse, level="department", category=category, subject="x", description="y", submitted_by="student",
                      submitter=self.student, submitted_on=start, rating=rating, **extra)
        if took is not None:
            g.status, g.first_action_on, g.settled_on, g.settled_by = "resolved", start + datetime.timedelta(1), start + datetime.timedelta(took), "hod"
        g.set_due()
        g.save()
        return g

    def test_figures(self):
        self.settled(60, 4, rating=5)
        self.settled(60, 30, rating=2)
        self.settled(40, None)
        n = stats.numbers(list(Grievance.objects.all()))
        self.assertEqual((n["total"], n["open"], n["settled"], n["overdue"], n["settled_share"], n["in_time_share"], n["first_days"], n["settle_days"], n["rating"]),
                         (3, 1, 2, 1, 67, 50, 1.0, 17.0, 3.5))

    def test_sundays_are_not_counted(self):
        self.assertEqual(working_days_after(datetime.date(2026, 12, 31), 15), datetime.date(2027, 1, 18))

    def test_who_reads_which_figures(self):
        for _ in range(3):
            self.settled(20, 5)
        self.settled(20, 5, "women")
        page = reverse("grievance:performance")
        for person in (self.hod, self.hoi, self.admin, self.director, self.chairman):
            reply = self.as_(person).get(page)
            self.assertEqual(reply.context["data"]["numbers"]["total"], 4, person)
            self.assertIn("Crime against women", str(reply.context["data"]["categories"]))
            self.assertTrue(self.content(self.client.get(reverse("grievance:performance_pdf"))).startswith(b"%PDF"))
        data = self.as_(self.teacher).get(page).context["data"]  # faculty cannot recognise a single case
        self.assertEqual([c["name"] for c in data["categories"]], ["Teaching and classes", "Other categories"])
        self.assertEqual((data["places"], data["attention"]), ([], []))
        self.assertEqual(self.as_(self.hod2).get(page).context["data"]["numbers"]["total"], 0)
        self.assertEqual(self.as_(self.student).get(page).status_code, 403)

    def test_every_dashboard_shows_its_panel(self):
        self.settled(3, None)
        for person in (self.student, self.teacher, self.hod, self.hoi, self.admin, self.director, self.chairman):
            page = self.as_(person).get(reverse("dashboard"), follow=True)
            self.assertTrue(page.context["grievances"], person)
            self.assertContains(page, "Grievances")
            self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.assertNotContains(self.as_(self.alum).get(reverse("dashboard")), "/grievance/")

    def test_open_to_visitors(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("home")), "Grievance Redressal System")
        self.assertContains(self.client.get(reverse("grievance:home")), "1800-180-5522")
        self.assertContains(self.client.get(reverse("grievance:track")), "Secret code")

    def test_removed_institute_keeps_its_records(self):
        self.settled(3, None)
        self.as_(self.admin).post(reverse("institute_remove", args=[self.org.pk]))
        self.org.refresh_from_db()
        self.assertFalse(self.org.is_active)
        self.assertEqual(Grievance.objects.count(), 1)


class ServiceTests(GrievanceBase):
    def test_a_new_hod_takes_over(self):
        g, _ = self.send()
        User.objects.filter(pk=self.hod.pk).update(authority="")
        User.objects.filter(pk=self.teacher.pk).update(authority="hod")
        self.teacher.refresh_from_db()
        self.assertEqual(find(self.teacher, g.pk)[1], HANDLER)

    def test_priority_moves_the_date(self):
        g, _ = self.send()
        before = g.due_on
        g = services.change_status(self.hod, g, "process", "Seen", priority=4)
        self.assertLess(g.due_on, before)
