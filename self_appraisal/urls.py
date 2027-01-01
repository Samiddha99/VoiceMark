"""Everything below /self-appraisal/. The names have no prefix because older notices store these pages' names."""
from django.urls import path

from self_appraisal.views import appraisals, home, my, submissions

urlpatterns = [
    path("", home.home, name="appraisal_home"),

    # Yearly appraisals
    path("appraisals/", appraisals.cycle_list, name="cycles"),
    path("appraisals/new/", appraisals.cycle_edit, name="cycle_add"),
    path("appraisals/<int:pk>/", appraisals.cycle_detail, name="cycle"),
    path("appraisals/<int:pk>/edit/", appraisals.cycle_edit, name="cycle_edit"),
    path("appraisals/<int:pk>/form/", appraisals.form_editor, name="form_editor"),
    path("appraisals/<int:pk>/form/save/", appraisals.form_save, name="form_save"),
    path("appraisals/<int:pk>/form/print/", appraisals.blank_form, name="blank_form"),
    path("appraisals/<int:pk>/state/", appraisals.change_state, name="cycle_state"),
    path("appraisals/<int:pk>/remind/", appraisals.remind, name="cycle_remind"),
    path("appraisals/<int:pk>/delete/", appraisals.cycle_delete, name="cycle_delete"),
    path("appraisals/<int:pk>/report/", appraisals.report, name="cycle_report"),
    path("appraisals/<int:pk>/answers/", appraisals.answers, name="cycle_answers"),
    path("appraisals/<int:pk>/export/excel/", appraisals.export_excel, name="cycle_excel"),
    path("appraisals/<int:pk>/export/pdf/", appraisals.export_pdfs, name="cycle_pdfs"),

    # Submitted forms
    path("files/attachment/<int:pk>/", submissions.attachment, name="attachment"),
    path("reviews/", submissions.review_list, name="reviews"),
    path("submissions/<int:pk>/", submissions.detail, name="submission"),
    path("submissions/<int:pk>/pdf/", submissions.pdf, name="submission_pdf"),
    path("submissions/<int:pk>/review/", submissions.review, name="submission_review"),
    path("submissions/<int:pk>/return/", submissions.send_back, name="submission_return"),
    path("submissions/<int:pk>/complete/", submissions.complete, name="submission_complete"),
    path("submissions/<int:pk>/reopen/", submissions.reopen, name="submission_reopen"),

    # A faculty member's own forms
    path("my/appraisals/", my.history, name="my_forms"),
    path("my/appraisals/<int:pk>/", my.fill, name="my_fill"),
    path("my/appraisals/<int:pk>/save/", my.save, name="my_save"),
    path("my/appraisals/<int:pk>/submit/", my.submit, name="my_submit"),
    path("my/appraisals/<int:pk>/recall/", my.recall, name="my_recall"),
    path("my/appraisals/<int:pk>/files/", my.upload, name="my_upload"),
    path("my/files/<int:pk>/delete/", my.delete_file, name="my_file_delete"),
]
