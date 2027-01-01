from django.contrib import admin
from django.urls import include, path

from core.views import accounts

urlpatterns = [
    path("admin/login/", accounts.admin_login),  # one sign-in page, with its limit on wrong attempts
    path("admin/", admin.site.urls),
    path("admin-files/<path:path>", accounts.admin_file),

    path("", include("core.urls")),
    path("self-appraisal/", include("self_appraisal.urls")),
    path("teaching-feedback/", include("teaching_feedback.urls")),
    path("facilities-feedback/", include("facilities_feedback.urls")),
    path("course-exit/", include("course_exit_feedback.urls")),
    path("program-exit/", include("program_exit_feedback.urls")),
    path("alumni-feedback/", include("alumni_feedback.urls")),
    path("grievance/", include("grievance.urls")),

    path("", include("core.legacy")),
]

handler403 = "core.views.common.error_403"
handler404 = "core.views.common.error_404"
handler500 = "core.views.common.error_500"
