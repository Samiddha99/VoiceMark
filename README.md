# VoiceMark: feedback and appraisal portal

The name joins *voice*, the opinion of students, alumni and faculty, and *mark*, the assessment. The name and tagline are `PLATFORM_NAME` and `PLATFORM_TAGLINE` in `config/settings.py`, and the logo is `static/img/logo.svg` with `logo-on-dark.svg`.

Seven modules, each a separate Django app, on one home page:

| App | Address | Who fills it in | Who handles it |
| --- | --- | --- | --- |
| `self_appraisal` | `/self-appraisal/` | Faculty | Administrator |
| `teaching_feedback` | `/teaching-feedback/` | Students, once for each course | Head of Institute and HoD |
| `facilities_feedback` | `/facilities-feedback/` | Students | Head of Institute and HoD |
| `course_exit_feedback` | `/course-exit/` | Students finishing a course | Head of Institute and HoD |
| `program_exit_feedback` | `/program-exit/` | Final-year batch | Head of Institute and HoD |
| `alumni_feedback` | `/alumni-feedback/` | Alumni | Head of Institute and HoD |
| `grievance` | `/grievance/` | Students and faculty | HoD, Head of Institute, Director, Chairman, Administrator |

`core` holds what they share: accounts, departments, students, alumni, the form editor and the PDF style.

Django 5.2, Bootstrap 5.3, Font Awesome 7 and Chart.js 4. The front-end libraries and fonts are inside the project, so pages work without internet.

## Start it on Windows

1. Install Python 3.10 or newer and tick **Add to PATH**.
2. Open a terminal in this folder. The first time, set the portal up:

       python -m venv venv
       venv\Scripts\activate
       pip install -r requirements.txt

3. Start it. After an update, run `migrate` again; it changes nothing when the database is already up to date.

       venv\Scripts\activate
       python manage.py migrate
       python manage.py runserver

4. Open http://127.0.0.1:8000. Choose **Sign in**, then **Administrator**, then **Register your organisation** to create the organisation and the account of its administrator.

## Sample records for testing

    python manage.py seed_sample
    python manage.py seed_sample --remove

The first command loads `sample-records.json`: 3 organisations, 12 institutes, 72 departments, 732 faculty, 8,100 students and 2,880 alumni, with self-appraisal and feedback forms. The logos are in `sample-logos`. A copy of the database is kept first. The second command takes the records of the file away again; others are not touched. Do not load the sample into a portal that real people use.

The file decides what is loaded. To change the sample, remove it, edit the file and load it again. Every login must be different. Everyone gets the password at the top of the file, unless a person has a `"password"` of their own. The file says who signed an appraisal form, how many people answered a feedback form and the average rating; the wording and the single ratings are made up while loading. `totals` is only for reading. Use `--file other.json` for another file in the same form, with logo paths relative to that file.

## Who does what

| Person | Can do |
| --- | --- |
| Administrator | Registers the organisation with its Director and Chairman. Adds, edits and removes institutes with their Heads of Institute. Adds faculty one by one or by Excel, edits and publishes the yearly form, sends reminders, follows progress, reads reports, exports PDF and Excel, enters remarks received on paper, returns or completes forms. Reads all five kinds of feedback of every institute, without changing anything |
| Faculty | Sees own details, the own teaching performance, and every course exit and program exit result of the institute. Fills in the form (saved while typing), adds extra sheets, submits, reads and prints past forms |
| Head of department (HoD) | The same, and signs self-appraisals of their department. Makes and publishes feedback forms, adds students and alumni, and reads responses, all for their department |
| Head of Institute (HoI) | Adds the HoDs and departments. Signs the self-appraisals of the institute. Handles its feedback, students and alumni |
| Director, Chairman | Use the same portal as the administrator, including the feedback of every institute (read only), and sign the self-appraisals of every institute |
| Student | Signs in with university roll number, gives feedback, sees past responses |
| Alumni | Signs in with email or mobile number, gives feedback, sees past responses |

