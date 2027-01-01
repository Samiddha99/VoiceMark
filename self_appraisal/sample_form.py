"""The institute's printed self-appraisal format and its four review stages."""


def _string(value, limit):
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) else ""


def _col(id, label, type="text", **extra):
    return {"id": id, "label": label, "type": type, **extra}


def default_schema():
    """The institute's printed self-appraisal format, section by section."""
    return {
        "sections": [
            {
                "id": "responsibilities", "title": "Present Responsibilities", "note": "", "attachments": True,
                "fields": [
                    {"id": "responsibilities", "type": "longtext", "required": True,
                     "label": "Present responsibilities",
                     "help": "Teaching, laboratory, administrative or any other duty you hold this year."},
                    {"id": "theory", "type": "table", "required": True, "label": "Theory",
                     "help": "One row for each subject.",
                     "columns": [_col("subject", "Subject"),
                                 _col("working_days", "No. of working days", "number"),
                                 _col("classes_taken", "Classes actually taken", "number")]},
                    {"id": "labs", "type": "table", "required": False, "label": "Labs / Sessionals",
                     "help": "One row for each laboratory or sessional.",
                     "columns": [_col("lab", "Laboratory / Sessional"),
                                 _col("classes_taken", "Total no. of classes taken", "number")]},
                    {"id": "tutorials", "type": "number", "required": False, "label": "Any tutorial classes taken",
                     "help": "Number of tutorial classes. Write 0 if none."},
                    {"id": "extra_classes", "type": "number", "required": False,
                     "label": "Any extra classes taken other than the scheduled classes",
                     "help": "Number of extra classes. Write 0 if none."},
                    {"id": "projects_guided", "type": "number", "required": False, "label": "No. of projects guided",
                     "help": ""},
                    {"id": "student_feedback", "type": "yesno", "required": False,
                     "label": "Any students' feedback taken", "help": "If yes, give a short summary."},
                ],
            },
            {
                "id": "achievements", "title": "Special Achievement(s)", "note": "", "attachments": True,
                "fields": [
                    {"id": "achievements", "type": "longtext", "required": False, "label": "Special achievement(s)",
                     "help": "Awards, recognitions, results or milestones of this academic year."},
                ],
            },
            {
                "id": "research", "title": "Research", "note": "", "attachments": True,
                "fields": [
                    {"id": "research_details", "type": "longtext", "required": False,
                     "label": "Details of research activities undertaken", "help": ""},
                    {"id": "sponsored_research", "type": "longtext", "required": False,
                     "label": "Sponsored research activities", "help": "Project, sponsor, amount and period."},
                ],
            },
            {
                "id": "publications", "title": "Publications", "note": "", "attachments": True,
                "fields": [
                    {"id": "journal_foreign", "type": "table", "required": False, "label": "Journal: Foreign", "help": "",
                     "columns": [_col("title", "Title of paper"), _col("journal", "Journal, volume, pages"),
                                 _col("published", "Month and year")]},
                    {"id": "journal_indian", "type": "table", "required": False, "label": "Journal: Indian", "help": "",
                     "columns": [_col("title", "Title of paper"), _col("journal", "Journal, volume, pages"),
                                 _col("published", "Month and year")]},
                    {"id": "conference", "type": "table", "required": False, "label": "Conference", "help": "",
                     "columns": [_col("title", "Title of paper"), _col("conference", "Conference and place"),
                                 _col("published", "Month and year")]},
                    {"id": "consultancy", "type": "table", "required": False, "label": "Consultancy", "help": "",
                     "columns": [_col("work", "Nature of work"), _col("client", "Client"),
                                 _col("period", "Period")]},
                ],
            },
            {
                "id": "self_review", "title": "Weaknesses and Strengths", "note": "Give three of each.",
                "attachments": False,
                "fields": [
                    {"id": "weaknesses", "type": "list", "required": True, "label": "Weaknesses (three)", "help": "",
                     "count": 3},
                    {"id": "strengths", "type": "list", "required": True, "label": "Strengths (three)", "help": "",
                     "count": 3},
                ],
            },
            {
                "id": "extra_responsibility", "title": "Extra Responsibilities", "note": "", "attachments": True,
                "fields": [
                    {"id": "extra_responsibility", "type": "yesno", "required": True,
                     "label": "Are you ready to accept extra responsibilities?",
                     "help": "If yes, say what kind of responsibility suits you."},
                ],
            },
            {
                "id": "participation", "title": "Participation in Departmental / Foundation Activities", "note": "",
                "attachments": True,
                "fields": [
                    {"id": "participation", "type": "longtext", "required": False,
                     "label": "Participation in departmental / Foundation activities", "help": ""},
                ],
            },
            {
                "id": "education", "title": "Continuing Educational Programmes", "note": "", "attachments": True,
                "fields": [
                    {"id": "short_term", "type": "table", "required": False,
                     "label": "Short-term course / Training programme / Seminars attended or organized / Conferences",
                     "help": "",
                     "columns": [_col("programme", "Programme"), _col("organiser", "Organised by"),
                                 _col("days", "Days", "number"),
                                 _col("part", "Your part", "choice", options=["Attended", "Organized"])]},
                    {"id": "long_term", "type": "longtext", "required": False,
                     "label": "Long-term course (M. Tech / Ph.D etc., progress made)", "help": ""},
                ],
            },
            {
                "id": "developmental", "title": "Details of Developmental Work", "note": "", "attachments": True,
                "fields": [
                    {"id": "developmental", "type": "longtext", "required": False,
                     "label": "Details of developmental work", "help": ""},
                ],
            },
            {
                "id": "training", "title": "Needed Self-Training", "note": "", "attachments": False,
                "fields": [
                    {"id": "training", "type": "longtext", "required": False, "label": "Needed self-training", "help": ""},
                ],
            },
            {
                "id": "ideas", "title": "Ideas for the Institute / Foundation", "note": "", "attachments": True,
                "fields": [
                    {"id": "ideas", "type": "longtext", "required": False,
                     "label": "Any effective idea(s) which you feel will help the Institute / Foundation for its "
                              "Economic / Social / Academic Development", "help": ""},
                ],
            },
            {
                "id": "quality", "title": "Quality Initiatives", "note": "", "attachments": True,
                "fields": [
                    {"id": "quality", "type": "yesno", "required": False,
                     "label": "Are you interested to take responsibility to implement 5S, Six Sigma, TQM, TPM, "
                              "Quality circle concepts in your Department / Institute?", "help": ""},
                ],
            },
        ]
    }


def default_stages():
    return [
        {"key": "hod", "label": "Recommendation of the Head of the Department / Reporting Officer",
         "short": "Head of department", "enabled": True},
        {"key": "hoi", "label": "Recommendation of the Head of the Institute", "short": "Head of Institute", "enabled": True},
        {"key": "director", "label": "Recommendation of the Director", "short": "Director", "enabled": True},
        {"key": "chairman", "label": "Chairman's decision", "short": "Chairman", "enabled": True},
    ]


def clean_stages(raw):
    """Only the wording and on/off switch of the four review stages can change."""
    by_key = {s.get("key"): s for s in raw if isinstance(s, dict)} if isinstance(raw, list) else {}
    stages = default_stages()
    for stage in stages:
        sent = by_key.get(stage["key"], {})
        stage["label"] = _string(sent.get("label"), 160) or stage["label"]
        stage["short"] = _string(sent.get("short"), 40) or stage["short"]
        stage["enabled"] = bool(sent.get("enabled", True))
    return stages
