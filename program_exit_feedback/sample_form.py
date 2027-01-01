"""The institute's "Program Exit Survey": one row for each of the 11 Program Outcomes."""
from core.feedback.samples import FIVE_TO_ONE, grid, section

OUTCOMES = [
    "Engineering Knowledge: Ability to apply knowledge of mathematics, science, and engineering fundamentals to solve complex problems.",
    "Problem Analysis: Ability to identify, formulate, and analyze complex engineering problems reaching substantiated conclusions.",
    "Design/Development: Ability to design solutions for complex problems and design system components or processes that meet specified needs.",
    "Investigation: Ability to conduct investigations of complex problems, including design of experiments and interpretation of data.",
    "Modern Tool Usage: Ability to create, select, and apply appropriate techniques, resources, and modern engineering tools (software/hardware).",
    "The Engineer & Society: Analyze and evaluate societal and environmental aspects while solving complex engineering problems for its "
    "impact on sustainability.",
    "Ethics: Commitment to professional ethics, responsibilities, and norms of the engineering practice.",
    "Individual & Teamwork: Ability to function effectively as an individual and as a member or leader in diverse teams.",
    "Communication: Ability to communicate effectively on complex engineering activities with the engineering community and society at large.",
    "Project Management: Ability to demonstrate knowledge and understanding of engineering and management principles to manage projects.",
    "Life-long Learning: Recognition of the need for, and the ability to engage in, independent and life-long learning in the context of "
    "technological change.",
]


def sample_schema():
    return {"sections": [
        section("survey", "Program Exit Survey",
                grid("outcomes", "After completing the program, I am able to", [(f"PO{i}", t) for i, t in enumerate(OUTCOMES, 1)],
                     FIVE_TO_ONE, heading="After completing the program, I am able to", code_heading="PO #"),
                note="Rate each statement from 1 to 5. 5 is the highest."),
    ]}
