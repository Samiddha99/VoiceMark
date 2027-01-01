"""The guided tour of the portal. Each kind of user gets own steps, in the order of the side menu (templates/base.html).

A step points at `links` of the menu or at a `target` on the page (a CSS selector), or stands in the middle of the screen.
`points` explain the single menu items. static/js/tour.js leaves out links that are not in the menu.
"""
from django.urls import reverse

from core.context_processors import feedback_menu

# What each kind of feedback is, and what the person does with it
FEEDBACK = {
    "teaching_feedback": "how a batch rates the teaching of its courses",
    "facilities_feedback": "classrooms, laboratories, library, internet and the like",
    "course_exit_feedback": "how well students reached the Course Outcomes of one course",
    "program_exit_feedback": "how well a final-year batch reached the Program Outcomes",
    "alumni_feedback": "what alumni say after they have passed out",
}
ANSWER = {
    "teaching_feedback": "rate how each of your courses was taught",
    "facilities_feedback": "rate the classrooms, laboratories, library and other facilities",
    "course_exit_feedback": "say what you learned in a course when it ends",
    "program_exit_feedback": "look back on the whole programme in your final year",
    "alumni_feedback": "tell your institute how well the programme prepared you",
}


def kind_of(user):
    """Which tour this person gets. Someone who becomes a head of department gets that tour too."""
    if user.is_admin:
        return "admin"
    if user.is_employee:
        return "hoi" if user.is_hoi else "hod" if user.is_hod else "faculty"
    return user.role


def _step(title, text, *points, target="", numbered=False):
    """points: (name, explanation, address). An address is looked up in the menu, and is a link on the last step."""
    points = [p for p in points if p]
    return {"title": title, "text": text, "target": target, "numbered": numbered, "points": [{"name": n, "text": t, "url": u} for n, t, u in points]}


def _feedback(user, words):
    return [(f.short, words[f.key], f.url) for f in feedback_menu(user)]


