"""The institute's "Course Exit Survey": one row for each Course Outcome."""
from core.feedback.samples import FIVE_TO_ONE, grid, section

PLACEHOLDER = "[Insert"
OUTCOMES = [
    ("CO1", "[Insert CO1 from syllabus, e.g., Explain basic principles of X]"),
    ("CO2", "[Insert CO2 from syllabus, e.g., Analyze complex problems in Y]"),
    ("CO3", "[Insert CO3 from syllabus, e.g., Design a solution for Z]"),
    ("CO4", "[Insert CO4 from syllabus, e.g., Use modern tools for A]"),
    ("CO5", "[Insert CO5 from syllabus, e.g., Evaluate the impact of B]"),
    ("CO6", "[Insert CO6 from syllabus, e.g., Apply the method C]"),
]


def sample_schema(outcomes=None):
    """outcomes: the course's own statements, in order. Without them the sample's placeholders are used."""
    rows = [(f"CO{i}", text) for i, text in enumerate(outcomes, 1)] if outcomes else OUTCOMES
    return {"sections": [
        section("survey", "Course Exit Survey",
                grid("outcomes", "After completing this course, I am able to...", rows, FIVE_TO_ONE,
                     heading="After completing this course, I am able to...", code_heading="CO #"),
                note="Rate each statement from 1 to 5. 5 is the highest."),
    ]}
