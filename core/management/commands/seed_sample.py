"""python manage.py seed_sample : load the organisations, institutes and people of sample-records.json. --remove takes them away again.

The file decides what is loaded, so edit it to get other records. It says who answered a form and how well;
the wording of appraisal forms and the single ratings of feedback are made up by core/sample_answers.py.
Records that are not in the file are never touched.
"""
import datetime
import json
import random
import sqlite3
import time
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from core import sample_answers
from core import schema as sc
from core.features import feedback_sites
from core.models import Department, Institute, Organization, User
from core.services.notify import record
from grievance import sample as sample_grievances
from grievance.models import File, Grievance
from self_appraisal.models import AppraisalCycle, Review, Submission
from self_appraisal.sample_form import default_schema, default_stages

SOURCE = "sample-records.json"
OFFICERS = {"administrator": User.Role.ADMIN, "director": User.Role.DIRECTOR, "chairman": User.Role.CHAIRMAN}
STAGES = ["hod", "hoi", "director", "chairman"]


def need(item, key, where):
    """A value the file must have. `where` tells the reader which entry is meant."""
    if not isinstance(item, dict) or item.get(key) in (None, "", {}):
        raise CommandError(f'{where}: "{key}" is missing.')
    return item[key]


def choice(value, allowed, where, key):
    if value not in allowed:
        raise CommandError(f'{where}: "{key}" is "{value}". Use one of: {", ".join(allowed)}.')
    return value


def day(item, key, where, required=False):
    text = need(item, key, where) if required else item.get(key)
    try:
        return datetime.date.fromisoformat(text) if text else None
    except (TypeError, ValueError):
        raise CommandError(f'{where}: "{key}" is "{text}". Write dates as 2026-12-31.') from None


