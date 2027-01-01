"""Made-up answers for the sample records. sample-records.json says who answered what and how well; the words and ratings are made up here."""
import datetime

from django.utils import timezone

from core import schema as sc

COMMENTS = ["More numerical problems in class would help.", "Please upload the notes before the class.", "Good teaching, but the last unit was rushed.",
            "More laboratory time is needed.", "The projector in room 12 is often not working.", "Industrial visits should be arranged every year."]
OUTCOMES = ["Explain the principles of the subject", "Analyse standard problems and choose a method", "Design a simple system for given needs",
            "Use modern software tools for the subject", "Evaluate the result and present it clearly"]
REMARKS = {
    "hod": ["Sincere in class work. Recommended.", "Regular and helpful to students. Recommended.", "Good laboratory work. Should publish more."],
    "hoi": ["Good results this year. Recommended.", "Recommended. Should take part in more training.", "Dependable in examination duties. Recommended."],
    "director": ["Recommended. More sponsored work is advised.", "Satisfactory progress. Recommended.", "A good year. Recommended."],
    "chairman": ["Approved.", "Approved with appreciation.", "Approved. Keep up the good work."],
}


def appraisal(rnd, subjects, labs, year):
    """A filled self-appraisal form for someone who teaches these subjects. `year` is the first year of the session."""
    subjects, labs = subjects or ["the main subject", "an elective subject"], labs or ["the main laboratory"]
    chosen = rnd.sample(subjects, min(len(subjects), rnd.choice([2, 3])))
    days = [rnd.randint(68, 92) for _ in chosen]
    month = lambda: rnd.choice([f"Aug {year}", f"Nov {year}", f"Feb {year + 1}", f"Apr {year + 1}"])
    paper = lambda kind: {"title": f"Sample study {rnd.randint(10, 99)} on {rnd.choice(subjects).lower()}", kind: "Sample " + kind, "published": month()}
    sometimes = lambda text: text if rnd.random() < .5 else ""
    asked, ready = rnd.random() < .7, rnd.random() < .7
    return {
        "responsibilities": f"Teaching {' and '.join(chosen[:2])}.\nLaboratory in-charge, {rnd.choice(labs)}.\nMember of the examination committee.",
        "theory": [{"subject": s, "working_days": d, "classes_taken": max(40, d - rnd.randint(0, 12))} for s, d in zip(chosen, days)],
        "labs": [{"lab": lab, "classes_taken": rnd.randint(20, 42)} for lab in labs[: rnd.choice([1, 2])]],
        "tutorials": rnd.randint(0, 24), "extra_classes": rnd.randint(0, 12), "projects_guided": rnd.randint(1, 6),
        "student_feedback": {"value": "yes" if asked else "no", "details": "Collected at the end of each semester." if asked else ""},
        "achievements": sometimes("Coordinated the annual technical exhibition."),
        "research_details": sometimes(f"Working on low-cost methods for {chosen[0].lower()}."), "sponsored_research": "",
        "journal_foreign": [paper("journal") for _ in range(rnd.choice([0, 0, 1]))], "journal_indian": [paper("journal") for _ in range(rnd.choice([0, 1, 1, 2]))],
        "conference": [paper("conference") for _ in range(rnd.choice([0, 1, 2]))],
        "consultancy": [{"work": "Material testing", "client": "Local contractor", "period": "3 months"}] if rnd.random() < .2 else [],
        "weaknesses": ["Paper work takes longer than planned", "Limited exposure to industry", "Public speaking in large groups"],
        "strengths": ["Regular and punctual", "Clear explanation in class", "Good rapport with students"],
        "extra_responsibility": {"value": "yes" if ready else "no", "details": "Training and placement work." if ready else "Present load is full."},
        "participation": "Took part in the sports committee and the admission counselling.",
        "short_term": [{"programme": rnd.choice(["Outcome based education", "Modern teaching tools", "Laboratory safety"]), "organiser": "Sample training centre",
                        "days": rnd.choice([3, 5, 5, 10]), "part": rnd.choice(["Attended", "Attended", "Organized"])} for _ in range(rnd.randint(0, 2))],
        "long_term": sometimes("Ph.D. course work completed, literature review in progress."), "developmental": sometimes("Prepared new laboratory manuals."),
        "training": "Training in simulation software.", "ideas": rnd.choice(["Start a testing service for nearby industries.", "Hold a monthly alumni lecture."]),
        "quality": {"value": rnd.choice(["yes", "yes", "no"]), "details": ""},
    }


def _ratings(rnd, schema, average):
    """Ratings scattered around an average of 1 to 5."""
    answers = {}
    for _, field in sc.iter_fields(schema):
        pick = lambda: max(1, min(5, round(rnd.gauss(average, .8))))
        if field["type"] == "scale":
            answers[field["id"]] = pick()
        elif field["type"] == "grid":
            answers[field["id"]] = {row["id"]: sc.NOT_APPLICABLE if field["na"] and rnd.random() < .06 else pick() for row in field["rows"]}
        elif field["type"] == "longtext" and rnd.random() < .3:
            answers[field["id"]] = rnd.choice(COMMENTS)
    return answers


def respond(rnd, site, form, count, average):
    """Answer a feedback form `count` times, by people it asks, around the given average. Returns how many could answer."""
    form.sync_audience()
    if not form.participations.exists():  # a form whose last date has passed
        site.Participation.objects.bulk_create([site.Participation(form=form, user=u, target=t.pk) for u in form.audience() for t in form.targets()], batch_size=300)
    asked = list(form.participations.select_related("user__department").order_by("pk"))
    last = min(form.closes_on, timezone.localdate())
    responses, rows = [], rnd.sample(asked, min(count, len(asked)))
    for row in rows:
        row.submitted, row.anonymous = True, form.allow_anonymous and rnd.random() < .45
        answers, _ = sc.clean_answers(form.schema, _ratings(rnd, form.schema, average))
        response = site.Response(form=form, target=row.target, department=row.user.department, is_anonymous=row.anonymous, answers=answers, schema_snapshot=form.schema,
                                 submitted_on=form.opens_on + datetime.timedelta(days=rnd.randint(0, max(0, (last - form.opens_on).days))))
        if not row.anonymous:
            response.respondent = row.user
            clock = datetime.time(rnd.randint(9, 20), rnd.randint(0, 59))
            response.submitted_at = min(timezone.now(), timezone.make_aware(datetime.datetime.combine(response.submitted_on, clock)))
            response.details = {key: value for key, _, value in site.person_details(row.user, form)}
        response.set_score()
        responses.append(response)
    site.Response.objects.bulk_create(responses, batch_size=200)
    site.Participation.objects.bulk_update(rows, ["submitted", "anonymous"], batch_size=200)
    return len(rows)
