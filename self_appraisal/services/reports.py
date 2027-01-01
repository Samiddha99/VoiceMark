"""Figures behind the interactive reports."""
from collections import defaultdict

from django.utils import timezone

from core import schema as sc
from self_appraisal.models import Submission


def _average(numbers):
    return round(sum(numbers) / len(numbers), 1) if numbers else None


def scope_people(user, cycle):
    """Faculty whose progress this person may follow: everyone, one institute for its head, or one department for its head."""
    people = cycle.participants().select_related("department", "institute")
    if user.is_admin:
        return people
    if user.is_hoi:
        return people.filter(institute_id=user.institute_id).exclude(pk=user.pk)
    if user.is_hod:
        return people.filter(department_id=user.department_id).exclude(pk=user.pk)
    return people.none()


def progress(cycle, people):
    """Counts of each status among the given people."""
    ids = [p.pk for p in people]
    statuses = dict(Submission.objects.filter(cycle=cycle, user_id__in=ids).values_list("user_id", "status"))
    counts = {"completed": 0, "submitted": 0, "returned": 0, "draft": 0, "none": 0}
    for pk in ids:
        counts[statuses.get(pk, "none")] += 1
    counts["total"] = len(ids)
    counts["received"] = counts["completed"] + counts["submitted"]
    counts["pending"] = counts["total"] - counts["received"]
    counts["percent"] = round(100 * counts["received"] / counts["total"]) if ids else 0
    return counts


def institutes_of(people):
    """Short names for a filter, or nothing when everyone is from one institute."""
    names = sorted({p.institute.short_name for p in people})
    return names if len(names) > 1 else []


def department_label(person, several):
    """The department, with the institute when the people come from more than one."""
    name = person.department.name if person.department else "Head of Institute" if person.is_hoi else "No department"
    return f"{name}, {person.institute.short_name}" if several else name


def department_progress(cycle, people):
    several = len({p.institute_id for p in people}) > 1
    statuses = dict(Submission.objects.filter(cycle=cycle).values_list("user_id", "status"))
    rows = {}
    for person in people:
        name = department_label(person, several)
        row = rows.setdefault(name, {"name": name, "completed": 0, "submitted": 0, "returned": 0, "draft": 0, "none": 0, "total": 0})
        row[statuses.get(person.pk, "none")] += 1
        row["total"] += 1
    for row in rows.values():
        row["received"] = row["completed"] + row["submitted"]
        row["percent"] = round(100 * row["received"] / row["total"])
    return sorted(rows.values(), key=lambda r: r["name"])


