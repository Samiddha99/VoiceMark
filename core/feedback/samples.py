"""Pieces the sample forms of several feedback apps are made of."""

EXCELLENT_TO_POOR = ["Excellent", "Very Good", "Good", "Fair", "Poor"]
FIVE_TO_ONE = ["5", "4", "3", "2", "1"]


def section(id, title, *fields, note=""):
    return {"id": id, "title": title, "note": note, "attachments": False, "fields": list(fields)}


def grid(id, label, rows, labels, na=False, heading="Feedback Parameters", code_heading="Sl. No."):
    """rows is a list of (code, statement)."""
    return {"id": id, "type": "grid", "label": label, "help": "", "required": True, "labels": list(labels), "na": na,
            "heading": heading, "code_heading": code_heading,
            "rows": [{"id": f"r{i}", "code": code, "label": text} for i, (code, text) in enumerate(rows, 1)]}


def numbered(statements):
    return [(str(i), text) for i, text in enumerate(statements, 1)]


def suggestions():
    return section("suggestions", "Suggestions for Improvement",
                   {"id": "suggestions", "type": "longtext", "label": "Suggestions for Improvement", "help": "", "required": False})


# ---- forms with an own set of choices for each question

VERY_WELL = ["Very well", "Well", "Partly", "Not really", "Not at all"]
VERY_MUCH = ["Very much", "Quite a lot", "A little", "Not really", "Not at all"]
FULLY = ["Fully", "Mostly", "Partly", "Not really", "Not at all"]
EFFECTIVE = ["Very effective", "Effective", "Partly effective", "Slightly effective", "Not effective"]
HOW_GOOD = ["Excellent", "Very Good", "Good", "Fair", "Needs improvement"]
EASILY = ["Very easily", "Easily", "With difficulty", "Rarely available", "Not available"]


def question(id, label, choices, required=True):
    return {"id": id, "type": "scale", "label": label, "help": "", "required": required, "labels": list(choices), "na": False}
