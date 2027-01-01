"""Bulk upload of faculty from Excel, the blank format for it, and the faculty list export."""
import datetime
import io
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation

from django.contrib.auth.hashers import make_password
from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from core.forms import FacultyForm
from core.models import User
from core.services.people_access import may_change_faculty

MAX_ROWS = 1000

# (key, heading, required, width, note)
COLUMNS = [
    ("institute", "Institute", True, 40, "Choose from the list, or write the full or short name. Its departments then appear in the next column."),
    ("department", "Department", True, 38, "Choose from the list, or write the full or short name. Any other name is added as a new department of the institute of the same row."),
    ("full_name", "Name", True, 28, "Full name with title, as it should appear on the form."),
    ("email", "Email", True, 32, "Used to sign in. Must be different for every person."),
    ("default_password", "Default Password", True, 18, "At least 6 characters. Changed by the person at first sign-in."),
    ("employee_code", "Employee Code", True, 16, "Must be different for every person of the institute."),
    ("date_of_joining", "Date of Joining", True, 17, "DD-MM-YYYY"),
    ("designation", "Designation", True, 24, "For example Lecturer, Assistant Professor."),
    ("contact_no", "Contact No", True, 17, "Digits only, for example 9876543210."),
    ("date_of_birth", "Date of Birth", True, 17, "DD-MM-YYYY"),
    ("qualification", "Highest Qualification", True, 24, "For example M.Tech, Ph.D."),
    ("previous_experience", "Previous Experience (Years)", False, 18, "Optional. Years of experience before joining."),
]
ALIASES = {
    "institute": "institute", "institutename": "institute", "institution": "institute", "college": "institute",
    "name": "full_name", "fullname": "full_name", "facultyname": "full_name", "employeename": "full_name",
    "email": "email", "emailid": "email", "emailaddress": "email",
    "defaultpassword": "default_password", "password": "default_password",
    "employeecode": "employee_code", "empcode": "employee_code", "code": "employee_code", "employeeid": "employee_code",
    "dateofjoining": "date_of_joining", "doj": "date_of_joining", "joiningdate": "date_of_joining",
    "designation": "designation", "department": "department", "dept": "department",
    "contactno": "contact_no", "contactnumber": "contact_no", "mobile": "contact_no", "mobileno": "contact_no",
    "phone": "contact_no", "phoneno": "contact_no",
    "dateofbirth": "date_of_birth", "dob": "date_of_birth", "birthdate": "date_of_birth",
    "highestqualification": "qualification", "qualification": "qualification",
    "previousexperienceyears": "previous_experience", "previousexperience": "previous_experience",
    "reviewingrole": "authority",
}
HEADINGS = {key: heading for key, heading, *_ in COLUMNS}

GREEN = "17594A"
THIN = Side(style="thin", color="C9D3CE")


class ImportProblem(Exception):
    """The file as a whole cannot be used."""


def style_header(sheet, row, count):
    for cell in sheet[row][:count]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = Border(bottom=THIN)


def put(cell, value):
    """Write text as text, so an answer that starts with '=' never runs as a formula."""
    cell.value = value
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        cell.data_type = "s"
        cell.quotePrefix = True
    return cell


