from django.apps import AppConfig

from core.features import Feature


class SelfAppraisalConfig(AppConfig):
    name = "self_appraisal"
    verbose_name = "Faculty self-appraisal"

    feature = Feature(
        key="self_appraisal", name="Faculty Self-Appraisal", short="Self-appraisal", icon="file-signature",
        url_name="appraisal_home", order=1,
        filled_by="Faculty members", managed_by="Administrator", sign_in="staff",
        summary="Each faculty member reports the year's teaching, research and publications. The head of department, "
                "Head of Institute, Director and Chairman then sign it.",
        points=["Saved while you type, with extra sheets", "Remarks and signatures in order", "Reports, PDF and Excel for every year"],
    )
