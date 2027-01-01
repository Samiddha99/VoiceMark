"""Pages of the teaching feedback app. The common ones are in core/feedback/site.py."""
from collections import defaultdict

from django.conf import settings
from django.db.models import Q
from django.urls import path

from core.feedback.access import forms_for, reader_required, sees_all
from core.feedback.site import FeedbackSite
from teaching_feedback import models
from teaching_feedback.forms import CourseFormSet, TeachingSettingsForm
from teaching_feedback.sample_form import sample_schema


class TeachingFeedback(FeedbackSite):
    key = "teaching_feedback"
    models = models
    settings_form = TeachingSettingsForm
    default_title = "Student Feedback Form on Teaching"
    sample = sample_schema
    about = "course"

    def more_urls(self):
        return [path("faculty/", reader_required(self.faculty), name="faculty")]

    def course_rows(self, request, form):
        return CourseFormSet(request.POST or None, instance=form, institute=request.user.institute, prefix="courses")

    def search(self, text):
        return super().search(text) | Q(courses__name__icontains=text) | Q(courses__code__icontains=text) | Q(courses__faculty__full_name__icontains=text)

    def problems_before_publishing(self, form):
        return [] if form.targets() else ["Add at least one course in the settings."]

    def rated_person(self, form, target):
        course = form.target(target)
        return course.faculty if course else None

    def form_details(self, form, target):
        return [("Programme", form.programme), ("Academic Year", form.academic_year), ("Semester", form.semester),
                ("Course Name", target.name if target else ""), ("Course Code", target.code if target else ""),
                ("Name of Faculty", target.faculty.full_name if target else "")]

    def shared_with(self, user):
        found = []
        for form in models.FeedbackForm.objects.filter(courses__faculty=user, share_with_faculty=True, removed_at=None).exclude(status="draft").distinct():
            if form.status == "closed" or form.is_past_last_date:
                found += [(form, course) for course in form.targets() if course.faculty_id == user.pk]
        return found

    def faculty(self, request):
        """Average of every faculty member over all courses of a year."""
        user = request.user
        forms = forms_for(user, models.FeedbackForm).filter(removed_at=None).exclude(status="draft")
        institutes = list(user.organization.institutes.filter(is_active=True)) if user.is_admin else []
        chosen = next((i for i in institutes if str(i.pk) == request.GET.get("institute")), institutes[0] if institutes else None)
        if chosen:
            forms = forms.filter(institute=chosen)
        years = sorted(set(forms.values_list("academic_year", flat=True)), reverse=True)
        year = request.GET.get("year") if request.GET.get("year") in years else (years[0] if years else None)
        courses = {c.pk: c for c in models.TaughtCourse.objects.filter(form__in=forms.filter(academic_year=year)).select_related(
            "faculty__department", "form")}
        responses = models.Response.objects.filter(target__in=courses, score__isnull=False)
        if not sees_all(user):
            responses = responses.filter(department_id=user.department_id)
        scores = defaultdict(list)
        for target, score in responses.values_list("target", "score"):
            scores[target].append(score)
        people = {}
        for pk, course in courses.items():
            if len(scores[pk]) < settings.MIN_ANONYMOUS_RESPONSES:
                continue
            row = people.setdefault(course.faculty_id, {"person": course.faculty, "courses": [], "scores": []})
            row["scores"] += scores[pk]
            row["courses"].append({"course": course, "count": len(scores[pk]), "average": round(sum(scores[pk]) / len(scores[pk]), 2)})
        rows = sorted(people.values(), key=lambda r: r["person"].full_name)
        for row in rows:
            row["average"] = round(sum(row["scores"]) / len(row["scores"]), 2)
            row["courses"].sort(key=lambda c: (c["course"].form.semester or 0, c["course"].name))
        return self.render(request, "faculty", {
            "rows": rows, "institutes": institutes, "chosen": chosen, "years": years, "year": year, "minimum": settings.MIN_ANONYMOUS_RESPONSES,
            "data": [{"label": r["person"].full_name, "average": r["average"], "answers": len(r["scores"])}
                     for r in sorted(rows, key=lambda r: -r["average"])],
        })


site = TeachingFeedback()