def to_bytes(workbook):
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def build_template(institutes, department=None):
    """department: the only one a head of department may fill in."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Faculty"
    for index, (key, heading, required, width, note) in enumerate(COLUMNS, 1):
        letter = get_column_letter(index)
        cell = sheet.cell(1, index, heading + (" *" if required else ""))
        cell.comment = Comment(note, "Portal", width=240, height=80)
        sheet.column_dimensions[letter].width = width
        # The format is set on the whole column so typed codes, phone numbers and dates stay as typed.
        number_format = "DD-MM-YYYY" if key.startswith("date_") else "0.0" if key == "previous_experience" else "@"
        for row in range(2, 502):
            sheet.cell(row, index).number_format = number_format
    style_header(sheet, 1, len(COLUMNS))
    sheet.row_dimensions[1].height = 34
    sheet.freeze_panes = "D2"  # institute, department and name stay in view

    lists = book.create_sheet("Lists")
    lists.append(["Institutes", "Short name", "", "Institute", "Its departments"])
    style_header(lists, 1, 5)
    institutes = list(institutes)
    pairs = [(institute.name, d.name) for institute in institutes for d in institute.departments.all() if department in (None, d)]
    for i, institute in enumerate(institutes, 2):
        put(lists.cell(i, 1), institute.name)
        put(lists.cell(i, 2), institute.short_name)
    for i, (institute, department) in enumerate(pairs, 2):  # the departments of an institute stand together, see the formula below
        put(lists.cell(i, 4), institute)
        put(lists.cell(i, 5), department)
    for letter, width in zip("ABCDE", (42, 14, 4, 42, 42)):
        lists.column_dimensions[letter].width = width

    keys = [c[0] for c in COLUMNS]
    first, second = (get_column_letter(keys.index(key) + 1) for key in ("institute", "department"))
    choose = DataValidation(type="list", formula1=f"Lists!$A$2:$A${len(institutes) + 1}", allow_blank=True, showErrorMessage=True,
                            errorTitle="Institute", error="Choose an institute from the list.")
    sheet.add_data_validation(choose)
    choose.add(f"{first}2:{first}501")
    if pairs:
        span = f"Lists!$D$2:$D${len(pairs) + 1}"
        choose = DataValidation(type="list", allow_blank=True, formula1=f"OFFSET(Lists!$E$1,MATCH(${first}2,{span},0),0,COUNTIF({span},${first}2),1)")
        choose.showErrorMessage = False  # new departments are allowed
        sheet.add_data_validation(choose)
        choose.add(f"{second}2:{second}501")
    guide = book.create_sheet("How to fill")
    guide.append(["Column", "Needed", "What to write", "Example"])
    style_header(guide, 1, 4)
    example = [*(pairs[0] if pairs else (institutes[0].name, "Civil Engineering")), "Dr. A. Example", "a.example@college.edu", "Welcome@123", "FAC001", "15-07-2015", "Lecturer",
               "9876543210", "21-03-1985", "M.Tech", "3"]
    for (_, heading, required, _, note), sample in zip(COLUMNS, example):
        guide.append([heading, "Yes" if required else "Optional", note, sample])
    for note in ("", "Fill in the Faculty sheet only, one person per row, starting from row 2.",
                 "Choose the institute first. The list of departments follows it.", "One file can hold faculty of several institutes.", "Do not change the headings in row 1.", f"One file can hold up to {MAX_ROWS} people."):
        guide.append([note])
    for letter, width in zip("ABCD", (30, 11, 72, 26)):
        guide.column_dimensions[letter].width = width
    return to_bytes(book)


def _key(text):
    return re.sub(r"[^a-z]", "", str(text or "").lower())


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _as_date(value):
    """Return an ISO date, or the original text so the form can report it."""
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    text = _as_text(value)
    for pattern in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return text


def read_rows(upload, aliases=ALIASES, columns=COLUMNS, sheet_name="Faculty"):
    if not upload.name.lower().endswith(".xlsx"):
        raise ImportProblem("Upload an Excel file ending in .xlsx. Files saved as .xls or .csv must be saved as .xlsx first.")
    if upload.size > 5 * 1024 * 1024:
        raise ImportProblem("The file is larger than 5 MB.")
    try:
        book = load_workbook(upload, read_only=True, data_only=True)
    except Exception:
        raise ImportProblem("This file could not be opened as an Excel workbook. Download the format again and use that.")
    try:
        sheet = book[sheet_name] if sheet_name in book.sheetnames else book.worksheets[0]
        header, rows = None, []
        for number, cells in enumerate(sheet.iter_rows(values_only=True), 1):
            if header is None:
                found = {i: aliases[_key(c)] for i, c in enumerate(cells) if _key(c) in aliases}
                if len(set(found.values())) >= 4:
                    header = found
                    missing = [h for k, h, needed, *_ in columns if needed and k not in found.values()]
                    if missing:
                        raise ImportProblem("These columns are missing: " + ", ".join(missing) + ".")
                elif number >= 10:
                    break
                continue
            row = {key: cells[i] if i < len(cells) else None for i, key in header.items()}
            if any(_as_text(v) for v in row.values()):
                rows.append((number, row))
                if len(rows) > MAX_ROWS:
                    raise ImportProblem(f"One file can hold up to {MAX_ROWS} people. Split it into smaller files.")
    finally:
        book.close()
    if header is None:
        raise ImportProblem("The headings were not found. Download the format and fill it in without changing row 1.")
    if not rows:
        raise ImportProblem("The file has headings but no people below them.")
    return rows


def _form_data(row, person):
    data = {key: _as_text(row.get(key)) for key in HEADINGS}
    problems = []
    data["contact_no"] = re.sub(r"\.0$", "", data["contact_no"])
    data["date_of_joining"] = _as_date(row.get("date_of_joining"))
    data["date_of_birth"] = _as_date(row.get("date_of_birth"))
    data["new_department"] = data.pop("department")
    data.pop("institute")
    if isinstance(row.get("default_password"), str):
        data["default_password"] = row["default_password"].strip()
    post = _key(_as_text(row.get("authority")))
    if post and post != "none" and not (person and person.authority):
        problems.append("Reviewing Role: leave this empty. The administrator adds the Head of Institute under Institutions, and the Head of Institute adds the HoDs.")
    try:
        data["previous_experience"] = str(Decimal(data["previous_experience"] or 0).quantize(Decimal("0.1")))
    except InvalidOperation:
        pass
    data["fills_appraisal"] = "on"
    if person:  # keep what the sheet does not mention
        if _as_text(row.get("previous_experience")) == "":
            data["previous_experience"] = str(person.previous_experience)
        data["fills_appraisal"] = "on" if person.fills_appraisal else ""
    return data, problems


def _hash_all(passwords):
    # Password hashing is slow on purpose. Threads keep a large upload quick.
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(make_password, passwords))


def run_import(institutes, upload, update_existing=False, commit=False, by=None):
    """Check every row. With commit=True, also save the rows that have no problems. A row names its institute.

    by: who uploads. A head of department adds and updates the faculty of the own department only.
    """
    department_only = by.department if by and by.is_hod else None
    institutes = list(institutes)
    only = institutes[0] if len(institutes) == 1 else None
    # With a single institute there is nothing to choose, so formats without that column still work.
    rows = read_rows(upload, columns=[c for c in COLUMNS if not (only and c[0] == "institute" or department_only and c[0] == "department")])
    named = {_as_text(text).lower(): i for i in institutes for text in (i.short_name, i.name)}
    existing = {u.email: u for u in User.objects.filter(institute__in=institutes, role=User.Role.EMPLOYEE).select_related("institute")}
    by_name = {i.pk: i.departments_by_name() for i in institutes}
    known_departments = {(i.pk, name) for i in institutes for name in by_name[i.pk]}
    seen_emails, seen_codes, new_departments = {}, {}, []
    report, to_create, to_update = [], [], []

    for number, row in rows:
        email = User.objects.normalize_email(_as_text(row.get("email")))
        person = existing.get(email)
        data, problems = _form_data(row, person)
        text = " ".join(_as_text(row.get("institute")).split())
        institute = named.get(text.lower()) if text else only
        code = (institute.pk if institute else None, data["employee_code"].lower())
        line = {"row": number, "name": data["full_name"], "email": email, "code": data["employee_code"], "institute": institute.short_name if institute else text,
                "designation": data["designation"], "department": data["new_department"]}
        if email and email in seen_emails:
            problems.append(f"Email: already used in row {seen_emails[email]} of this file.")
        if code[1] and code in seen_codes:
            problems.append(f"Employee Code: already used in row {seen_codes[code]} of this file.")
        seen_emails.setdefault(email, number)
        seen_codes.setdefault(code, number)
        if institute is None:
            problems.append(f"Institute: {text} is not one of your institutes. Choose it from the list." if text else "Institute: choose an institute.")
            report.append({**line, "status": "error", "errors": problems})
            continue
        if person and person.institute_id != institute.pk:
            problems.append(f"Institute: this person is on record in {person.institute.short_name}.")
            report.append({**line, "status": "error", "errors": problems})
            continue

        data["new_department"] = " ".join(data["new_department"].split())
        same = by_name[institute.pk].get(data["new_department"].lower(), [])
        if len(same) == 1:
            data["new_department"] = line["department"] = same[0].name
        if department_only:
            own = {"", department_only.name.lower(), department_only.code.lower()}
            if data.pop("new_department").lower() not in own:
                problems.append(f"Department: you can add people of {department_only.name} only.")
            data["department"], line["department"] = department_only.pk, line["department"] or department_only.name
        if person and by and not may_change_faculty(by, person):
            problems.append("This person is on record and can be changed only by a higher office.")
            report.append({**line, "status": "error", "errors": problems})
            continue
        if person and not update_existing and not problems:
            report.append({**line, "status": "exists", "errors": []})
            continue
        form = FacultyForm(data, instance=person, institute=institute, department=department_only)
        if not form.is_valid():
            for field, messages in form.errors.items():
                heading = HEADINGS.get("department" if field == "new_department" else field, "")
                problems += [f"{heading}: {m}" if heading else m for m in messages]
        if problems:
            report.append({**line, "status": "error", "errors": problems})
            continue
        department = form.cleaned_data.get("new_department")
        if department and (institute.pk, department.lower()) not in known_departments:
            known_departments.add((institute.pk, department.lower()))
            new_departments.append(department if only else f"{department} ({institute.short_name})")
        (to_update if person else to_create).append(form)
        report.append({**line, "status": "update" if person else "new", "errors": []})

    if commit:
        hashes = _hash_all([f.cleaned_data["default_password"] for f in to_create])
        with transaction.atomic():
            for form, password_hash in zip(to_create, hashes):
                form.instance.added_by = by
                form.save(password_hash=password_hash)
            for form in to_update:
                form.save()
    counts = {k: sum(r["status"] == k for r in report) for k in ("new", "update", "exists", "error")}
    return {"rows": report, "counts": counts, "new_departments": new_departments, "saved": commit}


def export_faculty(people):
    book = Workbook()
    sheet = book.active
    sheet.title = "Faculty"
    keys = [c for c in COLUMNS if c[0] != "default_password"]
    headings = [c[1] for c in keys] + ["Head Of", "Status"]
    sheet.append(headings)
    style_header(sheet, 1, len(headings))
    for r, person in enumerate(people, 2):
        for c, (key, *_rest) in enumerate(keys, 1):
            value = getattr(person, key)
            if key == "institute":
                value = person.institute.name
            elif key == "department":
                value = person.department.name if person.department else ""
            elif key == "previous_experience":
                value = float(value)
            cell = put(sheet.cell(r, c), value)
            if key.startswith("date_"):
                cell.number_format = "DD-MM-YYYY"
        for c, value in enumerate([{"hod": "Department (HoD)", "hoi": "Institute (HoI)"}.get(person.authority, ""),
                                   "Active" if person.is_active else "Deactivated"], len(keys) + 1):
            put(sheet.cell(r, c), value)
    for i, column in enumerate(keys, 1):
        sheet.column_dimensions[get_column_letter(i)].width = column[3]
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions
    return to_bytes(book)
