"""Works out the figures of a feedback form. The page, the PDF and the Excel file all use the same ones."""
import datetime
from collections import Counter

from django.utils import timezone

from core import schema as sc


def moment(response):
    """To put responses in order of time. One without a time of day counts as the start of its day."""
    day = timezone.make_aware(datetime.datetime.combine(response.submitted_on, datetime.time.min))
    return response.submitted_at if response.has_time else day


def _questions(form, responses):
    """Every question asked, in form order, including ones changed or removed after some people had answered."""
    found, seen = [], set()
    for schema in [form.schema] + [r.schema_snapshot for r in responses]:
        for section, field in sc.iter_fields(schema):
            if field["id"] not in seen:
                seen.add(field["id"])
                found.append((section["title"], field))
    return found


def _rating(section, key, code, label, labels, na, values):
    """One line of figures. labels run from the best choice to the lowest."""
    count = Counter(values)
    scores = [v for v in values if isinstance(v, int)]
    top = len(labels)
    average = round(sum(scores) / len(scores), 2) if scores else None
    return {
        "key": key, "code": code, "label": label, "section": section, "labels": labels, "max": top, "na": na,
        "counts": [count[top - i] for i in range(top)], "na_count": count[sc.NOT_APPLICABLE], "answers": len(scores),
        "average": average, "percent": round(100 * average / top) if average is not None else None,
    }


def summarise(form, responses):
    ratings, choices, comments, number = [], [], [], 0
    for section, field in _questions(form, responses):
        values = [r.answers.get(field["id"]) for r in responses]
        kind = field["type"]
        if kind == "scale":
            number += 1
            ratings.append(_rating(section, field["id"], str(number), field["label"], field["labels"], field.get("na"),
                                   [v for v in values if v is not None]))
        elif kind == "grid":
            for i, row in enumerate(field["rows"], 1):
                picked = [v[row["id"]] for v in values if isinstance(v, dict) and row["id"] in v]
                ratings.append(_rating(section, f"{field['id']}.{row['id']}", row["code"] or str(i), row["label"],
                                       field["labels"], field.get("na"), picked))
        elif kind == "rating":
            labels = [str(n) for n in range(field["max"], 0, -1)]
            ratings.append(_rating(section, field["id"], "", field["label"], labels, False, [v for v in values if v is not None]))
        elif kind in ("yesno", "choice", "multi"):
            options = ["Yes", "No"] if kind == "yesno" else field["options"]
            count = Counter()
            for value in values:
                if kind == "yesno" and isinstance(value, dict) and value.get("value"):
                    count["Yes" if value["value"] == "yes" else "No"] += 1
                elif kind == "choice" and value:
                    count[value] += 1
                elif kind == "multi":
                    count.update(value or [])
            choices.append({"label": field["label"], "options": [{"label": o, "count": count[o]} for o in options]})
        if kind not in ("scale", "grid", "rating", "choice", "multi"):
            texts = []
            for response, value in zip(responses, values):
                text = value.get("details", "") if kind == "yesno" and isinstance(value, dict) else sc.as_text(field, value)
                if text:
                    texts.append({"text": text, "who": response.who, "target": response.target, "id": str(response.pk)})
            if texts or kind != "yesno":
                comments.append({"label": field["label"], "items": texts})

    sections = []
    for title in dict.fromkeys(r["section"] for r in ratings):
        percents = [r["percent"] for r in ratings if r["section"] == title and r["percent"] is not None]
        if percents:
            sections.append({"label": title, "percent": round(sum(percents) / len(percents)),
                             "average": round(sum(percents) / len(percents) / 20, 2)})
    scores = [r.score for r in responses if r.score is not None]
    return {"responses": len(responses), "ratings": ratings, "sections": sections, "choices": choices, "comments": comments,
            "overall": round(sum(scores) / len(scores), 2) if scores else None}


def attainment(form, summary):
    """Share of students who reached each outcome, and the level that gives. None for forms without outcomes."""
    if not hasattr(form, "target_rating"):
        return None
    rows = []
    for rating in summary["ratings"]:
        if not rating["code"] or not rating["answers"]:
            continue
        reached = sum(count for i, count in enumerate(rating["counts"]) if rating["max"] - i >= form.target_rating)
        share = round(100 * reached / rating["answers"], 1)
        rows.append({"code": rating["code"], "label": rating["label"], "average": rating["average"], "answers": rating["answers"],
                     "reached": reached, "share": share, "level": form.level(share)})
    levels = [r["level"] for r in rows]
    return {"rows": rows, "average_level": round(sum(levels) / len(levels), 2) if levels else None}
