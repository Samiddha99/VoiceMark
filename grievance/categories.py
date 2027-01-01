"""What a grievance can be about. Each category belongs to one level or to both. Edit this list to change the choices.

An urgent category starts with the highest priority, has the shorter time limit, and tells the next office at once.
"""
from dataclasses import dataclass

DEPARTMENT, INSTITUTE = "department", "institute"
BOTH = (DEPARTMENT, INSTITUTE)


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    levels: tuple
    urgent: bool = False


CATEGORIES = [
    Category("teaching", "Teaching and classes", (DEPARTMENT,)),
    Category("assessment", "Marks and internal assessment", (DEPARTMENT,)),
    Category("attendance", "Attendance", (DEPARTMENT,)),
    Category("laboratory", "Laboratory and equipment", (DEPARTMENT,)),
    Category("routine", "Class routine and timetable", (DEPARTMENT,)),
    Category("project", "Project, training and internship", (DEPARTMENT,)),
    Category("hostel", "Hostel and mess", (INSTITUTE,)),
    Category("facility", "Facilities (canteen, transport, drinking water, sports)", (INSTITUTE,)),
    Category("infrastructure", "Infrastructure (buildings, classrooms, washrooms, electricity)", BOTH),
    Category("library", "Library", BOTH),
    Category("it", "Internet and computers", BOTH),
    Category("examination", "Examination and results", (INSTITUTE,)),
    Category("admission", "Admission and documents", (INSTITUTE,)),
    Category("scholarship", "Fees and scholarship", (INSTITUTE,)),
    Category("service", "Salary, leave and service matters (faculty)", BOTH),
    Category("corruption", "Financial matter or corruption", BOTH),
    Category("office", "Office and administration", BOTH),
    Category("misbehaviour", "Misbehaviour", BOTH),
    Category("discrimination", "Discrimination", BOTH),
    Category("ragging", "Ragging or harassment", BOTH, True),
    Category("women", "Crime against women", BOTH, True),
    Category("minority", "Crime against a minority", BOTH, True),
    Category("safety", "Safety and security", BOTH, True),
    Category("other", "Other", BOTH),
]
BY_KEY = {c.key: c for c in CATEGORIES}
CHOICES = [(c.key, c.label) for c in CATEGORIES]

# National numbers, open day and night. Shown beside urgent categories.
HELPLINES = [("Emergency (police, fire, ambulance)", "112"), ("Women Helpline", "181"), ("National Anti-Ragging Helpline", "1800-180-5522")]


def allowed(key, level):
    return key in BY_KEY and level in BY_KEY[key].levels
