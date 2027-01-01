from django.apps import AppConfig

from core.features import Feature


class GrievanceConfig(AppConfig):
    name = "grievance"
    verbose_name = "Grievance redressal"

    feature = Feature(
        key="grievance", name="Grievance Redressal System", short="Grievances", icon="scale-balanced",
        url_name="grievance:home", order=7,
        filled_by="Students and faculty", managed_by="HoD, HoI, Director, Chairman, Administrator", sign_in="student",
        summary="Report a problem in the department or the institute, with your name or anonymously, and follow every step "
                "until it is settled.",
        points=["A reference ID and a timeline for each grievance", "Documents, pictures, audio and video as proof",
                "Passed on to the Head of Institute, Director or Chairman when needed"],
    )