## Organisation, institutes and departments

| Level | People | Added by |
| --- | --- | --- |
| Organisation | Administrator, Director, Chairman | The administrator, while registering. Changed later under **Organisation** |
| Institute | Head of Institute (HoI) | The administrator, under **Institutions** |
| Department | Head of department (HoD) | The Head of Institute, under **Heads of department** |

1. The administrator registers the organisation from **Sign in**, **Administrator**, **Register your organisation**, with the details of the Director and the Chairman.
2. The administrator opens **Institutions** and adds each institute: logo, name, short name, affiliation, contact details, and the name, login and contact of its Head of Institute.
3. The Head of Institute opens **Heads of department**, chooses **Add HoD**, and gives the name, email, department and a first password. Someone already on the faculty list can be chosen instead. Each department has one active HoD.
4. Under **Departments**, the administrator can also add departments and assign each to an institute. There must be an institute first. The Head of Institute does the same for the own institute, there or while adding an HoD.

Faculty, HoD and students only read **Institutions** and **Departments** in the menu under Organisation, with the contact number and email of each HoD. The Head of Institute reads the other institutes there.
5. The HoD signs in under **Faculty** with that email, chooses an own password, and can then add students and alumni and publish feedback forms.

**Remove** deletes an institute that is still empty. An institute with faculty, students or forms is hidden instead: its records are kept, its people cannot sign in, and **Bring back** restores it.

When someone new takes over as Director, Chairman or Head of Institute, open the same page, enter the new person and tick **This is a different person**. The earlier person keeps the forms they signed.

HoI and HoD work on the same records of their institute. The HoI can see, edit and remove forms, students and alumni added by any HoD, and an HoD can do the same with those of their department added by the HoI. **Activity** shows who changed what. A form for all departments belongs to the HoI: an HoD can read it, with the responses of their own department.

## Adding faculty

Choose the institute first; the department list then shows only its departments. The Excel format works the same way: **Institute** and **Department** are its first two columns, both with a list to choose from. One file can hold faculty of several institutes. An organisation with a single institute can also upload a file without the Institute column.

## Whom an appraisal goes to

**New appraisal** asks for the institutes first. Only the faculty of the chosen institutes get the form, are notified and are counted. Institutes can share one appraisal, or each have their own in the same year with other dates or questions; an institute has one for each academic year. More institutes can be added later under **Manage**, **Institutes, dates and settings**, and their faculty are then notified. An institute whose faculty have started the form cannot be taken off.

## Grievance Redressal System

Students and faculty submit a grievance with their name or anonymously. It has a level, a category that belongs to the level, a subject, a description, and if wanted the date, the place, the faculty concerned, and up to 5 files (documents, pictures, audio, video).

| | Departmental | Institutional |
| --- | --- | --- |
| Head of department | Sees and handles those of the department, can forward to the HoI | Only when forwarded to them |
| Head of Institute | Sees and handles all, forwarded or not | Sees and handles all |
| Administrator, Director, Chairman | See and handle all of the organisation, forwarded or not | The same |
| Faculty concerned | Reference ID, category, status and timeline | The same |

- Every change of status and every forwarding needs a remark. The writer decides whether the person who submitted it can read the remark; a forwarding remark is hidden unless the box is ticked.
- Whoever is named in a grievance, or submitted it, does not handle it. It goes to the next office. The same happens when a post is vacant.
- What a higher office has settled cannot be changed by a lower one.
- An anonymous grievance has no connection with the account. The person gets a reference ID and a secret code, shown once, and follows it under **Track an anonymous grievance**, without signing in. Names of files are replaced, and the place and time in pictures are removed.
- After it is settled, the person can rate it, and open it again within 15 days.

The categories are in `grievance/categories.py`. The time limits (15 working days, 7 for urgent ones), the number and the size of files are in `config/settings.py`. Sundays are not counted as working days, and holidays are not known.

## Forms that follow the institute's printed format

