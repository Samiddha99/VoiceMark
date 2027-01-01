"""The shared part of the portal: home page, signing in, people, and the organisation."""
from django.contrib.auth import views as auth
from django.urls import path, re_path
from django.views.generic import RedirectView

from core import forms
from core.views import accounts, alerts, common, faculty, heads, organisation, people, tour

urlpatterns = [
    # Signing in
    path("", common.home, name="home"),
    path("register/", accounts.register, name="register"),
    path("login/", accounts.sign_in, name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("password/change/", accounts.password_change, name="password_change"),
    path("password/reset/", auth.PasswordResetView.as_view(
        template_name="accounts/reset_start.html", email_template_name="accounts/reset_email.txt",
        subject_template_name="accounts/reset_subject.txt", form_class=forms.PasswordReset), name="password_reset"),
    path("password/reset/sent/", auth.PasswordResetDoneView.as_view(
        template_name="accounts/reset_sent.html"), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", accounts.ResetConfirm.as_view(), name="password_reset_confirm"),

    # Everyone
    path("dashboard/", common.dashboard, name="dashboard"),
    path("profile/", common.profile, name="profile"),
    path("notifications/", common.notifications, name="notifications"),
    path("notifications/new/", alerts.new, name="new_notifications"),
    path("notifications/<int:pk>/", common.open_notification, name="open_notification"),
    path("tour/", tour.steps, name="tour"),
    path("tour/done/", tour.done, name="tour_done"),
    path("sw.js", alerts.service_worker, name="service_worker"),
    path("alerts/on/", alerts.subscribe, name="alerts_on"),
    path("alerts/off/", alerts.unsubscribe, name="alerts_off"),
    path("alerts/test/", alerts.test, name="alerts_test"),
    path("files/photo/<int:pk>/", common.photo, name="photo"),
    re_path(r"^files/logo/(?P<kind>institute|organization)/(?P<pk>\d+)/$", common.logo, name="logo"),

    # Old addresses of the page that asked for the institute before sign-in
    re_path(r"^at/", RedirectView.as_view(pattern_name="login")),

    # Faculty records, kept by the administrator, the Head of Institute and the heads of department
    path("faculty/", faculty.faculty_list, name="faculty"),
    path("faculty/add/", faculty.edit, name="faculty_add"),
    path("faculty/import/", faculty.import_page, name="faculty_import"),
    path("faculty/import/format/", faculty.import_format, name="faculty_import_format"),
    path("faculty/import/check/", faculty.import_check, name="faculty_import_check"),
    path("faculty/export/", faculty.export, name="faculty_export"),
    path("faculty/<int:pk>/", faculty.detail, name="faculty_detail"),
    path("faculty/<int:pk>/performance/", faculty.performance_report, name="faculty_performance"),
    path("faculty/<int:pk>/edit/", faculty.edit, name="faculty_edit"),
    path("faculty/<int:pk>/password/", faculty.reset_password, name="faculty_password"),
    path("faculty/<int:pk>/active/", faculty.toggle_active, name="faculty_active"),
    path("faculty/<int:pk>/delete/", faculty.delete, name="faculty_delete"),
    path("departments/", faculty.departments, name="departments"),
    path("departments/<int:pk>/delete/", faculty.department_delete, name="department_delete"),
    path("activity/", faculty.activity, name="activity"),

    # The organisation, and its institutes with their Heads of Institute
    path("organisation/", organisation.organisation, name="organisation"),
    path("organisation/admins/<int:pk>/active/", organisation.admin_active, name="admin_active"),
    path("institutions/", organisation.institutes, name="institutes"),
    path("institutions/add/", organisation.institute_edit, name="institute_add"),
    path("institutions/<int:pk>/", organisation.institute_edit, name="institute_edit"),
    path("institutions/<int:pk>/remove/", organisation.institute_remove, name="institute_remove"),
    path("institutions/<int:pk>/restore/", organisation.institute_restore, name="institute_restore"),
    path("my-institute/", organisation.own_institute, name="own_institute"),

    # Heads of department, added by the Head of Institute
    path("heads/", heads.listing, name="heads"),
    path("heads/add/", heads.edit, name="head_add"),
    path("heads/<int:pk>/", heads.edit, name="head_edit"),
    path("heads/<int:pk>/password/", heads.reset_password, name="head_password"),
    path("heads/<int:pk>/change/", heads.change, name="head_change"),

    # Students and alumni, kept by the HoI and HoDs. <kind> is "students" or "alumni".
    path("people/activity/", people.activity, name="feedback_activity"),
    path("people/alumni/from-students/", people.make_alumni, name="make_alumni"),
    path("people/<slug:kind>/", people.listing, name="people"),
    path("people/<slug:kind>/add/", people.edit, name="people_add"),
    path("people/<slug:kind>/bulk/", people.bulk, name="people_bulk"),
    path("people/<slug:kind>/import/", people.import_page, name="people_import"),
    path("people/<slug:kind>/import/format/", people.import_format, name="people_import_format"),
    path("people/<slug:kind>/import/check/", people.import_check, name="people_import_check"),
    path("people/<slug:kind>/export/", people.export, name="people_export"),
    path("people/<slug:kind>/<int:pk>/", people.detail, name="person"),
    path("people/<slug:kind>/<int:pk>/edit/", people.edit, name="person_edit"),
    path("people/<slug:kind>/<int:pk>/password/", people.reset_password, name="person_password"),
]