class Command(BaseCommand):
    help = f"Load the made-up records of {SOURCE} for testing, or take them away with --remove."

    def add_arguments(self, parser):
        parser.add_argument("--remove", action="store_true", help="Take the records of the file away again.")
        parser.add_argument("--file", default="", help=f"Another file in the same form. Default: {SOURCE} beside manage.py.")

    def say(self, text):
        self.stdout.write(f"  {text}")
        self.stdout.flush()

    def handle(self, *args, remove=False, file="", **options):
        started = time.monotonic()
        self.source = Path(file).resolve() if file else settings.BASE_DIR / SOURCE
        self.data = self.read()
        if remove:
            self.remove()
        else:
            self.load()
        self.stdout.write(self.style.SUCCESS(f"Finished in {time.monotonic() - started:.0f} seconds."))

    def read(self):
        try:
            data = json.loads(self.source.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            raise CommandError(f"{self.source} is not there.") from None
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise CommandError(f"{self.source.name} is not valid JSON. {error}") from None
        if not isinstance(data, dict) or not isinstance(data.get("organisations"), list) or not data["organisations"]:
            raise CommandError(f'{self.source.name} has no "organisations" list.')
        return data

    def loaded(self):
        """The organisations that came from the file: the same name, with the administrator given there."""
        found = []
        for item in self.data["organisations"]:
            name = need(item, "name", "An organisation")
            login = need(need(item, "administrator", name), "login", f"{name}, administrator")
            found += Organization.objects.filter(name=name, users__email=User.objects.normalize_email(login)).values_list("pk", flat=True)
        return Organization.objects.filter(pk__in=found)

    # ------------------------------------------------------------------ taking the records away
    def remove(self):
        found = self.loaded()
        if not found.exists():
            raise CommandError(f"None of the organisations of {self.source.name} is on this portal.")
        files = [(f.file.storage, f.file.name) for f in File.objects.filter(grievance__institute__organization__in=found)]
        files += [(o.logo.storage, o.logo.name) for o in [*found, *Institute.objects.filter(organization__in=found)] if o.logo]
        with transaction.atomic():
            Grievance.objects.filter(institute__organization__in=found).delete()
            for site in feedback_sites():
                site.Response.objects.filter(form__institute__organization__in=found).delete()
                site.Participation.objects.filter(form__institute__organization__in=found).delete()
                site.Form.objects.filter(institute__organization__in=found).delete()
            Review.objects.filter(submission__cycle__organization__in=found).delete()
            Submission.objects.filter(cycle__organization__in=found).delete()
            AppraisalCycle.objects.filter(organization__in=found).delete()
            User.objects.filter(organization__in=found).delete()
            for group in found:
                self.say(f"Removed {group.name}")
            found.delete()
        for storage, name in files:
            storage.delete(name)
        if connection.vendor == "sqlite" and not connection.in_atomic_block:
            with connection.cursor() as cursor:
                cursor.execute("VACUUM")  # give the space on the disk back

    # ------------------------------------------------------------------ loading the records
    def load(self):
        names = [need(o, "name", "An organisation") for o in self.data["organisations"]]
        if there := Organization.objects.filter(name__in=names).values_list("name", flat=True):
            raise CommandError(f"Already on this portal: {', '.join(there)}. Run seed_sample --remove first to load the file again.")
        self.rnd, self.today, self.hashes, self.counts, self.files = random.Random(2026), timezone.localdate(), {}, Counter(), []
        self.sites = {s.key: s for s in feedback_sites()}
        self.common = str(self.data.get("sign_in", {}).get("password_of_every_account") or "Demo@12345")
        self.check_logins()
        self.backup()
        try:
            with transaction.atomic():
                for item in self.data["organisations"]:
                    self.organisation(item)
        except BaseException as error:
            for storage, name in self.files:  # the database goes back by itself, the picture files do not
                storage.delete(name)
            if isinstance(error, IntegrityError):
                raise CommandError(f"Nothing was loaded, because something in the file is there twice or already on the portal. {error}") from error
            raise
        self.say(", ".join(f"{count} {what}" for what, count in self.counts.items()))
        self.say(f"Everyone's login is in {self.source.name}. The password is {self.common}")

    def check_logins(self):
        """Every email may exist once on the whole portal, so say which one is in the way before anything is saved."""
        emails = []

        def walk(item):
            if isinstance(item, dict):
                if "name" in item and (email := item.get("login") or ("mobile" in item and item.get("email"))):
                    emails.append(User.objects.normalize_email(email))
                for value in item.values():
                    walk(value)
            elif isinstance(item, list):
                for value in item:
                    walk(value)

        walk(self.data["organisations"])
        twice = [email for email, count in Counter(emails).items() if count > 1]
        if twice:
            raise CommandError(f"These logins are in {self.source.name} more than once: {', '.join(twice[:5])}")
        emails = set(emails)
        used = [email for email in User.objects.exclude(email=None).values_list("email", flat=True) if email in emails]
        if used:
            raise CommandError(f"These logins already belong to someone on this portal: {', '.join(used[:5])}")

    def backup(self):
        """Keep a copy of the database as it was before. The portal may be running, so copy through SQLite."""
        name = str(connection.settings_dict["NAME"])
        if connection.vendor != "sqlite" or name == ":memory:" or "mode=memory" in name:
            return
        target = settings.BASE_DIR / f"db-backup-{timezone.localtime():%Y-%m-%d-%H%M}-before-sample.sqlite3"
        connection.ensure_connection()
        copy = sqlite3.connect(target)
        with copy:
            connection.connection.backup(copy)
        copy.close()
        self.say(f"Kept a copy of the database as {target.name}")

    # ---- people and places
    def password(self, item):
        text = str(item.get("password") or self.common)
        if text not in self.hashes:
            self.hashes[text] = make_password(text)
        return self.hashes[text]

    def place(self, target, item, where):
        """The name, address and logo of an organisation or an institute."""
        for name in ("name", "address", "city", "state", "pincode", "phone"):
            setattr(target, name, str(need(item, name, where)))
        target.email = item.get("email", "")
        target.website = item.get("website", "")
        if item.get("logo"):
            picture = self.source.parent / item["logo"]
            if not picture.is_file():
                raise CommandError(f'{where}: the logo "{item["logo"]}" is not there.')
            target.logo.save(picture.name, ContentFile(picture.read_bytes()), save=False)
            self.files.append((target.logo.storage, target.logo.name))
        target.save()

    def officer(self, group, item, key, where):
        person = need(item, key, where)
        where = f"{where}, {key}"
        return User.objects.create(
            organization=group, role=OFFICERS[key], full_name=need(person, "name", where), email=User.objects.normalize_email(need(person, "login", where)),
            password=self.password(person), designation=person.get("designation", key.title()), contact_no=str(person.get("contact_no", "")), fills_appraisal=False)

    def member(self, institute, department, item, authority, where):
        name = need(item, "name", where)
        where = f"{where}, {name}"
        try:
            before = Decimal(str(item.get("previous_experience_years") or 0))
        except InvalidOperation:
            raise CommandError(f'{where}: "previous_experience_years" is not a number.') from None
        return User(
            organization=institute.organization, institute=institute, department=department, full_name=name, authority=authority, password=self.password(item),
            email=User.objects.normalize_email(need(item, "login", where)), employee_code=str(item.get("employee_code", "")), designation=item.get("designation", ""),
            contact_no=str(item.get("contact_no", "")), qualification=item.get("qualification", ""), date_of_joining=day(item, "date_of_joining", where),
            date_of_birth=day(item, "date_of_birth", where), previous_experience=before, fills_appraisal=item.get("fills_appraisal", authority != "hoi"),
            is_active=item.get("account", "active") == "active")

    def pupil(self, institute, department, item, role, head, where):
        name = need(item, "name", where)
        where = f"{where}, {name}"
        person = User(
            organization=institute.organization, institute=institute, department=department, role=role, full_name=name, password=self.password(item), added_by=head,
            email=User.objects.normalize_email(item["email"]) if item.get("email") else None, contact_no=str(item.get("mobile") or item.get("contact_no") or ""),
            programme=item.get("programme", ""), batch=item.get("batch", ""), date_of_birth=day(item, "date_of_birth", where), fills_appraisal=False,
            is_active=item.get("account", "active") == "active")
        if role == User.Role.STUDENT:
            person.roll_no, person.section = str(need(item, "roll_no", where)), item.get("section", "")
        else:
            person.passing_year, person.present_status = item.get("passing_year"), item.get("present_status", "")
            person.employer, person.job_title = item.get("employer", ""), item.get("job_title", "")
            if not (person.email or person.contact_no):
                raise CommandError(f'{where}: give an "email" or a "mobile", which alumni sign in with.')
        return person

    # ---- one organisation with everything in it
    def organisation(self, item):
        name = item["name"]
        self.say(name)
        group = Organization()
        self.place(group, item, name)
        officers = {key: self.officer(group, item, key, name) for key in OFFICERS}
        record(officers["administrator"], f"Registered {name}", "building-columns")
        self.counts["organisations"] += 1
        faculty = []  # (member, entry in the file, subjects, laboratories)
        for entry in item.get("institutes", []):
            faculty += self.institute(group, entry, name)
        self.appraisals(group, item, officers, faculty, name)

    def institute(self, group, item, where):
        where = f"{where}, {need(item, 'name', f'{where}, an institute')}"
        institute = Institute(organization=group, short_name=item.get("short_name", ""), kind=choice(item.get("type", "other"), Institute.Kind.values, where, "type"),
                              affiliation=item.get("affiliation", ""))
        if institute.short_name and Institute.objects.filter(short_name__iexact=institute.short_name).exists():
            raise CommandError(f'{where}: the short name "{institute.short_name}" is already used by another institute.')
        self.place(institute, item, where)
        head = need(item, "head_of_institute", where)
        hoi = self.member(institute, None, head, "hoi", f"{where}, Head of Institute")
        hoi.save()
        self.counts["institutes"] += 1
        self.counts["faculty"] += 1
        faculty, departments, heads, pupils = [(hoi, head, [], [])], {}, {}, Counter()
        for entry in item.get("departments", []):
            title = need(entry, "name", f"{where}, a department")
            here = f"{where}, {title}"
            department = departments[title] = Department.objects.create(institute=institute, name=title, code=entry.get("short_name", ""))
            subjects, labs, staff = entry.get("subjects", []), entry.get("laboratories", []), []
            if entry.get("head_of_department"):
                staff.append((self.member(institute, department, entry["head_of_department"], "hod", here), entry["head_of_department"], subjects, labs))
            staff += [(self.member(institute, department, person, "", here), person, subjects, labs) for person in entry.get("faculty", [])]
            User.objects.bulk_create([row[0] for row in staff], batch_size=300)
            known = {u.email: u for u in User.objects.filter(institute=institute, department=department, role=User.Role.EMPLOYEE)}
            staff = [(known[member.email], *rest) for member, *rest in staff]
            head = heads[title] = next((row[0] for row in staff if row[0].is_hod), hoi)
            people = [self.pupil(institute, department, p, User.Role.STUDENT, head, here) for p in entry.get("students", [])]
            people += [self.pupil(institute, department, p, User.Role.ALUMNI, head, here) for p in entry.get("alumni", [])]
            User.objects.bulk_create(people, batch_size=300)
            faculty += staff
            self.counts["departments"] += 1
            self.counts["faculty"] += len(staff)
            for role, word in ((User.Role.STUDENT, "students"), (User.Role.ALUMNI, "alumni")):
                pupils[word] += sum(p.role == role for p in people)
        self.counts.update(pupils)
        by_login = {row[0].email: row[0] for row in faculty}
        answers = sum(self.feedback(institute, entry, departments, heads, hoi, by_login, where) for entry in item.get("feedback_forms", []))
        self.counts["feedback responses"] += answers
        sample_grievances.load(self.rnd, institute, item.get("grievances", []), departments, where, self.today)
        self.counts["grievances"] += len(item.get("grievances", []))
        self.say(f"    {institute.short_name}: {len(departments)} departments, {len(faculty)} faculty, {pupils['students']} students, {pupils['alumni']} alumni, {answers} feedback responses")
        return faculty

    # ---- feedback
    def feedback(self, institute, item, departments, heads, hoi, by_login, where):
        where = f"{where}, a feedback form"
        site = self.sites[choice(need(item, "module", where), list(self.sites), where, "module")]
        where = f"{where} ({site.feature.short})"
        title = item.get("department")
        if title and title not in departments:
            raise CommandError(f'{where}: the institute has no department "{title}".')
        fields = {f.name for f in site.Form._meta.get_fields()}

        def teacher(course):
            login = User.objects.normalize_email(need(course, "faculty", f"{where}, a course"))
            if login not in by_login:
                raise CommandError(f'{where}: "{login}" is not on the faculty of this institute.')
            return by_login[login]

        courses, maker = item.get("courses", []), heads[title] if title else hoi
        extra = {name: item[name] for name in ("semester", "term", "batch", "section", "passed_from", "passed_to") if item.get(name) and name in fields}
        if getattr(site.Form, "needs_batch", False):
            need(item, "batch", where)
        if "course_name" in fields:
            if not courses:
                raise CommandError(f'{where}: "courses" needs one course.')
            extra |= {"course_name": need(courses[0], "name", where), "course_code": courses[0].get("code", ""), "faculty": teacher(courses[0])}
        if "share_with_faculty" in fields:
            extra["share_with_faculty"] = item.get("share_with_faculty", True)
        status = choice(item.get("status", "published"), site.Form.Status.values, where, "status")
        published = min(timezone.now(), timezone.make_aware(datetime.datetime.combine(day(item, "opens_on", where, True), datetime.time(9))))
        sample = type(site).sample(sample_answers.OUTCOMES) if site.key == "course_exit_feedback" else type(site).sample()
        form = site.Form.objects.create(
            institute=institute, department=departments.get(title), title=item.get("title") or site.default_title, academic_year=need(item, "academic_year", where),
            programme=item.get("programme", ""), opens_on=day(item, "opens_on", where, True), closes_on=day(item, "last_date", where, True), status=status, schema=sample,
            allow_anonymous=item.get("allow_anonymous", site.anonymous_by_default), action_taken=item.get("action_taken", ""), share_action=bool(item.get("action_taken")),
            created_by=maker, updated_by=maker, published_at=None if status == "draft" else published, **extra)
        if site.key == "teaching_feedback":
            table = site.models.TaughtCourse
            table.objects.bulk_create([table(form=form, name=need(c, "name", where), code=c.get("code", ""), faculty=teacher(c), optional=c.get("optional", False)) for c in courses])
        self.counts["feedback forms"] += 1
        if status == "draft" or not item.get("answered"):
            return 0
        return sample_answers.respond(self.rnd, site, site.Form.objects.get(pk=form.pk), int(item["answered"]), float(item.get("average_out_of_5") or 3.5))

    # ---- self-appraisal
    def appraisals(self, group, item, officers, faculty, where):
        schema, cycles, forms, reviews = default_schema(), {}, [], []
        institutes = {i.short_name: i for i in group.institutes.all()}
        for entry in item.get("self_appraisal_years", []):
            year = need(entry, "year", f"{where}, a self-appraisal year")
            here = f"{where}, self-appraisal {year}"
            cycle = AppraisalCycle.objects.create(
                organization=group, academic_year=year, opens_on=day(entry, "opens_on", here, True), closes_on=day(entry, "last_date", here, True),
                status=choice(entry.get("status", "published"), AppraisalCycle.Status.values, here, "status"), schema=schema, stages=default_stages(), share_remarks=True,
                created_by=officers["administrator"], published_at=timezone.now(), instructions="Fill in every section that applies to you. Attach certificates as extra sheets.")
            chosen = [institutes[choice(name, list(institutes), here, "institutes")] for name in entry.get("institutes") or institutes]
            cycle.institutes.set(chosen)
            for institute in chosen:
                if (year, institute.pk) in cycles:
                    raise CommandError(f"{here}: {institute.short_name} has two appraisals for this year.")
                cycles[year, institute.pk] = cycle
        signers = {"director": officers["director"], "chairman": officers["chairman"]}
        for member, person, subjects, labs in faculty:
            for entry in person.get("self_appraisals", []):
                here = f"{where}, {member.full_name}, self-appraisal"
                year = need(entry, "year", here)
                cycle = cycles.get((year, member.institute_id))
                if cycle is None:
                    raise CommandError(f'{here}: {year} is not in "self_appraisal_years" of the organisation for this institute.')
                form, signed = self.submission(cycle, member, entry, subjects, labs, f"{here} {year}")
                forms.append(form)
                for step, (stage, name) in enumerate(signed.items(), 1):
                    reviews.append(((form.cycle_id, member.pk), Review(
                        stage=choice(stage, STAGES, here, "signed_by"), remark=self.rnd.choice(sample_answers.REMARKS[stage]), signed_name=name, revision=1,
                        signed_on=min(timezone.localtime(form.saved_at).date() + datetime.timedelta(days=step), self.today), recorded_by=signers.get(stage))))
        Submission.objects.bulk_create(forms, batch_size=100)
        numbers = {(cycle, user): pk for pk, cycle, user in Submission.objects.filter(cycle__organization=group).values_list("pk", "cycle_id", "user_id")}
        for key, review in reviews:
            review.submission_id = numbers[key]
        Review.objects.bulk_create([review for _, review in reviews], batch_size=300)
        self.counts["self-appraisal forms"] += len(forms)

    def submission(self, cycle, member, entry, subjects, labs, where):
        state = choice(need(entry, "status", where), Submission.Status.values, where, "status")
        answers = sample_answers.appraisal(self.rnd, subjects, labs, int(cycle.academic_year[:4]))
        if state == "draft":
            answers = dict(list(answers.items())[: self.rnd.randint(3, 9)])
        sent = min(day(entry, "submitted_on", where) or cycle.opens_on, self.today)
        moment = min(timezone.now(), timezone.make_aware(datetime.datetime.combine(sent, datetime.time(self.rnd.randint(9, 17), self.rnd.randint(0, 59)))))
        form = Submission(cycle=cycle, user=member, status=state, answers=answers, completion=sc.completion(cycle.schema, answers), saved_at=moment)
        signed = entry.get("signed_by") or {}
        if state != "draft":
            form.schema_snapshot, form.profile_snapshot, form.revision, form.submitted_at = cycle.schema, member.profile_snapshot(), 1, moment
        if state == "returned":
            form.returned_at, form.return_reason = moment, entry.get("return_reason") or "Please check the form again."
        if state == "completed":
            form.completed_at = min(moment + datetime.timedelta(days=len(signed)), timezone.now())
        return form, signed