**Alumni feedback** and **Institutional facilities** look like the institute's printed forms, on screen and in PDF: letterhead on every page, A.1 and A.2 with the details, B with all rated questions in one ruled table, C for suggestions. Compulsory questions carry a *. The layout is in `core/feedback/paper.py`, the questions in `sample_form.py` of each app. Another feedback app gets the same layout by giving its site a `part_b` and `parts`.

## Signatures on the self-appraisal

A form is signed by the HoD, the HoI, the Director and the Chairman. The HoD sees the forms of the department, the HoI those of the institute, and the Director and the Chairman those of every institute. An HoD's own form starts at the HoI, and an HoI's own form starts at the Director. The Director and the Chairman sign in under **Administrator** and find the forms under **Forms to review**. The administrator can switch a signature off for a year in the form editor, and can enter a remark received on paper.

## Names and logos

After signing in, people of an institute see its name and logo at the top of every page and on printed forms. The administrator, Director and Chairman see those of the organisation. The home, sign-in and registration pages show only the platform's own name and logo.

Nobody chooses an institute before signing in: the account decides it. Only when two institutes use the same roll number with the same password does the portal ask, after the password, which institute is meant.

## Feedback forms

1. The HoI or HoD opens a module and chooses **New form**. Questions start from the institute's sample, a blank form or an earlier form.
2. Check the questions, then **Publish**. Only the students or alumni who match the form are asked. For students that is the **batch**, then the department and section; for alumni the year of passing. People added later are included too.
3. Follow who has answered, send reminders, change the last date, and close the form.
4. **Results** has averages, spread, comments, single responses, and for exit feedback the CO or PO attainment. Everything can be exported to PDF and Excel, with the date and time of each response, of publishing and of the export. **Action taken** is printed in the report and can be shown to the students.

Students have a batch, such as 2023-27, and no semester, so their records need no change from year to year. Teaching, course exit and program exit forms go to one batch. A facilities form goes to one batch or to all. The semester chosen on a teaching or course exit form is only printed. On the facilities form, each student's year and semester are worked out from the batch, the academic year and whether the odd or the even semester is running.

All faculty read the results of every course exit and program exit form of the institute, from three answers on, without the names of students. Comments appear after the last date; those of a course are for its own teacher, if the form allows it, and for the HoD and the offices above.

**People** in the menu has the students, the alumni and the faculty. The Administrator, the Director and the Chairman keep them for every institute, the Head of Institute for the institute, and an HoD for the department: they add people one by one or from Excel. Other faculty read the lists of their department and change nothing. The rules are in `core/services/people_access.py`.

The page of a faculty member shows how the students rated the teaching: all courses of the teaching feedback together, by section, question and year, with a PDF. The offices above see it, and the faculty member sees the own one after the last date of a form and from three answers on. Colleagues never see it.

In the Excel files, institutes and departments can be written by their full or short name. A row for another institute, or an HoD's row for another department, is refused, and the good rows can still be added. Only the faculty upload of the administrator and the Head of Institute adds departments that do not exist yet, and it names them before saving.

When a batch passes out, open **Alumni**, choose **Mark students as alumni**, pick the batch and tick the students, one by one or all. They need an email or a mobile number of their own, which can be written in the same list.

A form that already has responses is hidden when removed and can be restored. A student or alumni who has answered is deactivated instead of deleted.

## Anonymous answers

When a form opens, a window asks whether to submit anonymously or with the name. For an anonymous answer the portal stores that the person has answered, and separately the answers with a date and department, with nothing that connects the two. The student gets a code, shown once, to read the answers later. An anonymous answer cannot be changed. Exports show its date but no time, because a time next to the sign-in records could show who wrote it.

- Until a course has three anonymous answers from a department, they are counted but not shown. Change this with `MIN_ANONYMOUS_RESPONSES` in `config/settings.py`.
- A faculty member never sees the names of students who rated them, and an HoD does not see names on their own courses.


## Django admin panel

