"""The guided tour: it matches each person's menu, and it stops only when the person ends it."""
from django.urls import reverse

from core import tour
from core.models import User
from core.tests.test_feedback import Base


class TourTests(Base):
    def everyone(self):
        director = User.objects.create_user("dir@one.edu", "Tr1cky-pass", organization=self.group, role="director", full_name="Dir", fills_appraisal=False)
        return {"admin": self.admin, "director": director, "hoi": self.hoi, "hod": self.hod, "faculty": self.teacher, "student": self.students[0], "alumni": self.alum}

    def menu(self, user):
        page = self.as_(user).get(reverse("profile") if not user.is_admin else reverse("faculty")).content.decode()
        return page[page.index("<nav data-nav>"):page.index("</nav>")]

    def test_every_menu_item_is_explained_and_every_link_opens(self):
        for name, user in self.everyone().items():
            menu = self.menu(user)
            steps = self.client.get(reverse("tour")).json()["steps"]
            told = [p["url"] for s in steps if not s["numbered"] for p in s["points"]]
            shown = [part.split('"')[0] for part in menu.split('<a href="')[1:]]
            self.assertEqual(sorted(told), sorted(shown), name)
            self.assertEqual(told, [u for s in steps if not s["numbered"] for u in shown if u in [p["url"] for p in s["points"]]], name)
            for step in steps:
                self.assertTrue(step["title"] and step["text"], name)
                for point in step["points"]:
                    self.assertEqual(self.client.get(point["url"], follow=True).status_code, 200, (name, point))
            self.assertTrue(steps[-1]["numbered"])

    def test_it_comes_back_until_it_is_ended(self):
        starts = 'id="tour" data-auto="1"'
        self.as_(self.teacher)
        for _ in range(2):  # opening pages, or closing the tour for now, changes nothing
            self.assertContains(self.client.get(reverse("profile")), starts)
        self.assertEqual(self.client.get(reverse("tour_done")).status_code, 405)
        self.assertEqual(self.client.post(reverse("tour_done")).json(), {"ok": True})
        page = self.client.get(reverse("profile"))
        self.assertNotContains(page, starts)
        self.assertContains(page, "data-tour-start")  # it can still be taken from the account menu
        self.client.logout()
        self.assertNotContains(self.as_(self.teacher).get(reverse("profile")), starts)
        self.assertContains(self.as_(self.hod).get(reverse("profile")), starts)

    def test_a_new_office_has_its_own_tour(self):
        self.as_(self.teacher).post(reverse("tour_done"))
        User.objects.filter(pk=self.teacher.pk).update(authority="hod", department=self.ece)
        self.teacher.refresh_from_db()
        self.assertEqual((self.teacher.tour_done, tour.kind_of(self.teacher)), ("faculty", "hod"))
        self.assertContains(self.as_(self.teacher).get(reverse("profile")), 'data-auto="1"')

    def test_only_for_people_who_signed_in(self):
        self.client.logout()
        for name in ("tour", "tour_done"):
            self.assertEqual((self.client.post if name == "tour_done" else self.client.get)(reverse(name)).status_code, 302)
