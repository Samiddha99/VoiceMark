"""The layout of the institute's printed forms, for the apps that follow it on screen and on paper.

A.1 and A.2  details in ruled boxes, given by the app as `parts`
B            all rated questions in one table, with a line for each section
C, D, ...    everything else, such as suggestions
"""
from core import schema as sc

RATED = ("scale", "grid")
NOTE = "Please tick one option for each question. Questions marked * are compulsory."


def cell(label, value="", options=None, personal=False):
    """One labelled box. `options` is a list of choices to tick, and `value` the ticked one. `personal` is left out of anonymous answers."""
    return {"label": label, "value": "" if value is None else value, "personal": personal,
            "options": [{"text": text, "picked": text == value} for text in options or []]}


def part(title, *lines, optional=False):
    return {"title": title, "lines": lines, "optional": optional}


def lettered(parts):
    for number, each in enumerate(parts, 1):
        each["mark"] = f"A.{number}."
    return parts


def _options(field, score):
    count = len(field["labels"])
    options = [{"text": label if label == str(count - i) else f"{label} ({count - i})", "picked": score == count - i} for i, label in enumerate(field["labels"])]
    if field.get("na"):
        options.append({"text": "Not applicable", "picked": score == sc.NOT_APPLICABLE})
    return options


def questionnaire(sections):
    """(part B, the parts after it) from the sections of core.schema.readable."""
    rated, rest, number = [], [], 0
    for section in sections:
        if not any(item["type"] in RATED for item in section["items"]):
            rest.append({"mark": f"{chr(ord('C') + len(rest))}.", **section})
            continue
        questions = []
        for item in section["items"]:
            rows = item["scores"] if item["type"] == "grid" else [{"label": item["label"], "score": item["value"]}]
            for row in rows:
                number += 1
                questions.append({"number": number, "required": item["field"]["required"], "label": row["label"], "item": item,
                                  "options": _options(item["field"], row["score"]) if item["type"] in RATED else None})
        rated.append({"number": len(rated) + 1, "title": section["title"], "note": section["note"], "questions": questions})
    return rated, rest