The panel at `/admin/` shows every table of the database, across all organisations. Only superusers can open it. Dates the portal fills in by itself, such as **Created at** and **Updated at**, can be corrected there, and the **History** of the record keeps the old and the new value. The activity log, grievances, feedback responses, and uploaded files can only be read.

1. Register your organisation in the portal first.
2. Run `python manage.py make_superuser you@college.edu` with the email of the administrator or Head of Institute. Add `--remove` to take the right away.
3. Sign in as usual. **Django admin panel** appears in the menu under your name.

Use the portal for everyday work such as publishing, reviewing and returning forms, because it also notifies people and keeps the activity record. Submitted answers and the activity record can be read in the panel but not changed.

## The yearly self-appraisal

Draft, then Published, then Closed. A form moves from In progress to Submitted, may be Returned for correction, and becomes Completed when every review stage is signed. A submitted form keeps the questions and personal details it was submitted with, even if the form or the person's record changes later.

## The guided tour

After signing in, each person gets a tour of their own menu. It starts on every page until they **Finish** it or choose **Don't show again**; closing it with the cross or Esc only stops it for that page. Anyone can take it again from the menu under their name. The steps of each role are in `core/tour.py`. A person who becomes a head of department or Head of Institute gets the tour of that office once.

## Alerts in the browser

Every notification of the portal can also appear as an alert of the browser, even when the portal is closed. Each person chooses **Turn on alerts** once in the browser they use, on any page or under **Notifications**, where a test alert and **Turn off** are too. Alerts stop on signing out of that browser, and come back after the next sign-in.

- Chrome, Edge, Firefox and Safari on computers, and browsers on Android. Browsers allow alerts only at an `https` address, or at `http://127.0.0.1:8000` on the computer that runs the portal. On a plain `http` address of the college network, new notifications appear on the page instead, while the portal is open.
- The server needs the internet, because the alert goes through the push service of Google, Mozilla, Microsoft or Apple. It is encrypted for that one browser. Without internet, alerts come while the portal is open in a tab, within a minute.
- `pip install -r requirements.txt` adds the package `pywebpush`. The key of the portal is made on first use in `.push_key`. Keep that file when you move the portal; if it is lost, alerts resume when each person next opens the portal.

## Use on the college network

1. Copy `.env.example` to `.env`. Set `DEBUG=0` and add the computer's IP address to `ALLOWED_HOSTS`.
2. After your organisation is registered, set `ALLOW_REGISTRATION=0`.
3. Run these and open `http://<IP address>:8000` from other computers:

       python manage.py migrate
       python manage.py collectstatic --noinput
       python -m waitress --listen=0.0.0.0:8000 --threads=8 config.wsgi:application

For use over the internet, put it behind a web server with https and set `HTTPS=1` and `CSRF_TRUSTED_ORIGINS`.

Fill in the `EMAIL_` settings to send notices, reminders and password reset links by email. Without them, notices appear only inside the portal and reset links are printed in the console window.

## Back up

Copy `db.sqlite3`, the `media` folder and `.secret_key` while the portal is stopped. Do not share them: they hold personal data.

## Where things are

| Path | What it holds |
| --- | --- |
| `<app>/sample_form.py` | The institute's sample form of that module |
| `<app>/models.py`, `views.py`, `urls.py`, `forms.py`, `admin.py` | Tables and pages of that module |
| `core/feedback/` | What the five feedback apps share: models, access rules, pages, results, PDF and Excel |
| `core/institute.py` | Finds the institute a page belongs to, and its small logo |
| `core/schema.py` | Answer types, checks, and how a form is read and written |
| `core/models.py` | Organisations, institutes, users, departments, notices and activity |
| `core/views/`, `core/services/` | Home page, sign-in, faculty, students and alumni, with their Excel upload |
| `templates/`, `static/` | HTML, CSS and JavaScript |
| `core/tests/`, `self_appraisal/tests/` | Automatic checks. Run `python manage.py test` |
