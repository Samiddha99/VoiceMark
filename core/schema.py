"""A form as data, shared by the self-appraisal and every feedback app.

A form is {"sections": [{"id", "title", "note", "attachments", "fields": [...]}]}.
Everything that reads or writes a form or its answers goes through this module: the editor,
the page people fill in, the reports, the Excel export and the PDF.
"""
import copy
import datetime
import re
import uuid

from django.core.exceptions import ValidationError
from django.utils import timezone

FIELD_TYPES = {
    "text": "Short answer",
    "longtext": "Paragraph",
    "number": "Number",
    "date": "Date",
    "yesno": "Yes / No with details",
    "choice": "Choose one",
    "multi": "Choose several",
    "scale": "Rating with named choices",
    "grid": "Rating table",
    "rating": "Rating by number",
    "list": "Numbered points",
    "table": "Table",
}
COLUMN_TYPES = {"text": "Text", "number": "Number", "date": "Date", "choice": "Choose one"}
ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
MAX_TEXT = 10000
MAX_ROWS = 60
NOT_APPLICABLE = "na"


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


# --------------------------------------------------------------------------- a new form

def blank_schema():
    return {"sections": [{"id": new_id("s"), "title": "Section 1", "note": "", "attachments": False, "fields": [
        {"id": new_id("f"), "type": "longtext", "label": "Your answer", "help": "", "required": False}]}]}


# --------------------------------------------------------------------------- checking a form

def iter_fields(schema):
    for section in schema.get("sections", []):
        for field in section.get("fields", []):
            yield section, field


def _string(value, limit):
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) else ""


def _options(raw, where, problems):
    options = []
    for option in raw if isinstance(raw, list) else []:
        text = _string(option, 120)
        if text and text not in options:
            options.append(text)
    if len(options) < 2:
        problems.append(f"{where}: add at least two choices.")
    return options[:40]


def _labels(raw, where, problems):
    """Names of the steps of a scale, best first. The first one of five scores 5."""
    labels = [_string(v, 80) for v in raw if _string(v, 80)] if isinstance(raw, list) else []
    if not 2 <= len(labels) <= 10:
        problems.append(f"{where}: write 2 to 10 choices, best first.")
    elif len(set(labels)) != len(labels):
        problems.append(f"{where}: two choices have the same name.")
    return labels[:10]


