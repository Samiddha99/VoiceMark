from django.urls import path

from grievance import views

app_name = "grievance"

urlpatterns = [
    path("", views.home, name="home"),
    path("new/", views.new, name="new"),
    path("mine/", views.mine, name="mine"),
    path("track/", views.track, name="track"),
    path("performance/", views.performance, name="performance"),
    path("performance/report/", views.performance_pdf, name="performance_pdf"),
    path("register/", views.register, name="register"),
    path("files/<uuid:pk>/", views.file, name="file"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/status/", views.status, name="status"),
    path("<int:pk>/forward/", views.forward, name="forward"),
    path("<int:pk>/answer/", views.answer, name="answer"),
    path("<int:pk>/pdf/", views.pdf_file, name="pdf"),
]
