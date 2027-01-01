"""The institute's "Student Feedback Form on Institutional Facilities", question by question."""
from core.feedback.samples import EASILY, EFFECTIVE, FULLY, HOW_GOOD, VERY_WELL, question, section, suggestions


def sample_schema():
    return {"sections": [
        section("rooms", "Classrooms and Laboratories",
                question("classrooms", "How good are the classrooms (furniture, lighting, ventilation and ICT facilities)?", HOW_GOOD),
                question("laboratories", "How well equipped and maintained are the laboratories, including technical support?", VERY_WELL)),
        section("resources", "Computing and Library Resources",
                question("computers", "How easily available are computers and software resources?", EASILY),
                question("internet", "Are the internet and Wi-Fi available when you need them?", ["Always", "Mostly", "Sometimes", "Rarely", "Not at all"]),
                question("library", "How easily available are library books, journals, digital resources and reading facilities?", EASILY)),
        section("cleanliness", "Cleanliness, Drinking Water and Food",
                question("cleaning", "How well are the campus, classrooms and washrooms cleaned and maintained?", VERY_WELL),
                question("water", "How good is the drinking water facility (availability and quality)?", HOW_GOOD),
                question("canteen", "How good are the canteen and cafeteria facilities (availability and quality)?", HOW_GOOD)),
        section("safety", "Safety and Health",
                question("security", "How effective are the campus security and fire safety arrangements?", EFFECTIVE),
                question("medical", "How effective are the medical and first-aid facilities?", EFFECTIVE)),
        section("campus", "Sports, Hostel and Transport",
                question("sports", "How adequate are the sports, recreational and extracurricular activity facilities?", FULLY),
                question("hostel", "How good are the hostel facilities (availability and quality)? (if applicable)", HOW_GOOD, required=False),
                question("transport", "How good are the transportation facilities (availability and quality)? (if applicable)", HOW_GOOD, required=False)),
        section("support", "Career Support and Accessibility",
                question("career", "How effective are the training, placement, career guidance and entrepreneurship support? (if applicable)", EFFECTIVE, required=False),
                question("accessibility", "How accessible are the campus facilities for students with disabilities? (leave it if you are not sure)", FULLY, required=False)),
        section("overall", "Overall",
                question("overall", "Overall, how good is the campus environment?", HOW_GOOD)),
        suggestions(),
    ]}
