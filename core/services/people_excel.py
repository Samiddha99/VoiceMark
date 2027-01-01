"""Excel upload, blank format and export for students and alumni."""
import re

from django.db import transaction
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from core.forms import AlumniForm, StudentForm
from core.models import User, clean_mobile
from core.services.faculty_excel import MAX_ROWS, _as_text, _hash_all, _key, put, read_rows, style_header, to_bytes

# (key, heading, required, width, note, example)
STUDENTS = [
    ("full_name", "Name", True, 28, "Full name.", "Example Student"),
    ("roll_no", "University Roll No", True, 20, "Used to sign in. Must be different for every student.", "27900123001"),
    ("default_password", "Default Password", False, 18, "At least 6 characters. If empty, the password typed on the upload page is used.", "Welcome@123"),
    ("institute", "Institute", False, 34, "Full or short name. Every row of a file is for the same institute. If empty, that institute is used.", ""),
    ("department", "Department", True, 34, "Choose from the list, or write the full or short name.", ""),
    ("programme", "Programme", True, 40, "As it should be printed on the form.", "B.Tech in Computer Science and Engineering"),
    ("batch", "Batch", True, 12, "First and last year, like 2023-27. Feedback forms are sent by batch.", "2023-27"),
    ("section", "Section", False, 10, "Optional.", "A"),
    ("email", "Email", False, 30, "Optional. Needed for email notices and password reset by email.", "student@college.edu"),
    ("contact_no", "Contact No", False, 16, "Optional.", "9876543210"),
]
ALUMNI = [
    ("full_name", "Name", True, 28, "Full name.", "Example Alumni"),
    ("email", "Email", False, 30, "Used to sign in. Give the email, the mobile number or both.", "alumni@mail.com"),
    ("contact_no", "Mobile Number", False, 17, "Used to sign in. Give the email, the mobile number or both.", "9876543210"),
    ("default_password", "Default Password", False, 18, "At least 6 characters. If empty, the password typed on the upload page is used.", "Welcome@123"),
    ("institute", "Institute", False, 34, "Full or short name. Every row of a file is for the same institute. If empty, that institute is used.", ""),
    ("department", "Department", True, 34, "Choose from the list, or write the full or short name.", ""),
    ("programme", "Programme", True, 40, "As it should be printed on the form.", "B.Tech in Computer Science and Engineering"),
    ("batch", "Session", False, 12, "Optional. First and last year, like 2018-22.", "2018-22"),
    ("passing_year", "Year of Passing", True, 13, "Four digits.", "2022"),
    ("roll_no", "University Roll No", False, 20, "Optional.", "27900118001"),
    ("present_status", "Present Status", False, 18, "Optional. Employed, Self-Employed, Higher Studies or Others.", "Employed"),
    ("employer", "Organisation or Institute", False, 30, "Optional.", "Example Ltd."),
    ("job_title", "Post or Course", False, 24, "Optional.", "Software Engineer"),
]
ALIASES = {
    "name": "full_name", "fullname": "full_name", "studentname": "full_name", "nameofalumni": "full_name", "alumniname": "full_name",
    "nameofstudent": "full_name", "nameofthestudent": "full_name",
    "universityrollno": "roll_no", "univrollno": "roll_no", "universityroll": "roll_no", "univroll": "roll_no", "rollno": "roll_no",
    "rollnumber": "roll_no", "roll": "roll_no", "universityrollnumber": "roll_no",
    "institute": "institute", "institutename": "institute", "institution": "institute", "college": "institute",
    "defaultpassword": "default_password", "password": "default_password", "department": "department", "dept": "department",
    "programme": "programme", "program": "programme", "course": "programme", "batch": "batch", "session": "batch",
    "section": "section", "sec": "section",
    "email": "email", "emailid": "email", "emailaddress": "email",
    "contactno": "contact_no", "contactnumber": "contact_no", "mobile": "contact_no", "mobileno": "contact_no", "mobilenumber": "contact_no",
    "phone": "contact_no", "phoneno": "contact_no",
    "yearofpassing": "passing_year", "passingyear": "passing_year", "passoutyear": "passing_year", "presentstatus": "present_status",
    "status": "present_status", "organisationorinstitute": "employer", "organizationorinstitute": "employer", "organisation": "employer",
    "organization": "employer", "company": "employer", "postorcourse": "job_title", "designation": "job_title", "post": "job_title",
}
KINDS = {
    "students": {"columns": STUDENTS, "form": StudentForm, "role": User.Role.STUDENT, "sheet": "Students"},
    "alumni": {"columns": ALUMNI, "form": AlumniForm, "role": User.Role.ALUMNI, "sheet": "Alumni"},
}