def individual(submission, viewer):
    """Numbers for one person's report: this year, earlier years, and averages for comparison."""
    schema, answers = submission.schema, submission.answers
    definitions = sc.metric_definitions(schema)
    values = sc.metric_values(schema, answers)
    own = viewer.pk == submission.user_id
    history = [s for s in Submission.objects.filter(user=submission.user, status__in=Submission.VIEWABLE)
               .select_related("cycle").order_by("cycle__academic_year")]
    if submission.pk not in {s.pk for s in history}:
        history.append(submission)
    years = [s.cycle.academic_year for s in history]
    mine = {s.pk: sc.metric_values(s.schema, s.answers) for s in history}

    institute, department = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    if not own:  # people see their own figures only, never other people's averages
        peers = Submission.objects.filter(
            cycle_id__in=[s.cycle_id for s in history], status__in=Submission.VIEWABLE, user__institute_id=submission.user.institute_id,
        ).select_related("user", "cycle")
        for peer in peers:
            for key, value in sc.metric_values(peer.schema, peer.answers).items():
                institute[peer.cycle.academic_year][key].append(value)
                if peer.user.department_id == submission.user.department_id:
                    department[peer.cycle.academic_year][key].append(value)

    this_year = submission.cycle.academic_year
    earlier = [s for s in history if s.cycle.academic_year < this_year]
    previous = mine[earlier[-1].pk] if earlier else {}
    metrics = []
    for definition in definitions:
        key = definition["key"]
        if key not in values and not any(key in m for m in mine.values()):
            continue
        metrics.append({
            **definition, "value": values.get(key), "previous": previous.get(key),
            "history": [mine[s.pk].get(key) for s in history],
            "department": [_average(department[y][key]) for y in years],
            "institute": [_average(institute[y][key]) for y in years],
        })

    tables = []
    for _, field in sc.iter_fields(schema):
        rows = answers.get(field["id"]) or []
        numeric = [c for c in field.get("columns", []) if c["type"] == "number"]
        if field["type"] == "table" and numeric and rows:
            naming = next((c for c in field["columns"] if c["type"] != "number"), None)
            tables.append({
                "id": field["id"], "label": field["label"],
                "rows": [(sc.cell_text(naming, r.get(naming["id"])) if naming else "") or f"Row {i}" for i, r in enumerate(rows, 1)],
                "series": [{"label": c["label"], "values": [r.get(c["id"]) for r in rows]} for c in numeric],
            })
    counts = [{"label": m["entries_of"], "value": m["value"] or 0} for m in metrics if m["kind"] == "count"]
    ratings = [{"label": m["label"], "value": m["value"], "max": m["max"]} for m in metrics
               if m["kind"] == "rating" and m["value"] is not None]
    return {
        "year": this_year, "years": years, "previousYear": earlier[-1].cycle.academic_year if earlier else None,
        "own": own, "metrics": metrics, "tables": tables, "counts": counts, "ratings": ratings,
        "name": submission.profile.get("name"), "departmentName": submission.profile.get("department"),
        "departmentForms": 0 if own else Submission.objects.filter(
            cycle=submission.cycle, status__in=Submission.VIEWABLE,
            user__department_id=submission.user.department_id).count(),
        "instituteForms": 0 if own else Submission.objects.filter(
            cycle=submission.cycle, status__in=Submission.VIEWABLE, user__institute_id=submission.user.institute_id).count(),
    }


def whole_year(cycle, people, schema=None):
    """Everything the year report filters and draws in the browser."""
    schema = schema or cycle.schema
    forms = {s.user_id: s for s in Submission.objects.filter(cycle=cycle, user__in=people)}
    several = len({p.institute_id for p in people}) > 1
    yes_no = [f for _, f in sc.iter_fields(schema) if f["type"] in ("yesno", "choice")]
    rows = []
    for person in people:
        form = forms.get(person.pk)
        viewable = bool(form and form.is_viewable)
        row = {
            "id": person.pk, "name": person.full_name, "code": person.employee_code, "designation": person.designation,
            "department": department_label(person, several), "institute": person.institute.short_name,
            "status": form.status if form else "none", "late": viewable and form.is_late,
            "submitted": timezone.localtime(form.submitted_at).date().isoformat() if viewable and form.submitted_at else None,
            "url": form.get_absolute_url() if viewable else None,
            "metrics": sc.metric_values(form.schema, form.answers) if viewable else {}, "picks": {},
        }
        if viewable:
            for field in yes_no:
                value = form.answers.get(field["id"])
                picked = value.get("value") if isinstance(value, dict) else value
                if picked:
                    row["picks"][field["id"]] = {"yes": "Yes", "no": "No"}.get(picked, picked)
        rows.append(row)
    return {
        "people": rows, "institutes": institutes_of(people), "metrics": sc.metric_definitions(schema),
        "choices": [{"id": f["id"], "label": f["label"],
                     "options": ["Yes", "No"] if f["type"] == "yesno" else f["options"]} for f in yes_no],
        "questions": [{"id": f["id"], "label": f["label"], "section": s["title"]} for s, f in sc.iter_fields(schema)],
        "opens": cycle.opens_on.isoformat(), "closes": cycle.closes_on.isoformat(),
    }