def steps_for(user):
    kind = kind_of(user)
    url = reverse
    place = user.belongs_to.name
    home = url("appraisal_home") if kind in ("admin", "faculty") else url("dashboard")
    students, alumni, faculty = (url("people", args=["students"]), url("people", args=["alumni"]), url("faculty"))

    steps = [_step(
        f"Welcome, {user.full_name}",
        "This short tour explains each part of the portal. Use Next and Back, or the arrow keys. If you close it with the cross, it comes again the next "
        "time a page opens. Choose “Don't show again” to stop it.")]

    steps.append(_step("Where to start", "These two are always at the top of the menu.",
        ("All options", "the seven services of the portal on one page, with the number waiting for you on each", url("home")),
        ("Dashboard", {
            "admin": "the appraisals that are running, and how many faculty have submitted",
            "hoi": "running forms, numbers of your institute, and what waits for your action",
            "hod": "running forms, numbers of your department, and what waits for your action",
            "faculty": "your appraisal form of this year, and your latest notifications",
            "student": "the forms waiting for your answer, and those you have already given",
            "alumni": "the forms waiting for your answer, and those you have already given"}[kind], home)))

    if kind != "student" and kind != "alumni":
        reach = {"admin": "You see and change those of every institute.", "hoi": "You see and change those of your institute.",
                 "hod": "You see and change those of your department.", "faculty": "You can read the lists of your department. Your HoD keeps them up to date."}[kind]
        keeps = kind != "faculty"
        steps.append(_step("People", reach,
            ("Students", "add them one by one or upload an Excel file. Feedback forms go to students by batch" if keeps else "names, roll numbers and batches", students),
            ("Alumni", "add them, or use “Mark students as alumni” when a batch has passed out" if keeps else "where they are now", alumni),
            ("Faculty", "add them singly or by Excel. Click a name to see how students rated the teaching" if keeps
             else "your colleagues and their contact details. Click your own name to see your results", faculty)))

    if kind != "alumni":
        steps.append(_step("Organisation", {
            "admin": "Set up the organisation here, from top to bottom.", "hoi": "Your institute, and the others of the organisation.",
        }.get(kind, "For reading only."),
            ("Forms to review", "self-appraisals waiting for your remark and signature", url("reviews")) if user.is_officer else None,
            ("Appraisals", "make the yearly self-appraisal form, choose the institutes, publish it, and read the reports", url("cycles")) if kind == "admin" else None,
            ("Institutions", "add each institute with its logo and its Head of Institute" if kind == "admin" else "address, contact and Head of each institute", url("institutes")),
            ("Departments", {"admin": "add departments and choose the institute of each", "hoi": "add and change the departments of your institute"}.get(
                kind, "every department with its HoD, phone and email"), url("departments")),
            ("Heads of department", "add an HoD, or choose one from the faculty. Each HoD then runs the own department", url("heads")) if kind == "hoi" else None,
            ("Institute details", "the name, logo and address shown on pages and printed forms", url("own_institute")) if kind == "hoi" else None))

    if user.is_employee:
        steps.append(_step("Self-appraisal", "Once a year, faculty report their teaching, research and other work here.",
            ("Overview", "the form that is running now", url("appraisal_home")) if kind != "faculty" else None,
            ("My appraisals", "fill in your own form. It is saved while you type, so you can stop and continue later. Download it as PDF after you submit", url("my_forms")),
            ("Forms to review", "read the forms of your faculty, write your remark, and sign or return them", url("reviews")) if user.is_reviewer else None))

    mine = ("My performance", "how students rated your teaching. Only you and the offices above you see it", url("faculty_detail", args=[user.pk])) if (
        user.is_employee and not user.is_hoi and user.department_id) else None
    if kind == "admin":
        steps.append(_step("Feedback", "Read the forms and results of every institute. The HoI and the HoDs make the forms.", *_feedback(user, FEEDBACK)))
    elif kind in ("hoi", "hod"):
        steps.append(_step("Feedback", "Open one, choose New form, check the questions, then Publish. The people asked are notified at once. Results come as charts, PDF and Excel.",
                           *_feedback(user, FEEDBACK), mine))
    elif kind == "faculty":
        steps.append(_step("Feedback results", "Results open when at least 3 students have answered. Names of students are never shown.", *_feedback(user, {
            **FEEDBACK, "teaching_feedback": "the full results of your own courses, when your HoD shares them"}), mine))
    else:
        steps.append(_step("Give feedback", "Open one to see the forms waiting for you. Where the form allows it, you can answer anonymously, and then nobody sees your name.",
                           *_feedback(user, ANSWER)))

    if kind != "alumni":
        handles = kind in ("admin", "hoi", "hod")
        steps.append(_step("Grievances", "Read each grievance, ask for details, forward it, and settle it in time. Every step is kept in its timeline." if handles else
            "Report a problem with your name or anonymously, and attach files. You get a reference number to follow it.",
            ("All grievances", "those you handle. The number shows how many wait for you", url("grievance:home")) if handles else
            ("My grievances", "submit a new one, and follow the ones you submitted", url("grievance:home")),
            ("Submitted by me", "your own grievances", url("grievance:mine")) if kind == "hod" else None,
            ("Performance", "how many were settled, and how long it took", url("grievance:performance")) if kind != "student" else None))

    if kind == "admin":
        steps.append(_step("Records", "At the end of the menu.",
            ("Organisation details", "the Director, the Chairman and other administrators", url("organisation")), ("Activity", "who changed what, and when", url("activity"))))
    else:
        steps.append(_step("Your details", "At the end of the menu.",
            ("My details", "your photo and contact details. Keep your email right, because password links go there", url("profile")),
            ("Activity", "who changed what, and when", url("feedback_activity")) if user.manages_feedback else None))

    steps.append(_step("Notifications", "The bell shows how many are new. Click it to read them, and turn on alerts there, so that your browser tells you even when the portal is closed.", target="#bell"))
    steps.append(_step("Your account", "Click your name to change your password, to sign out, or to take this tour again.", target="#account"))

    steps.append(_step("You are ready", "Good things to do first:" if kind != "alumni" else f"Thank you for staying in touch with {place}. Good things to do first:", *{
        "admin": [("Add your institutes", "with their Heads of Institute", url("institutes")), ("Add the departments", "of each institute", url("departments")),
                  ("Add the faculty", "one by one or by Excel", faculty), ("Publish the self-appraisal", "for this year", url("cycles"))],
        "hoi": [("Check your institute's details", "and its logo", url("own_institute")), ("Add the heads of department", "", url("heads")),
                ("Add students", "one by one or by Excel", students), ("Publish a feedback form", "", url("teaching_feedback:home"))],
        "hod": [("Add your faculty", "one by one or by Excel", faculty), ("Add your students", "with their batch", students),
                ("Publish a feedback form", "", url("teaching_feedback:home")), ("Complete your own details", "", url("profile"))],
        "faculty": [("Complete your details", "", url("profile")), ("Open your self-appraisal", "", url("my_forms")), ("Look at your results", "", mine[2] if mine else url("dashboard"))],
        "student": [("Answer the waiting forms", "", url("dashboard")), ("Check your details", "", url("profile"))],
        "alumni": [("Answer the alumni form", "", url("alumni_feedback:home")), ("Write where you are now", "", url("profile"))],
    }[kind], numbered=True))
    return steps