def _int_between(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean_schema(raw):
    """Return a safe copy of a form sent by the editor, or raise ValidationError listing the problems."""
    problems, seen, sections = [], set(), []
    raw_sections = raw.get("sections") if isinstance(raw, dict) else None
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValidationError("The form needs at least one section.")

    def take_id(value, prefix, used):
        value = value if isinstance(value, str) and ID_RE.match(value) and value not in used else new_id(prefix)
        used.add(value)
        return value

    section_ids = set()
    for s_no, raw_section in enumerate(raw_sections[:40], 1):
        if not isinstance(raw_section, dict):
            continue
        title = _string(raw_section.get("title"), 160)
        if not title:
            problems.append(f"Section {s_no} needs a title.")
        section = {
            "id": take_id(raw_section.get("id"), "s", section_ids), "title": title,
            "note": _string(raw_section.get("note"), 600),
            "attachments": bool(raw_section.get("attachments")), "fields": [],
        }
        raw_fields = raw_section.get("fields")
        for raw_field in (raw_fields if isinstance(raw_fields, list) else [])[:60]:
            if not isinstance(raw_field, dict):
                continue
            kind = raw_field.get("type")
            label = _string(raw_field.get("label"), 400)
            where = f"Section {s_no}, “{label[:50] or 'question without text'}”"
            if kind not in FIELD_TYPES:
                problems.append(f"{where}: unknown answer type.")
                continue
            if not label:
                problems.append(f"Section {s_no} has a question without any text.")
            field = {
                "id": take_id(raw_field.get("id"), "f", seen), "type": kind, "label": label,
                "help": _string(raw_field.get("help"), 400), "required": bool(raw_field.get("required")),
            }
            if kind in ("choice", "multi"):
                field["options"] = _options(raw_field.get("options"), where, problems)
            elif kind == "rating":
                field["max"] = _int_between(raw_field.get("max"), 3, 10, 5)
            elif kind in ("scale", "grid"):
                field["labels"] = _labels(raw_field.get("labels"), where, problems)
                field["na"] = bool(raw_field.get("na"))
                if kind == "grid":
                    field["heading"] = _string(raw_field.get("heading"), 120) or "Feedback Parameters"
                    field["code_heading"] = _string(raw_field.get("code_heading"), 20) or "Sl. No."
                    rows, used, raw_rows = [], set(), raw_field.get("rows")
                    for raw_row in (raw_rows if isinstance(raw_rows, list) else [])[:40]:
                        if isinstance(raw_row, dict) and _string(raw_row.get("label"), 400):
                            rows.append({"id": take_id(raw_row.get("id"), "r", used), "code": _string(raw_row.get("code"), 12),
                                         "label": _string(raw_row.get("label"), 400)})
                    if not rows:
                        problems.append(f"{where}: a rating table needs at least one row.")
                    field["rows"] = rows
            elif kind == "list":
                field["count"] = _int_between(raw_field.get("count"), 1, 10, 3)
            elif kind == "table":
                columns, used = [], set()
                raw_columns = raw_field.get("columns")
                for raw_column in (raw_columns if isinstance(raw_columns, list) else [])[:8]:
                    if not isinstance(raw_column, dict):
                        continue
                    column = {
                        "id": take_id(raw_column.get("id"), "c", used),
                        "label": _string(raw_column.get("label"), 80),
                        "type": raw_column.get("type") if raw_column.get("type") in COLUMN_TYPES else "text",
                    }
                    if not column["label"]:
                        problems.append(f"{where}: every column needs a heading.")
                    if column["type"] == "choice":
                        column["options"] = _options(raw_column.get("options"), f"{where}, {column['label']}", problems)
                    columns.append(column)
                if not columns:
                    problems.append(f"{where}: a table needs at least one column.")
                field["columns"] = columns
            section["fields"].append(field)
        if not section["fields"]:
            problems.append(f"Section {s_no} has no questions. Add one or remove the section.")
        sections.append(section)
    if not sections:
        problems.append("The form needs at least one section.")
    if problems:
        raise ValidationError(problems)
    return {"sections": sections}


# --------------------------------------------------------------------------- answers

def _number(value):
    """A plain number, or None when empty. Raises ValueError for anything else."""
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError
    number = float(str(value).strip())
    if number != number or abs(number) > 1e12:
        raise ValueError
    if number < 0:
        raise ValueError
    return int(number) if number == int(number) else round(number, 3)


def _date(value):
    return datetime.date.fromisoformat(value).isoformat() if value else ""


def _text(value, limit=MAX_TEXT):
    # Null characters cannot be stored by every database.
    return value.replace("\x00", "").strip()[:limit] if isinstance(value, str) else ""


def _score(field, value):
    """A step of a scale: 1 to the number of choices, "na", or None when nothing is picked."""
    if value in (None, ""):
        return None
    if value == NOT_APPLICABLE and field.get("na"):
        return NOT_APPLICABLE
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= len(field["labels"]):
        raise ValueError
    return value


def _clean_value(field, value):
    kind = field["type"]
    if kind == "scale":
        return _score(field, value)
    if kind == "grid":
        value = value if isinstance(value, dict) else {}
        scores = {row["id"]: _score(field, value.get(row["id"])) for row in field["rows"]}
        return {key: score for key, score in scores.items() if score is not None}
    if kind == "text":
        return _text(value, 500)
    if kind == "longtext":
        return _text(value)
    if kind == "number":
        return _number(value)
    if kind == "date":
        return _date(_text(value, 10))
    if kind == "yesno":
        value = value if isinstance(value, dict) else {}
        picked = value.get("value") if value.get("value") in ("yes", "no") else ""
        return {"value": picked, "details": _text(value.get("details"))}
    if kind == "choice":
        return value if value in field["options"] else ""
    if kind == "multi":
        value = value if isinstance(value, list) else []
        return [o for o in field["options"] if o in value]
    if kind == "rating":
        number = _number(value)
        if number is not None and (not isinstance(number, int) or not 1 <= number <= field["max"]):
            raise ValueError
        return number
    if kind == "list":
        value = value if isinstance(value, list) else []
        items = [_text(v, 500) for v in value[: field["count"]]]
        return items + [""] * (field["count"] - len(items))
    if kind == "table":
        rows = []
        for raw_row in (value if isinstance(value, list) else [])[:MAX_ROWS]:
            raw_row = raw_row if isinstance(raw_row, dict) else {}
            row = {}
            for column in field["columns"]:
                cell = raw_row.get(column["id"])
                if column["type"] == "number":
                    row[column["id"]] = _number(cell)
                elif column["type"] == "date":
                    row[column["id"]] = _date(_text(cell, 10))
                elif column["type"] == "choice":
                    row[column["id"]] = cell if cell in column["options"] else ""
                else:
                    row[column["id"]] = _text(cell, 500)
            if any(v not in (None, "") for v in row.values()):
                rows.append(row)
        return rows
    return None


def is_answered(field, value):
    kind = field["type"]
    if kind == "yesno":
        return bool(isinstance(value, dict) and value.get("value"))
    if kind == "list":
        return bool(value) and any(value)
    return value not in (None, "", [], {})


BAD_VALUE = {
    "number": "Write a number, 0 or more.",
    "rating": "Choose a rating.",
    "scale": "Choose one of the options.",
    "grid": "Choose one of the options in each row.",
    "date": "Choose a valid date.",
    "table": "Check the numbers and dates in this table.",
}


def clean_answers(schema, raw):
    """Return (answers, errors). Values that cannot be read are left out and reported by question id."""
    raw = raw if isinstance(raw, dict) else {}
    answers, errors = {}, {}
    for _, field in iter_fields(schema):
        if field["id"] not in raw:
            continue
        try:
            answers[field["id"]] = _clean_value(field, raw[field["id"]])
        except (ValueError, TypeError, OverflowError):
            errors[field["id"]] = BAD_VALUE.get(field["type"], "Check this answer.")
    return answers, errors


def missing_required(schema, answers):
    """Question ids that must be answered before the form can be submitted, with the reason."""
    missing = {}
    for _, field in iter_fields(schema):
        value = answers.get(field["id"])
        if not field["required"]:
            continue
        if not is_answered(field, value):
            missing[field["id"]] = "This question must be answered."
        elif field["type"] == "list" and not all(value):
            missing[field["id"]] = f"Give all {field['count']} points."
        elif field["type"] == "grid" and len(value) < len(field["rows"]):
            left = len(field["rows"]) - len(value)
            missing[field["id"]] = f"Rate every row. {left} {'row is' if left == 1 else 'rows are'} left."
    return missing


def completion(schema, answers):
    fields = [f for _, f in iter_fields(schema)]
    if not fields:
        return 0
    return round(100 * sum(is_answered(f, answers.get(f["id"])) for f in fields) / len(fields))


# --------------------------------------------------------------------------- reading a form

def display_time(moment):
    """31 Dec 2026, 09:06 PM, in the portal's time zone."""
    return f"{timezone.localtime(moment):%d %b %Y, %I:%M %p}" if moment else ""


def display_date(value):
    try:
        return datetime.date.fromisoformat(value).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return ""


def cell_text(column, value):
    if value in (None, ""):
        return ""
    return display_date(value) if column["type"] == "date" else str(value)


def score_text(field, score):
    """How a step of a scale reads: "Very well (5)", or only "5" when the choices are plain numbers."""
    if score in (None, ""):
        return ""
    if score == NOT_APPLICABLE:
        return "Not applicable"
    label = field["labels"][len(field["labels"]) - score]
    return label if label == str(score) else f"{label} ({score})"


def plain_numbers(field):
    """True for a scale that only shows 5, 4, 3, 2, 1."""
    count = len(field["labels"])
    return not field.get("na") and field["labels"] == [str(n) for n in range(count, 0, -1)]


def as_text(field, value):
    """One plain string for an answer, for Excel and side-by-side reading."""
    if not is_answered(field, value):
        return ""
    kind = field["type"]
    if kind == "yesno":
        text = "Yes" if value["value"] == "yes" else "No"
        return f"{text}. {value['details']}" if value.get("details") else text
    if kind == "multi":
        return ", ".join(value)
    if kind == "list":
        return "\n".join(f"{i}. {v}" for i, v in enumerate(value, 1) if v)
    if kind == "date":
        return display_date(value)
    if kind == "rating":
        return f"{value} out of {field['max']}"
    if kind == "scale":
        return score_text(field, value)
    if kind == "grid":
        return "\n".join(f"{row['code'] or i}. {row['label']} {score_text(field, value[row['id']])}"
                         for i, row in enumerate(field["rows"], 1) if row["id"] in value)
    if kind == "table":
        lines = []
        for i, row in enumerate(value, 1):
            cells = [f"{c['label']}: {cell_text(c, row.get(c['id']))}" for c in field["columns"]
                     if row.get(c["id"]) not in (None, "")]
            lines.append(f"{i}. " + "; ".join(cells))
        return "\n".join(lines)
    return str(value)


def readable(schema, answers, attachments=()):
    """Sections and answers ready for the report page and the PDF."""
    files = {}
    for attachment in attachments:
        files.setdefault(attachment.section_id, []).append(attachment)
    sections, question = [], 0
    for number, section in enumerate(schema.get("sections", []), 1):
        items = []
        for field in section["fields"]:
            value = answers.get(field["id"])
            item = {"field": field, "type": field["type"], "label": field["label"],
                    "answered": is_answered(field, value), "value": value}
            if field["type"] == "table" and item["answered"]:
                item["rows"] = [[cell_text(c, row.get(c["id"])) for c in field["columns"]] for row in value]
                item["totals"] = _totals(field, value)
            elif field["type"] == "grid":
                value = value or {}
                item["scores"] = [{"code": row["code"] or str(i), "label": row["label"], "score": value.get(row["id"]),
                                   "text": score_text(field, value.get(row["id"]))} for i, row in enumerate(field["rows"], 1)]
            elif item["answered"]:
                item["text"] = as_text(field, value)
            if field["type"] == "scale":
                question += 1
                item["number"] = question
            items.append(item)
        # A single question worded like its section title is not printed twice.
        repeats = len(items) == 1 and items[0]["label"].strip().lower() == section["title"].strip().lower()
        for item in items:
            item["repeats_title"] = repeats
        sections.append({"number": number, "id": section["id"], "title": section["title"], "note": section.get("note"),
                         "allows_files": section.get("attachments"), "items": items,
                         "files": files.pop(section["id"], [])})
    leftover = [f for group in files.values() for f in group]
    if leftover and sections:  # the section was removed from the form after a file was added
        sections[-1]["files"] = sections[-1]["files"] + leftover
    return sections


def _totals(field, rows):
    if len(rows) < 2 or not any(c["type"] == "number" for c in field["columns"]):
        return None
    totals = []
    for index, column in enumerate(field["columns"]):
        if column["type"] == "number":
            totals.append(str(_tidy(sum(r.get(column["id"]) or 0 for r in rows))))
        else:
            totals.append("Total" if index == 0 else "")
    return totals


def _tidy(number):
    number = round(number, 2)
    return int(number) if number == int(number) else number


def metric_definitions(schema):
    """Every figure that can be counted or added up in a form. Keys stay the same from year to year."""
    found = []
    for section, field in iter_fields(schema):
        base = {"section": section["title"]}
        if field["type"] == "number":
            found.append({**base, "key": field["id"], "label": field["label"], "kind": "number"})
        elif field["type"] == "rating":
            found.append({**base, "key": field["id"], "label": field["label"], "kind": "rating", "max": field["max"]})
        elif field["type"] == "scale":
            found.append({**base, "key": field["id"], "label": field["label"], "kind": "rating", "max": len(field["labels"])})
        elif field["type"] == "grid":
            found += [{**base, "key": f"{field['id']}.{row['id']}", "label": row["label"], "kind": "rating",
                       "max": len(field["labels"])} for row in field["rows"]]
        elif field["type"] == "table":
            numeric = [c for c in field["columns"] if c["type"] == "number"]
            found.append({**base, "key": f"{field['id']}#", "label": f"{field['label']} (number of entries)", "kind": "count",
                          "entries_of": field["label"]})
            for column in numeric:
                found.append({**base, "key": f"{field['id']}.{column['id']}",
                              "label": f"{field['label']}: {column['label']}", "kind": "sum"})
    return found


def metric_values(schema, answers):
    """{key: number} for one submitted form. Unanswered numbers are left out, empty tables count as 0."""
    values = {}
    for _, field in iter_fields(schema):
        value = answers.get(field["id"])
        if field["type"] in ("number", "rating"):
            if value is not None:
                values[field["id"]] = value
        elif field["type"] == "scale":
            if isinstance(value, int):
                values[field["id"]] = value
        elif field["type"] == "grid":
            values.update({f"{field['id']}.{key}": score for key, score in (value or {}).items() if isinstance(score, int)})
        elif field["type"] == "table":
            rows = value or []
            values[f"{field['id']}#"] = len(rows)
            for column in field["columns"]:
                if column["type"] == "number":
                    values[f"{field['id']}.{column['id']}"] = _tidy(sum(r.get(column["id"]) or 0 for r in rows))
    return values


def copy_schema(schema):
    return copy.deepcopy(schema)