def build_template(kind, manager, institute):
    spec = KINDS[kind]
    columns = spec["columns"]
    keys = [c[0] for c in columns]
    departments = [d.name for d in institute.departments.all() if not manager.is_hod or d.pk == manager.department_id]
    book = Workbook()
    sheet = book.active
    sheet.title = spec["sheet"]
    for index, (key, heading, required, width, note, _) in enumerate(columns, 1):
        cell = sheet.cell(1, index, heading + (" *" if required else ""))
        cell.comment = Comment(note, "Portal", width=240, height=80)
        sheet.column_dimensions[get_column_letter(index)].width = width
        for row in range(2, 502):  # text cells keep roll numbers and phone numbers as typed
            sheet.cell(row, index).number_format = "@"
    style_header(sheet, 1, len(columns))
    sheet.row_dimensions[1].height = 34
    sheet.freeze_panes = "B2"

    lists = book.create_sheet("Lists")
    lists.append(["Departments", "Present status", "Institute"])
    style_header(lists, 1, 3)
    put(lists.cell(2, 3), institute.name)
    for i, name in enumerate(departments, 2):
        put(lists.cell(i, 1), name)
    for i, name in enumerate(User.Present.values, 2):
        lists.cell(i, 2, name)
    lists.column_dimensions["A"].width, lists.column_dimensions["B"].width, lists.column_dimensions["C"].width = 42, 20, 42

    def choose(key, column, count):
        if key in keys and count:
            rule = DataValidation(type="list", formula1=f"=Lists!${column}$2:${column}${count + 1}", allow_blank=True)
            sheet.add_data_validation(rule)
            letter = get_column_letter(keys.index(key) + 1)
            rule.add(f"{letter}2:{letter}501")
    choose("institute", "C", 1)
    choose("department", "A", len(departments))
    choose("present_status", "B", len(User.Present.values))

    guide = book.create_sheet("How to fill")
    guide.append(["Column", "Needed", "What to write", "Example"])
    style_header(guide, 1, 4)
    for key, heading, required, _, note, example in columns:
        guide.append([heading, "Yes" if required else "Optional", note, {"institute": institute.name, "department": departments[0] if departments else ""}.get(key, example)])
    for note in ("", f"Fill in the {spec['sheet']} sheet only, one person per row, starting from row 2.",
                 "Do not change the headings in row 1.", f"One file can hold up to {MAX_ROWS} people."):
        guide.append([note])
    for letter, width in zip("ABCD", (28, 11, 76, 42)):
        guide.column_dimensions[letter].width = width
    return to_bytes(book)


def _batch(text):
    """2023-2027 and 2023 - 27 both mean 2023-27."""
    match = re.fullmatch(r"\s*(\d{4})\s*[-–/]\s*(?:\d{2})?(\d{2})\s*", text)
    return f"{match[1]}-{match[2]}" if match else text


def _form_data(row, person, manager, institute, departments, fallback):
    data = {key: _as_text(value) for key, value in row.items()}
    problems = []
    written = " ".join(data.pop("institute", "").split())
    if written and written.lower() not in (institute.name.lower(), institute.short_name.lower()):
        problems.append(f"Institute: this upload is for {institute.name} only, not “{written}”.")
    name = " ".join(data.get("department", "").split())
    if not name and manager.is_hod:
        name = manager.department.name
    same = departments.get(name.lower(), [])
    department = same[0] if len(same) == 1 else None
    if len(same) > 1:
        problems.append(f"Department: “{name}” is the short name of {len(same)} departments. Write the full name.")
    elif name and department is None:
        problems.append(f"Department: “{name}” is not a department of the institute." if not manager.is_hod
                        else f"Department: you can add people of {manager.department.name} only.")
    data["department"] = department.pk if department else ""
    data["batch"] = _batch(data.get("batch", ""))
    status = {_key(v): v for v in User.Present.values}
    if data.get("present_status"):
        data["present_status"] = status.get(_key(data["present_status"]), data["present_status"])
    data["default_password"] = data.get("default_password") or fallback
    if person:  # keep what the sheet does not mention
        for key in ("email", "contact_no", "section", "batch", "roll_no", "present_status", "employer", "job_title", "programme", "passing_year"):
            if not data.get(key):
                data[key] = getattr(person, key) or ""
    return data, problems


