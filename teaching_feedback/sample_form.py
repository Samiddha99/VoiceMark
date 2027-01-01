"""The institute's "Student Feedback Form on Teaching", question by question."""


def _question(id, label, choices, required=True, help=""):
    return {"id": id, "type": "scale", "label": label, "help": help, "required": required, "labels": choices, "na": False}


VERY_WELL = ["Very well", "Well", "Partly", "Not really", "Not at all"]
FULLY = ["Fully", "Mostly", "Partly", "Not really", "Not at all"]
VERY_MUCH = ["Very much", "Quite a lot", "A little", "Not really", "Not at all"]
LAB = "Leave it empty if the course has no laboratory."

SECTIONS = [
    ("knowledge", "Subject Knowledge and Content", [
        _question("command", "How strong was the teacher’s command of the subject?",
                  ["Excellent", "Very Good", "Good", "Fair", "Needs improvement"]),
        _question("prepared", "How well prepared was the teacher for class?", VERY_WELL),
        _question("depth", "How deeply were the concepts covered?",
                  ["Very deep", "Deep enough", "Moderate or Intermediate", "Fairly basic", "Too shallow"]),
        _question("examples", "How well were the concepts linked to real-world examples?",
                  ["Very well", "Well", "Occasionally", "Not really", "Not at all"]),
        _question("outcomes", "How clearly were the Course Outcomes (COs) explained and followed in teaching?",
                  ["Very clearly", "Clearly", "Partly", "Not really", "Not at all"]),
    ]),
    ("delivery", "Teaching and Delivery", [
        _question("explanation", "How easy was the explanation to follow?",
                  ["Very easy", "Easy", "Somewhat hard", "Hard", "Too Hard"]),
        _question("board", "Was the writing and drawing on the board clear?",
                  ["Very clear", "Clear", "Partly clear", "Hard to read", "Not readable"], required=False,
                  help="Leave it empty if the board was not used."),
        _question("ict", "How well were ICT tools and innovative teaching methods used?", VERY_WELL),
        _question("encouraged", "How much were you encouraged to take part in class and learn independently?", VERY_MUCH),
    ]),
    ("communication", "Communication", [
        _question("audible", "Was the teacher clearly audible from your seat?",
                  ["Always", "Mostly", "Sometimes", "Rarely", "Not at all"]),
        _question("pace", "How was the speaking pace?",
                  ["Just right", "Too slow", "A little slow", "A little fast", "Too fast"]),
        _question("english", "How much of the class was delivered in English?",
                  ["Entirely in English", "Mostly in English", "An equal mix of English and another language",
                   "Mostly in another language", "Totally in another language"]),
    ]),
    ("punctuality", "Punctuality and Syllabus Coverage", [
        _question("on_time", "Did the teacher start the class on time?",
                  ["Always", "Usually", "Sometimes", "Rarely", "Not at all"]),
        _question("syllabus", "Were classes held regularly and the syllabus completed on time?", FULLY),
    ]),
    ("support", "Student Support and Assessment", [
        _question("answered", "How well were students’ questions answered?", VERY_WELL),
        _question("guidance", "How well did the teacher guide you?", VERY_WELL),
        _question("resources", "How easily available were learning resources, study materials and laboratory manuals?",
                  ["Very easily", "Easily", "With difficulty", "Rarely available", "Not available"]),
        _question("assessment", "How relevant, fair and transparent were the assessment of assignments, examinations "
                                "and continuous evaluation exams?", FULLY),
    ]),
    ("laboratory", "Laboratory and Practical Learning", [
        _question("lab_guidance", "How effective were the laboratory instruction, demonstrations and faculty guidance?",
                  ["Very effective", "Effective", "Partly effective", "Sometimes effective", "Not at all"], False, LAB),
        _question("lab_facilities", "How good were the laboratory facilities (hardware, software, maintenance and "
                                    "technical support)?", ["Excellent", "Good", "Fair", "Needs improvement", "Not at all"], False, LAB),
        _question("hands_on", "How much did hands-on work develop your programming, analytical and problem-solving skills?",
                  VERY_MUCH, False, LAB),
    ]),
    ("overall", "Overall", [
        _question("overall", "Overall, how effective was the teaching–learning process in achieving the intended learning "
                             "outcomes?", ["Very effective", "Effective", "Partly effective", "Little effective", "Not effective"], False),
    ]),
]


def sample_schema():
    sections = [{"id": id, "title": title, "note": "", "attachments": False, "fields": fields} for id, title, fields in SECTIONS]
    sections.append({"id": "suggestions", "title": "Suggestions for Improvement", "note": "", "attachments": False, "fields": [
        {"id": "suggestions", "type": "longtext", "label": "Suggestions for Improvement", "help": "", "required": False}]})
    return {"sections": sections}
