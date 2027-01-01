"""The pages every feedback app has. An app makes a subclass of FeedbackSite and changes what is special to it."""
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core import schema as sc
from core.features import all_features
from core.feedback import excel, paper, pdf, results
from core.feedback.access import forms_for, manager_required, may_edit, participations_for, readable_responses, reader_required, sees_all
from core.feedback.models import new_receipt, receipt_hash
from core.models import User
from core.services.notify import notify, record
from core.views.common import XLSX, paginate, send_file

registry = {}
CLOSED = "This form is not open any more. Reload the page to see its present state."


class FeedbackSite:
    key = ""                      # the app's label
    models = None
    settings_form = None
    default_title = ""
    respondent = "student"        # or "alumni"
    respondents = "students"
    anonymous_by_default = True
    signatures = ("HoD",)         # printed below the form
    about = "form"                # what one response is about: "course" when a form has several
    sample = None                 # the function that builds the institute's sample form
    own_part = "Give your feedback"
    faculty_read = False          # every faculty member may read the results of every form of the institute, without names
    part_b = ""                   # the title of the rated part, for apps that use the layout of core/feedback/paper.py

    def __init__(self):
        self.Form, self.Response = self.models.FeedbackForm, self.models.Response
        self.Participation = self.models.Participation
        registry[self.key] = self

    @property
    def feature(self):
        return next(f for f in all_features() if f.key == self.key)

    def url(self, name, *args):
        return reverse(f"{self.key}:{name}", args=args)

    def render(self, request, template, context=None, status=200):
        return render(request, f"feedback/{template}.html", {"site": self, "feature": self.feature, "ns": self.key, **(context or {})}, status=status)

    def urls(self):
        m, see, member = manager_required, reader_required, login_required
        return [
            path("", self.home, name="home"),
            path("forms/new/", m(self.edit), name="new"),
            path("forms/<int:pk>/", see(self.manage), name="form"),
            path("forms/<int:pk>/edit/", m(self.edit), name="edit"),
            path("forms/<int:pk>/questions/", m(self.questions), name="questions"),
            path("forms/<int:pk>/questions/save/", m(require_POST(self.save_questions)), name="save_questions"),
            path("forms/<int:pk>/state/", m(require_POST(self.change_state)), name="state"),
            path("forms/<int:pk>/remind/", m(require_POST(self.remind)), name="remind"),
            path("forms/<int:pk>/remove/", m(require_POST(self.remove)), name="remove"),
            path("forms/<int:pk>/restore/", m(require_POST(self.restore)), name="restore"),
            path("forms/<int:pk>/results/", see(self.results), name="results"),
            path("forms/<int:pk>/action/", m(require_POST(self.save_action)), name="action"),
            path("forms/<int:pk>/responses/<uuid:response>/", see(self.response), name="response"),
            path("forms/<int:pk>/responses/<uuid:response>/pdf/", see(require_GET(self.response_pdf)), name="response_pdf"),
            path("forms/<int:pk>/export/excel/", see(require_GET(self.export_excel)), name="excel"),
            path("forms/<int:pk>/export/report/", see(require_GET(self.export_report)), name="report"),
            path("forms/<int:pk>/export/responses/", see(require_GET(self.export_responses)), name="zip"),
            path("forms/<int:pk>/export/blank/", see(require_GET(self.export_blank)), name="blank"),
            path("answer/<int:pk>/<int:target>/", member(self.fill), name="fill"),
            path("answer/<int:pk>/<int:target>/send/", member(require_POST(self.submit)), name="submit"),
            path("mine/<uuid:response>/", member(self.mine), name="mine"),
            path("mine/<uuid:response>/pdf/", member(require_GET(self.mine_pdf)), name="mine_pdf"),
            path("receipt/", member(self.receipt), name="receipt"),
            path("shared/<int:pk>/<int:target>/", member(self.shared), name="shared"),
            path("results/", member(self.open_results), name="open_results"),
        ] + self.more_urls()

    # ------------------------------------------------------------------ what an app may change

    def more_urls(self):
        return []

    def course_rows(self, request, form):
        """A formset shown below the settings, for apps that need one."""
        return None

    def new_schema(self, cleaned):
        return type(self).sample()

    def problems_before_publishing(self, form):
        return []

    def problems(self, form):
        no_batch = getattr(form, "needs_batch", False) and not form.batch
        return (["Choose the batch in the settings."] if no_batch else []) + self.problems_before_publishing(form)

    def rated_person(self, form, target):
        """The faculty member a response is about, if there is one."""
        return None

    def form_details(self, form, target):
        """(label, value) pairs printed above the questions."""
        return [("Programme", form.programme), ("Academic Year", form.academic_year)]

    def person_details(self, person, form=None):
        return [("name", "Name", person.full_name), ("roll_no", "University Roll", person.roll_no), ("contact_no", "Contact No", person.contact_no)]

    def parts(self, form, details, date="", department=None):
        """The boxes A.1, A.2, ... above the questions. Only for apps with a `part_b`."""
        return []

    def paper_parts(self, form, details, date="", department=None):
        return paper.lettered(self.parts(form, details, date, department))

    def shared_with(self, user):
        """(form, target) pairs whose results are shown to this faculty member."""
        return []

    def shows_comments(self, user, form):
        """Whether a faculty member reads the comments of students too, when `faculty_read` is on."""
        return True

    # ------------------------------------------------------------------ home page of the app

    def home(self, request):
        user = request.user
        if not user.is_authenticated:
            return self.render(request, "intro")
        if user.manages_feedback or user.is_admin:
            return self.manager_home(request)
        if user.role == self.respondent or self.history(user):
            return self.render(request, "respondent_home", {"pending": self.pending(user), "past": self.history(user)})
        if user.is_employee and self.faculty_read:
            return self.open_results(request)
        return self.render(request, "intro", {"shared": self.shared_results(user)})

    def manager_home(self, request):
        user, get = request.user, request.GET
        reach = forms_for(user, self.Form)
        institutes = list(user.organization.institutes.filter(is_active=True)) if user.is_admin else [user.institute]
        chosen = next((i for i in institutes if str(i.pk) == get.get("institute")), None) if user.is_admin else user.institute
        overview = self.overview(reach, institutes) if user.is_admin and not chosen else []
        if chosen:
            reach = reach.filter(institute=chosen)
        removed = get.get("show") == "removed" and not user.is_admin
        forms = reach.filter(removed_at__isnull=not removed)
        if get.get("year"):
            forms = forms.filter(academic_year=get["year"])
        if get.get("status") in self.Form.Status.values:
            forms = forms.filter(status=get["status"])
        if get.get("department", "").isdigit():
            forms = forms.filter(department_id=get["department"])
        if text := get.get("q", "").strip():
            forms = forms.filter(self.search(text)).distinct()
        page = paginate(request, forms, 20)
        self.add_counts(user, page.object_list)
        return self.render(request, "manager_home", {
            "page": page, "removed": removed, "removed_count": reach.filter(removed_at__isnull=False).count(),
            "any": reach.exists(), "filtering": any(get.get(k) for k in ("institute", "year", "status", "department", "q")),
            "years": sorted(set(reach.values_list("academic_year", flat=True)), reverse=True),
            "departments": chosen.departments.all() if chosen and sees_all(user) else [], "institutes": institutes, "chosen": chosen, "overview": overview,
            "open_count": sum(f.is_open for f in reach.filter(status="published", removed_at=None)),
            "people_count": User.objects.filter(institute__in=[chosen] if chosen else institutes, role=self.respondent, is_active=True, **(
                {} if sees_all(user) else {"department_id": user.department_id})).count(),
            "shared": self.shared_results(user),
        })

    def overview(self, forms, institutes):
        """One line for each institute, for the administrator, the Director and the Chairman."""
        live = forms.exclude(status="draft")
        counts = {row["form__institute"]: row for row in self.Participation.objects.filter(form__in=live).values("form__institute").annotate(
            asked=Count("pk"), answered=Count("pk", filter=Q(submitted=True)))}
        averages = dict(self.Response.objects.filter(form__in=live).values_list("form__institute").annotate(average=Avg("score")))
        rows = []
        for institute in institutes:
            own = [f for f in live if f.institute_id == institute.pk]
            count = counts.get(institute.pk, {"asked": 0, "answered": 0})
            rows.append({"institute": institute, "forms": len(own), "open": sum(f.is_open for f in own), "asked": count["asked"], "answered": count["answered"],
                         "percent": round(100 * count["answered"] / count["asked"]) if count["asked"] else 0,
                         "average": averages.get(institute.pk) if count["answered"] >= settings.MIN_ANONYMOUS_RESPONSES else None})
        return rows

    def search(self, text):
        return Q(title__icontains=text) | Q(programme__icontains=text)

    def add_counts(self, user, forms, everyone=False):
        """Put .asked, .answered, .percent and .average on each form with two queries. An HoD gets those of the own department."""
        everyone = everyone or sees_all(user)
        forms = list(forms)
        for form in forms:
            form.sync_audience()
        ids = [f.pk for f in forms]
        own = {} if everyone else {"user__department_id": user.department_id}
        counts = {row["form"]: row for row in self.Participation.objects.filter(form__in=ids, **own).values("form").annotate(
            asked=Count("pk"), answered=Count("pk", filter=Q(submitted=True)))}
        own = {} if everyone else {"department_id": user.department_id}
        averages = {row["form"]: row["average"] for row in self.Response.objects.filter(form__in=ids, **own).values("form").annotate(
            average=Avg("score"))}
        for form in forms:
            row = counts.get(form.pk, {"asked": 0, "answered": 0})
            form.asked, form.answered = row["asked"], row["answered"]
            form.percent = round(100 * form.answered / form.asked) if form.asked else 0
            form.average = averages.get(form.pk) if form.answered >= settings.MIN_ANONYMOUS_RESPONSES else None
            form.editable = may_edit(user, form)

    # ------------------------------------------------------------------ making and running a form

    def get(self, request, pk, edit=False, removed=False):
        form = get_object_or_404(forms_for(request.user, self.Form), pk=pk)
        if edit and not may_edit(request.user, form):
            raise PermissionDenied
        if form.removed_at and not removed:
            raise Http404
        return form

    def log(self, request, form, text, icon):
        record(request.user, f"{self.feature.name}: {text} ({form}, {form.audience_text})", icon, "feedback", form.department)

    def earlier_forms(self, user):
        return forms_for(user, self.Form).filter(removed_at=None)

    def edit(self, request, pk=None):
        form = self.get(request, pk, edit=True) if pk else None
        page = self.settings_form(request.POST or None, instance=form, user=request.user, site=self)
        courses = self.course_rows(request, page.instance)
        if request.method == "POST" and page.is_valid() and (courses is None or courses.is_valid()):
            with transaction.atomic():
                saved = page.save(commit=False)
                saved.updated_by = request.user
                if form is None:
                    saved.created_by, source = request.user, page.cleaned_data["start_from"]
                    if source == "sample":
                        saved.schema = self.new_schema(page.cleaned_data)
                    elif source == "blank":
                        saved.schema = sc.blank_schema()
                    else:
                        saved.schema = sc.copy_schema(get_object_or_404(self.earlier_forms(request.user), pk=source).schema)
                saved.save()
                if courses is not None:
                    courses.instance = saved
                    courses.save()
                    saved = self.Form.objects.get(pk=saved.pk)
                if form is not None:
                    self.drop_unasked(saved)
            self.log(request, saved, "changed the settings" if form else "created a form", "calendar")
            messages.success(request, "The settings are saved." if form else "The form is created as a draft. Check the questions, then publish it.")
            return redirect(self.url("form" if form else "questions", saved.pk))
        return self.render(request, "edit", {
            "form": page, "object": form, "courses": courses,
            "programmes": sorted(set(User.objects.filter(institute=request.user.institute).exclude(programme="").values_list("programme", flat=True))),
        })

    def drop_unasked(self, form):
        """After the settings change, people who are no longer asked and have not answered leave the list."""
        rows = form.participations.filter(submitted=False)
        rows.exclude(user__in=form.audience()).delete()
        rows.exclude(target__in=[t.pk for t in form.targets()]).delete()

    def manage(self, request, pk):
        form = self.get(request, pk)
        self.add_counts(request.user, [form])
        targets = form.targets()
        people = {}
        for row in participations_for(request.user, form).select_related("user", "user__department").order_by("user__roll_no", "user__full_name"):
            entry = people.setdefault(row.user_id, {"person": row.user, "asked": 0, "done": 0})
            entry["asked"] += 1
            entry["done"] += row.submitted
        rows = list(people.values())
        for row in rows:
            row["status"] = "completed" if row["done"] == row["asked"] else "draft" if row["done"] else "none"
        per_target = {r["target"]: r for r in participations_for(request.user, form).values("target").annotate(
            asked=Count("pk"), answered=Count("pk", filter=Q(submitted=True)))}
        return self.render(request, "manage", {
            "object": form, "rows": rows, "waiting": sum(r["status"] != "completed" for r in rows),
            "courses": [(t, per_target.get(t.pk, {"asked": 0, "answered": 0})) for t in targets if t.pk],
            "questions": sum(len(f["rows"]) if f["type"] == "grid" else 1 for _, f in sc.iter_fields(form.schema)),
            "expected": form.audience().count() if form.status == "draft" else None,
            "problems": self.problems(form) if form.status == "draft" else [],
            "departments": sorted({r["person"].department.name for r in rows if r["person"].department}),
        })

    def questions(self, request, pk):
        form = self.get(request, pk, edit=True)
        return self.render(request, "questions", {
            "object": form, "answered": form.responses.count(),
            "data": {"schema": form.schema, "types": sc.FIELD_TYPES, "columnTypes": sc.COLUMN_TYPES, "feedback": True, "partB": self.part_b, "paperNote": paper.NOTE,
                     "saveUrl": self.url("save_questions", pk), "standard": type(self).sample()},
        })

    def save_questions(self, request, pk):
        form = self.get(request, pk, edit=True)
        if form.status == "closed":
            return JsonResponse({"errors": ["This form is closed. Reopen it to change the questions."]}, status=400)
        try:
            schema = sc.clean_schema(json.loads(request.body).get("schema"))
        except (ValueError, AttributeError):
            return JsonResponse({"errors": ["The form could not be read. Reload the page and try again."]}, status=400)
        except ValidationError as error:
            return JsonResponse({"errors": error.messages}, status=400)
        form.schema, form.updated_by = schema, request.user
        if form.is_published and (problems := self.problems_before_publishing(form)):
            return JsonResponse({"errors": problems}, status=400)
        form.save(update_fields=["schema", "updated_by", "updated_at"])
        self.log(request, form, "changed the questions", "pen-ruler")
        return JsonResponse({"schema": form.schema})

    def change_state(self, request, pk):
        form, action = self.get(request, pk, edit=True), request.POST.get("action")
        if (action, form.status) in (("publish", "draft"), ("reopen", "closed")):
            try:
                sc.clean_schema(form.schema)
                problems = self.problems(form)
            except ValidationError as error:
                problems = error.messages
            if problems:
                messages.error(request, "The form is not ready. " + " ".join(problems))
                return redirect(self.url("questions", pk))
            if form.is_past_last_date:
                messages.error(request, "The last date has already passed. Choose a new last date first.")
                return redirect(self.url("edit", pk))
            form.status, form.published_at, form.updated_by = "published", form.published_at or timezone.now(), request.user
            form.save(update_fields=["status", "published_at", "updated_by", "updated_at"])
            form.sync_audience()
            when = f"opens on {form.opens_on:%d %b %Y}" if form.is_scheduled else "is open"
            waiting = User.objects.filter(pk__in=form.participations.filter(submitted=False).values("user")).select_related("institute")
            told = notify(waiting, f"{form.title} {when}", f"Give your feedback by {form.closes_on:%d %b %Y}.", self.url("home"), self.feature.icon)
            self.log(request, form, "published" if action == "publish" else "reopened", "bullhorn")
            if told:
                messages.success(request, f"The form is published. {told} {self.respondents} are notified.")
            else:
                messages.warning(request, f"The form is published, but no {self.respondents} match it yet. "
                                          f"Check the settings, or add the {self.respondents}. People you add now are asked automatically.")
        elif action == "close" and form.status == "published":
            form.status, form.updated_by = "closed", request.user
            form.save(update_fields=["status", "updated_by", "updated_at"])
            self.log(request, form, "closed", "lock")
            messages.success(request, "The form is closed. Nobody can answer now.")
        return redirect(self.url("form", pk))

    def remind(self, request, pk):
        form = self.get(request, pk)
        if not form.is_open:
            messages.error(request, "Reminders can be sent only while the form is open.")
            return redirect(self.url("form", pk))
        form.sync_audience()
        waiting = participations_for(request.user, form).filter(submitted=False, user__is_active=True)
        waiting = waiting.exclude(target__in=[t.pk for t in form.targets() if t.optional])
        told = notify(User.objects.filter(pk__in=waiting.values("user")).select_related("institute"), f"Reminder: {form.title}",
                      f"Your feedback is still pending. The last date is {form.closes_on:%d %b %Y}.", self.url("home"), "bell")
        if told:
            self.log(request, form, f"sent a reminder to {told} {self.respondents}", "bell")
            messages.success(request, f"Reminder sent to {told} {self.respondents}.")
        else:
            messages.info(request, "Everyone has already answered.")
        return redirect(self.url("form", pk))

    def remove(self, request, pk):
        """A form without responses is deleted. One with responses is only put away, and can be restored."""
        form = self.get(request, pk, edit=True)
        if form.responses.exists():
            form.removed_at, form.updated_by = timezone.now(), request.user
            form.save(update_fields=["removed_at", "updated_by", "updated_at"])
            messages.success(request, "The form is removed. Its responses are kept, and you can restore it from “Removed forms”.")
        else:
            form.delete()
            messages.success(request, "The form is deleted.")
        self.log(request, form, "removed", "trash")
        return redirect(self.url("home"))

    def restore(self, request, pk):
        form = self.get(request, pk, edit=True, removed=True)
        form.removed_at, form.updated_by = None, request.user
        form.save(update_fields=["removed_at", "updated_by", "updated_at"])
        self.log(request, form, "restored", "trash-arrow-up")
        messages.success(request, "The form is restored.")
        return redirect(self.url("form", pk))

    # ------------------------------------------------------------------ results

    def selection(self, request, form):
        """The responses picked with the filters on the results page."""
        responses, held = readable_responses(request.user, form)
        target, department = request.GET.get("about", ""), request.GET.get("department", "")
        if target.isdigit():
            responses = [r for r in responses if r.target == int(target)]
        if department.isdigit() and sees_all(request.user):
            responses = [r for r in responses if r.department_id == int(department)]
        return responses, held, target, department

    def hides_names(self, user, form, response):
        """Someone who is rated never sees who wrote the response."""
        person = self.rated_person(form, response.target)
        return person is not None and person.pk == user.pk

    def masked(self, user, form, responses):
        for response in responses:
            response.hidden = not response.is_anonymous and self.hides_names(user, form, response)
            if response.hidden:
                response.details = {}
                response.details["name"] = "Name hidden"
        return responses

    def results(self, request, pk):
        form = self.get(request, pk)
        self.add_counts(request.user, [form])
        responses, held, target, department = self.selection(request, form)
        responses = self.masked(request.user, form, responses)
        summary = results.summarise(form, responses)
        targets = {t.pk: t for t in form.targets()}
        for response in responses:
            response.about = targets.get(response.target)
        for group in summary["comments"]:
            for item in group["items"]:
                item["about"] = targets.get(item["target"]).heading if targets.get(item["target"]) else ""
        departments = {r.department_id: r.department for r in form.responses.select_related("department") if r.department} if (
            sees_all(request.user) and not form.department_id) else {}
        return self.render(request, "results", {
            "object": form, "summary": summary, "attainment": results.attainment(form, summary), "responses": responses, "held": held,
            "targets": [t for t in targets.values() if t.pk], "target": target, "department": department,
            "departments": sorted(departments.values(), key=lambda d: d.name), "minimum": settings.MIN_ANONYMOUS_RESPONSES,
            "comparison": self.comparison(form, responses) if not target else [],
            "data": {"ratings": summary["ratings"], "sections": summary["sections"], "choices": summary["choices"],
                     "comparison": self.comparison(form, responses) if not target else []},
        })

    def comparison(self, form, responses):
        """Average of each course of the form, best first."""
        rows = []
        for target in form.targets():
            scores = [r.score for r in responses if r.target == target.pk and r.score is not None]
            if target.pk and scores:
                rows.append({"label": target.heading, "detail": target.detail, "average": round(sum(scores) / len(scores), 2), "answers": len(scores)})
        return sorted(rows, key=lambda r: -r["average"]) if len(rows) > 1 else []

    def save_action(self, request, pk):
        form = self.get(request, pk, edit=True)
        form.action_taken = request.POST.get("action_taken", "").strip()[:8000]
        form.share_action = bool(request.POST.get("share_action")) and bool(form.action_taken)
        form.updated_by = request.user
        form.save(update_fields=["action_taken", "share_action", "updated_by", "updated_at"])
        self.log(request, form, "wrote the action taken", "clipboard-check")
        messages.success(request, "The action taken is saved.")
        return redirect(self.url("results", pk) + "#action")

    def _readable(self, request, pk, response):
        form = self.get(request, pk)
        shown, _ = readable_responses(request.user, form)
        found = next((r for r in shown if r.pk == response), None)
        if found is None:
            raise Http404
        found.form = form
        return self.masked(request.user, form, [found])[0]

    def response_context(self, response):
        target = response.form.target(response.target)
        if self.part_b:
            rated, rest = paper.questionnaire(sc.readable(response.schema_snapshot, response.answers))
            return {"response": response, "object": response.form, "rated": rated, "rest": rest,
                    "parts": self.paper_parts(response.form, response.details if not response.is_anonymous else {"name": "Anonymous"},
                                              response.when, response.department)}
        return {"response": response, "object": response.form, "details": self.form_details(response.form, target),
                "person": [(label, response.details.get(key, "")) for key, label in self.person_labels()] if not response.is_anonymous and not getattr(response, "hidden", False) else [],
                "sections": sc.readable(response.schema_snapshot, response.answers)}

    def person_labels(self):
        return [(key, label) for key, label, _ in self.person_details(User())]

    def response(self, request, pk, response):
        return self.render(request, "response", self.response_context(self._readable(request, pk, response)))

    def response_pdf(self, request, pk, response):
        found = self._readable(request, pk, response)
        return send_file(pdf.response_pdf(self, found), pdf.response_name(self, found), "application/pdf")

    def export_excel(self, request, pk):
        form = self.get(request, pk)
        form.sync_audience()
        responses, held, *_ = self.selection(request, form)
        waiting = participations_for(request.user, form).filter(submitted=False).select_related("user", "user__department").order_by(
            "user__roll_no", "user__full_name")
        content = excel.build(self, form, self.masked(request.user, form, responses), held, waiting)
        return send_file(content, pdf.safe_name(form.title, form.academic_year, form.pk) + ".xlsx", XLSX)

    def export_report(self, request, pk):
        form = self.get(request, pk)
        self.add_counts(request.user, [form])
        responses, held, target, _ = self.selection(request, form)
        content = pdf.report_pdf(self, form, responses, held, form.target(int(target)) if target.isdigit() else None)
        return send_file(content, pdf.safe_name(form.title, form.academic_year, "Report", form.pk) + ".pdf", "application/pdf")

    def export_responses(self, request, pk):
        form = self.get(request, pk)
        responses, *_ = self.selection(request, form)
        if not responses:
            messages.info(request, "There are no responses to export yet.")
            return redirect(self.url("results", pk))
        for response in self.masked(request.user, form, responses):
            response.form = form
        return send_file(pdf.zip_of(self, responses), pdf.safe_name(form.title, form.academic_year, "Responses", form.pk) + ".zip", "application/zip")

    def export_blank(self, request, pk):
        form = self.get(request, pk)
        return send_file(pdf.blank_pdf(self, form), pdf.safe_name(form.title, form.academic_year, "Blank") + ".pdf", "application/pdf")

    # ------------------------------------------------------------------ for students and alumni

    def rows_of(self, person):
        """This person's entries in every form of the app. Open forms are looked up afresh, so nobody is missed."""
        for form in self.Form.for_person(person):
            if form.is_past_last_date:
                continue
            known = set(form.participations.filter(user=person).values_list("target", flat=True))
            self.Participation.objects.bulk_create(
                [self.Participation(form=form, user=person, target=t.pk) for t in form.targets() if t.pk not in known], ignore_conflicts=True)
        return self.Participation.objects.filter(user=person, form__removed_at=None).exclude(form__status="draft").select_related(
            "form", "form__department").order_by("-form__academic_year", "form__closes_on", "target")

    def pending(self, person):
        """What this person can still answer: [{form, target}], open forms first, then ones that open later."""
        if person.role != self.respondent:
            return []
        waiting = [r for r in self.rows_of(person) if not r.submitted and (r.form.is_open or r.form.is_scheduled)]
        for row in waiting:
            row.about = row.form.target(row.target)
        return sorted([r for r in waiting if r.about], key=lambda r: (r.form.is_scheduled, r.about.optional, r.form.closes_on))

    def history(self, person):
        """Forms already answered, with the response when it carries the name."""
        rows = list(self.Participation.objects.filter(user=person, submitted=True, form__removed_at=None).select_related("form"))
        named = {(r.form_id, r.target): r for r in self.Response.objects.filter(respondent=person)}
        for row in rows:
            row.about, row.response = row.form.target(row.target), named.get((row.form_id, row.target))
            row.can_change = bool(row.response and row.form.is_open)
        return sorted(rows, key=lambda r: (r.form.academic_year, r.form_id), reverse=True)

    def _entry(self, request, pk, target, lock=False):
        self.rows_of(request.user)
        rows = self.Participation.objects.select_for_update() if lock else self.Participation.objects
        entry = get_object_or_404(rows.select_related("form"), user=request.user, form_id=pk, target=target,
                                  form__removed_at=None, form__institute=request.user.institute)
        entry.about = entry.form.target(target)
        if entry.about is None or entry.form.status == "draft":
            raise Http404
        return entry

    def fill(self, request, pk, target):
        entry = self._entry(request, pk, target)
        form, response = entry.form, None
        if entry.submitted:
            response = self.Response.objects.filter(form=form, target=target, respondent=request.user).first()
            if response is None:
                messages.info(request, "You have already answered this form anonymously. Use your receipt code to read it.")
                return redirect(self.url("receipt"))
        if not form.is_open:
            messages.info(request, f"This form opens on {form.opens_on:%d %b %Y}." if form.is_scheduled else "This form is not open any more.")
            return redirect(self.url("mine", response.pk) if response else self.url("home"))
        return self.render(request, "fill", {
            "object": form, "about": entry.about, "details": self.form_details(form, entry.about), "changing": bool(response),
            "person": [(label, value) for _, label, value in self.person_details(request.user, form)],
            "parts": self.paper_parts(form, {key: value for key, _, value in self.person_details(request.user, form)}, f"{timezone.localdate():%d %b %Y}",
                                      request.user.department) if self.part_b else [],
            "data": {"partB": self.part_b, "paperNote": paper.NOTE, "schema": form.schema, "answers": response.answers if response else {}, "changing": bool(response),
                     "anonymous": form.allow_anonymous, "submitUrl": self.url("submit", pk, target), "homeUrl": self.url("home"),
                     "receiptUrl": self.url("receipt")},
        })

    @transaction.atomic
    def _store(self, request, pk, target, answers, anonymous):
        entry = self._entry(request, pk, target, lock=True)
        form, person = entry.form, request.user
        response = self.Response.objects.filter(form=form, target=target, respondent=person).first() if entry.submitted else None
        if not form.is_open or (entry.submitted and response is None):
            return None, ""
        receipt = ""
        if response is None:
            response = self.Response(form=form, target=target, department=person.department)
        if anonymous and not entry.submitted:
            receipt = new_receipt()
            response.is_anonymous, response.receipt = True, receipt_hash(receipt)
        else:
            response.respondent, response.submitted_at, response.submitted_on = person, timezone.now(), timezone.localdate()
            response.details = {key: value for key, _, value in self.person_details(person, form)}
        response.answers, response.schema_snapshot = answers, form.schema
        response.set_score()
        response.save()
        if not entry.submitted:
            entry.submitted, entry.anonymous = True, bool(receipt)
            entry.save(update_fields=["submitted", "anonymous"])
        return response, receipt

    def submit(self, request, pk, target):
        entry = self._entry(request, pk, target)
        try:
            body = json.loads(request.body)
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        anonymous = body.get("anonymous") is True
        if anonymous and not entry.form.allow_anonymous:
            return JsonResponse({"error": "This form needs your name."}, status=422)
        answers, errors = sc.clean_answers(entry.form.schema, body.get("answers"))
        errors = {**sc.missing_required(entry.form.schema, answers), **errors}
        if errors:
            return JsonResponse({"error": "Some answers need your attention.", "errors": errors}, status=422)
        response, receipt = self._store(request, pk, target, answers, anonymous)
        if response is None:
            return JsonResponse({"error": CLOSED}, status=409)
        if receipt:  # sent once and kept nowhere, because it would connect the person to the response
            return JsonResponse({"receipt": receipt})
        messages.success(request, "Your feedback is submitted. Thank you.")
        return JsonResponse({"next": self.url("mine", response.pk)})

    def _mine(self, request, response):
        found = get_object_or_404(self.Response.objects.select_related("form__institute", "form__department"), pk=response, respondent=request.user)
        return found

    def mine(self, request, response):
        found = self._mine(request, response)
        return self.render(request, "response", {**self.response_context(found), "own": True, "can_change": found.form.is_open})

    def mine_pdf(self, request, response):
        found = self._mine(request, response)
        return send_file(pdf.response_pdf(self, found), pdf.response_name(self, found), "application/pdf")

    def receipt(self, request):
        """Open an anonymous response with its receipt code."""
        code = request.POST.get("code", "")
        if request.method == "POST":
            key = receipt_hash(code)
            found = self.Response.objects.select_related("form__institute", "form__department").filter(
                receipt=key, form__institute=request.user.institute).first() if key else None
            if found and request.POST.get("pdf"):
                return send_file(pdf.response_pdf(self, found), pdf.response_name(self, found), "application/pdf")
            if found:
                return self.render(request, "response", {**self.response_context(found), "own": True, "code": code})
        return self.render(request, "receipt", {"code": code, "wrong": request.method == "POST"})

    # ------------------------------------------------------------------ results for the faculty member who was rated

    def shared_results(self, user):
        if not user.is_employee:
            return []
        rows = []
        for form, target in self.shared_with(user):
            count = form.responses.filter(target=target.pk).count()
            rows.append({"form": form, "target": target, "count": count, "ready": count >= settings.MIN_ANONYMOUS_RESPONSES})
        return rows

    def open_forms(self, user):
        """Every published form of the institute, for the apps whose results all faculty may read."""
        if not (self.faculty_read and user.is_employee):
            raise PermissionDenied
        return self.Form.objects.filter(institute_id=user.institute_id, removed_at=None).exclude(status="draft").select_related("department", "institute")

    def open_results(self, request):
        """The results of every course or programme of the institute, also while a form is running. Faculty read them without
        the names of students, and the comments only after the last date."""
        user, get = request.user, request.GET
        everything = self.open_forms(user)
        forms = everything
        if get.get("year"):
            forms = forms.filter(academic_year=get["year"])
        if get.get("department", "").isdigit():
            forms = forms.filter(department_id=get["department"])
        if text := get.get("q", "").strip():
            forms = forms.filter(self.search(text)).distinct()
        page = paginate(request, forms, 20)
        self.add_counts(user, page.object_list, everyone=True)
        for form in page.object_list:
            form.ready = form.answered >= settings.MIN_ANONYMOUS_RESPONSES
        return self.render(request, "open_results", {
            "page": page, "any": everything.exists(), "filtering": any(get.get(k) for k in ("year", "department", "q")), "minimum": settings.MIN_ANONYMOUS_RESPONSES,
            "years": sorted(set(everything.values_list("academic_year", flat=True)), reverse=True), "departments": user.institute.departments.all()})

    def shared(self, request, pk, target):
        comments = True
        if self.faculty_read:
            form = get_object_or_404(self.open_forms(request.user), pk=pk)
            row = {"form": form, "target": form.target(target), "ready": form.responses.count() >= settings.MIN_ANONYMOUS_RESPONSES}
            comments = form.has_ended and self.shows_comments(request.user, form)
        else:
            row = next((r for r in self.shared_results(request.user) if r["form"].pk == pk and r["target"].pk == target), None)
        if row is None or row["target"] is None or not row["ready"]:
            raise Http404
        form = row["form"]
        responses, held = readable_responses(request.user, form, faculty_only=True)
        responses = [r for r in responses if r.target == target]
        for response in responses:
            response.details = {"name": ""}
        summary = results.summarise(form, responses)
        hidden = not comments and any(group["items"] for group in summary["comments"])
        if not comments:
            summary["comments"] = []
        return self.render(request, "results", {
            "object": form, "summary": summary, "attainment": results.attainment(form, summary), "shared_view": True, "comments_hidden": hidden,
            "back": self.url("open_results" if self.faculty_read and request.user.manages_feedback else "home"), "about": row["target"],
            "held": held, "minimum": settings.MIN_ANONYMOUS_RESPONSES,
            "data": {"ratings": summary["ratings"], "sections": summary["sections"], "choices": summary["choices"], "comparison": []},
        })