def run_import(kind, manager, upload, update_existing=False, commit=False, fallback="", institute=None):
    """Check every row. With commit=True, also save the rows that have no problems. An administrator says for which institute."""
    institute = institute or manager.institute
    spec = KINDS[kind]
    headings = {c[0]: c[1] for c in spec["columns"]}
    own = {key for key in headings}
    rows = read_rows(upload, {k: v for k, v in ALIASES.items() if v in own}, [c[:4] for c in spec["columns"]], spec["sheet"])
    people = list(User.objects.filter(institute=institute, role=spec["role"]))
    by_roll = {p.roll_no.upper(): p for p in people if p.roll_no}
    by_email = {p.email: p for p in people if p.email}
    by_mobile = {p.contact_no: p for p in people if p.contact_no}
    departments = institute.departments_by_name()
    if manager.is_hod:
        departments = {name: [d for d in same if d.pk == manager.department_id] for name, same in departments.items()}
    seen, report, to_create, to_update = {}, [], [], []

    for number, row in rows:
        roll = _as_text(row.get("roll_no")).upper()
        email = User.objects.normalize_email(_as_text(row.get("email")))
        mobile = clean_mobile(_as_text(row.get("contact_no")))
        if kind == "students":
            person = by_roll.get(roll)
        else:
            person = (by_email.get(email) if email else None) or (by_mobile.get(mobile) if mobile else None)
        data, problems = _form_data(row, person, manager, institute, departments, fallback)
        line = {"row": number, "name": data.get("full_name", ""), "email": email or mobile, "code": roll, "department": _as_text(row.get("department"))}
        for text, value in (("University Roll No", roll), ("Email", email)) + ((("Mobile Number", mobile),) if kind == "alumni" else ()):
            if value and (text, value) in seen:
                problems.append(f"{text}: already used in row {seen[text, value]} of this file.")
            seen.setdefault((text, value), number)
        if person and manager.is_hod and person.department_id != manager.department_id:
            problems.append("This person is on record in another department.")
        if person and not update_existing and not problems:
            report.append({**line, "status": "exists", "errors": []})
            continue
        form = spec["form"](data, instance=person, manager=manager, institute=institute)
        if not form.is_valid():
            for field, messages in form.errors.items():
                heading = headings.get(field, "")
                if field == "default_password" and not data.get("default_password"):
                    messages = ["Write a password in the sheet, or one for all empty rows on this page."]
                if field == "department" and problems:
                    continue
                problems += [f"{heading}: {m}" if heading else m for m in messages]
        if problems:
            report.append({**line, "status": "error", "errors": problems})
            continue
        (to_update if person else to_create).append(form)
        report.append({**line, "status": "update" if person else "new", "errors": []})

    if commit:
        hashes = _hash_all([f.cleaned_data["default_password"] for f in to_create])
        with transaction.atomic():
            for form, password_hash in zip(to_create, hashes):
                form.save(password_hash=password_hash)
            for form in to_update:
                form.save()
    counts = {k: sum(r["status"] == k for r in report) for k in ("new", "update", "exists", "error")}
    return {"rows": report, "counts": counts, "new_departments": [], "saved": commit}


def export(kind, people):
    columns = [c for c in KINDS[kind]["columns"] if c[0] != "default_password"]
    book = Workbook()
    sheet = book.active
    sheet.title = KINDS[kind]["sheet"]
    headings = [c[1] for c in columns] + ["Account"]
    sheet.append(headings)
    style_header(sheet, 1, len(headings))
    for r, person in enumerate(people, 2):
        for c, (key, *_rest) in enumerate(columns, 1):
            value = getattr(person, key)
            value = value.name if key in ("institute", "department") and value else value
            put(sheet.cell(r, c), value)
        sheet.cell(r, len(headings), "Active" if person.is_active else "Deactivated")
    for i, column in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(i)].width = column[3]
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    return to_bytes(book)
