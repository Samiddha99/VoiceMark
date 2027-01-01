"""How the students rated one faculty member: all courses of the teaching feedback put together.

The person sees figures only after a form has ended and when at least MIN_ANONYMOUS_RESPONSES students answered, so that no
single student can be recognised. Those who handle the forms see what they can also open in the results of each form.
"""
from collections import Counter, defaultdict

from django.conf import settings
from django.db.models import Avg, Count, Q

from core.feedback import results
from core.feedback.access import forms_for
from teaching_feedback.models import FeedbackForm, Participation, Response, TaughtCourse

ENOUGH_QUESTIONS = 6  # from here on it makes sense to name the strongest and the weakest


def _average(values, digits=2):
    values = list(values)
    return round(sum(values) / len(values), digits) if values else None


def _ended(form):
    return form.status == "closed" or form.is_past_last_date


def _without_small_groups(responses):
    """Leaves out anonymous responses of a group so small that one could be traced, as in the results of a form."""
    groups = Counter((r.target, r.department_id) for r in responses if r.is_anonymous)
    return [r for r in responses if not r.is_anonymous or groups[r.target, r.department_id] >= settings.MIN_ANONYMOUS_RESPONSES]


def analyse(person, viewer, year=""):
    own = person.pk == viewer.pk
    courses = list(TaughtCourse.objects.filter(faculty=person, form__removed_at=None).exclude(form__status="draft").select_related("form__department", "form__institute"))
    years = sorted({c.form.academic_year for c in courses}, reverse=True)
    year = year if year in years else ""
    courses = [c for c in courses if not year or c.form.academic_year == year]
    courses.sort(key=lambda c: (c.form.academic_year, c.form.semester or 0, c.name), reverse=True)
    found = defaultdict(list)
    for response in Response.objects.filter(target__in=[c.pk for c in courses]).select_related("form"):
        found[response.target].append(response)
    asked = {r["target"]: r["n"] for r in Participation.objects.filter(target__in=[c.pk for c in courses]).values("target").annotate(n=Count("pk"))}
    readable = set() if own else set(forms_for(viewer, FeedbackForm).values_list("pk", flat=True))

    rows, used, comments, questions = [], [], [], {}
    for course in courses:
        form, given = course.form, found[course.pk]
        reason = ""
        if own and not _ended(form):
            reason = f"Shown after the last date, {form.closes_on:%d %b %Y}"
        shown = [] if reason else given if own else _without_small_groups(given)
        if not reason and len(shown) < (settings.MIN_ANONYMOUS_RESPONSES if own else 1):
            shown, reason = [], "No responses yet" if not given else "Too few responses to show"
        summary = results.summarise(form, shown) if shown else None
        scores = [r.score for r in shown if r.score is not None]
        used += [(form.academic_year, score) for score in scores]
        rows.append({
            "course": course, "form": form, "asked": asked.get(course.pk, 0), "answered": len(given), "average": _average(scores), "reason": reason,
            "rate": round(100 * len(given) / asked[course.pk]) if asked.get(course.pk) else None, "link": form.pk in readable})
        for rating in summary["ratings"] if summary else []:
            if rating["answers"]:
                entry = questions.setdefault((rating["section"], rating["label"]), {"section": rating["section"], "label": rating["label"], "answers": 0, "sum": 0})
                entry["answers"] += rating["answers"]
                entry["sum"] += rating["average"] * 5 / rating["max"] * rating["answers"]
        if summary and (not own or form.share_with_faculty):
            comments += [{"text": item["text"], "course": course.heading, "year": form.academic_year, "question": group["label"]}
                         for group in summary["comments"] for item in group["items"]]

    questions = [{"section": q["section"], "label": q["label"], "answers": q["answers"], "average": round(q["sum"] / q["answers"], 2)} for q in questions.values()]
    sections = []
    for title in dict.fromkeys(q["section"] for q in questions):
        sections.append({"name": title, "average": _average(q["average"] for q in questions if q["section"] == title)})
    ranked = sorted(questions, key=lambda q: -q["average"]) if len(questions) >= ENOUGH_QUESTIONS else []
    by_year = defaultdict(list)
    for name, score in used:
        by_year[name].append(score)
    return {
        "own": own, "years": years, "year": year, "courses": rows, "rated": sum(r["average"] is not None for r in rows), "responses": len(used),
        "average": _average(score for _, score in used), "questions": questions, "sections": sections, "strong": ranked[:3], "weak": ranked[::-1][:3],
        "by_year": [{"name": name, "average": _average(by_year[name]), "count": len(by_year[name])} for name in sorted(by_year)],
        "comments": comments, "hidden_comments": own and any(r["average"] is not None and not r["form"].share_with_faculty for r in rows),
        "others": _others(person, year, 3 if own else 1),
        "chart": [{"name": f"{r['course'].name} ({r['form'].academic_year})", "average": r["average"]} for r in rows if r["average"] is not None]}


def _others(person, year, least):
    """Average of the other faculty of the department, or None when so few were rated that it would tell about one of them."""
    if not person.department_id:
        return None
    courses = TaughtCourse.objects.filter(faculty__department_id=person.department_id, form__removed_at=None, form__status__in=["published", "closed"]).exclude(faculty=person)
    if year:
        courses = courses.filter(form__academic_year=year)
    taught_by = dict(courses.values_list("pk", "faculty_id"))
    scores = list(Response.objects.filter(target__in=taught_by, score__isnull=False).values_list("target", "score"))
    counts = Counter(taught_by[target] for target, _ in scores)
    rated = {who for who, count in counts.items() if count >= settings.MIN_ANONYMOUS_RESPONSES}
    return _average(score for target, score in scores if taught_by[target] in rated) if len(rated) >= least else None


def averages(people):
    """{person: average} for a list of faculty, for those with enough responses."""
    courses = dict(TaughtCourse.objects.filter(faculty__in=people, form__removed_at=None).exclude(form__status="draft").values_list("pk", "faculty_id"))
    total = defaultdict(lambda: [0, 0.0])
    for row in Response.objects.filter(target__in=courses).values("target").annotate(n=Count("pk", filter=Q(score__isnull=False)), mean=Avg("score")):
        entry = total[courses[row["target"]]]
        entry[0] += row["n"]
        entry[1] += (row["mean"] or 0) * row["n"]
    return {who: round(amount / count, 2) for who, (count, amount) in total.items() if count >= settings.MIN_ANONYMOUS_RESPONSES}
