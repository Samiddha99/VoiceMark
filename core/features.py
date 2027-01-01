"""The options shown on the portal's home page. Every app describes itself with one Feature in its apps.py."""
from dataclasses import dataclass, field

from django.apps import apps
from django.urls import reverse


FACULTY_READ = ("teaching_feedback", "course_exit_feedback", "program_exit_feedback")  # the results a faculty member can open


@dataclass(frozen=True)
class Feature:
    key: str            # the app's label, also used for colours in the style sheet
    name: str
    short: str          # for the menu
    icon: str           # Font Awesome name
    summary: str
    filled_by: str
    managed_by: str
    sign_in: str        # which tab of the sign-in page: staff, student or alumni
    url_name: str
    order: int
    points: list = field(default_factory=list)

    @property
    def url(self):
        return reverse(self.url_name)


def all_features():
    found = [config.feature for config in apps.get_app_configs() if hasattr(config, "feature")]
    return sorted(found, key=lambda f: f.order)


def feedback_sites():
    """The page sets of the five feedback apps, in home page order."""
    from core.feedback.site import registry
    return [registry[f.key] for f in all_features() if f.key in registry]
