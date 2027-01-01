"""The institute's "Alumni Feedback Form", question by question."""
from core.feedback.samples import EFFECTIVE, VERY_MUCH, VERY_WELL, question, section, suggestions


def sample_schema():
    return {"sections": [
        section("curriculum", "Curriculum and Practical Exposure",
                question("relevance", "How relevant was the curriculum to industry requirements and emerging technologies?",
                         ["Very relevant", "Relevant", "Partly relevant", "Slightly relevant", "Not relevant"]),
                question("laboratory", "How effective were the laboratory work and projects?", EFFECTIVE),
                question("internship", "How effective were the internships and industrial exposure? (if applicable)", EFFECTIVE, required=False)),
        section("skills", "Engineering Knowledge and Skills",
                question("knowledge", "How well did the programme prepare you to apply engineering knowledge to professional and technical problems?", VERY_WELL),
                question("analysis", "How much did the programme develop your analytical, problem-solving and research skills?", VERY_MUCH),
                question("design", "How well did the programme prepare you to design and develop solutions to complex engineering problems?", VERY_WELL),
                question("tools", "How well did the programme prepare you to use modern engineering tools, programming languages and technologies?", VERY_WELL)),
        section("professional", "Professional Skills",
                question("teamwork", "How much did the programme develop your individual working ability, teamwork and leadership skills?", VERY_MUCH),
                question("communication", "How much did the programme develop your professional communication and interpersonal skills?", VERY_MUCH),
                question("management", "How much did the programme develop your project management, financial awareness and entrepreneurial skills?", VERY_MUCH)),
        section("ethics", "Ethics, Society and Lifelong Learning",
                question("society", "How much did the programme build your awareness of societal responsibilities, environmental sustainability and "
                                    "professional ethics?", VERY_MUCH),
                question("learning", "How well did the programme prepare you to pursue lifelong learning and adapt to technological advancements?", VERY_WELL)),
        section("career", "Career and Professional Growth",
                question("growth", "How effective was the programme in supporting your employment, higher education and professional growth?", EFFECTIVE)),
        suggestions(),
    ]}
