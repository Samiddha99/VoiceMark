"""Settings for the faculty self-appraisal portal. Values can be overridden in a .env file."""
import os
from pathlib import Path
# import mongoengine
# import django_mongodb_backend

from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------- #
#  .env loading (optional dependency)
# --------------------------------------------------------------------------- #
try:  # pragma: no cover
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except Exception:  # pragma: no cover
    pass
    

def _load_env(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


#_load_env(BASE_DIR / ".env")


def env(name, default=""):
    return os.environ.get(name) or default


def env_bool(name, default):
    value = os.environ.get(name)
    return default if value in (None, "") else value.lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [v.strip() for v in env(name, default).split(",") if v.strip()]




SECRET_KEY = env("SECRET_KEY")
DEBUG = env_bool("DEBUG", True)
DEPLOY = env_bool("DEPLOY", True)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "127.0.0.1:8000")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
ALLOW_REGISTRATION = env_bool("ALLOW_REGISTRATION", True)
SITE_URL = env("SITE_URL", "127.0.0.1:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core",
    # The options on the home page
    "self_appraisal",
    "teaching_feedback",
    "facilities_feedback",
    "course_exit_feedback",
    "program_exit_feedback",
    "alumni_feedback",
    "grievance",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    'whitenoise.middleware.WhiteNoiseMiddleware',
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.ContentSecurityPolicyMiddleware",
    "core.middleware.ForcePasswordChangeMiddleware",
]

if not DEBUG:  # with DEBUG on, "runserver" serves the static files itself
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.portal",
            ],
        },
    },
]

if DEPLOY:
    MONGODB_DATABASE_URI = env("MONGODB_DATABASE_URL")
    MONGODB_DATABASE_NAME = env("MONGODB_DATABASE_NAME")
    MONGODB_DATABASE_PORT = env("MONGODB_DATABASE_PORT")
    MONGODB_DATABASE_SCHEMA = env("MONGODB_DATABASE_SCHEMA")
    MONGODB_DATABASE_HOST = env("MONGODB_DATABASE_HOST")
    MONGODB_DATABASE_USERNAME = env("MONGODB_DATABASE_USERNAME")
    MONGODB_DATABASE_PASSWORD = env("MONGODB_DATABASE_PASSWORD")

    # mongoengine.connect(db=MONGODB_DATABASE_NAME, host=MONGODB_DATABASE_HOST, username=MONGODB_DATABASE_USERNAME, password=MONGODB_DATABASE_PASSWORD)
    # DATABASES = {
    # "default": django_mongodb_backend.parse_uri(MONGODB_DATABASE_URI),
    # }

    # DATABASES = {
    #     "default": {
    #         "ENGINE": "django_libsql",
    #         "NAME": env("TURSO_DATABASE_URL"),
    #         "OPTIONS": {
    #             "auth_token": env("TURSO_AUTH_TOKEN"),
    #         },
    #     }
    # }

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("PGSQL_DATABASE_NAME"),
            "USER": env("PGSQL_DATABASE_USERNAME"),
            "PASSWORD": env("PGSQL_DATABASE_PASSWORD"),
            "HOST": env("PGSQL_DATABASE_HOST"),
            "PORT": env("PGSQL_DATABASE_PORT"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            # Wait for a lock instead of failing when several people save at once.
            "OPTIONS": {
                "timeout": 20,
                "transaction_mode": "IMMEDIATE",
                # WAL is faster, but it is unsafe on network disks such as PythonAnywhere's.
                "init_command": "PRAGMA journal_mode=DELETE;" if env_bool("NETWORK_DISK", False)
                else "PRAGMA journal_mode=WAL;PRAGMA synchronous=NORMAL;",
            },
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
     "OPTIONS": {"user_attributes": ("email", "full_name", "employee_code")}},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24

LANGUAGE_CODE = "en-in"
TIME_ZONE = env("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True
DATE_INPUT_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"]

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"


DROPBOX_PERMANENT_LINK = False
OVERWRITE_FILE = True
CLOUD_STORAGE_CREATE_NEW_IF_SAME_CONTENT = True
DROPBOX_OAUTH2_ACCESS_TOKEN = env('DROPBOX_OAUTH2_ACCESS_TOKEN')
DROPBOX_OAUTH2_REFRESH_TOKEN = env('DROPBOX_OAUTH2_REFRESH_TOKEN')
DROPBOX_APP_KEY = env('DROPBOX_APP_KEY')
DROPBOX_APP_SECRET = env('DROPBOX_APP_SECRET')
DROPBOX_ROOT_PATH = "/Apps/VoiceMark/Media"

STORAGES = {
    "default": {
        # "BACKEND": "django.core.files.storage.FileSystemStorage",
        "BACKEND": "cloud_storages.backends.dropbox.DropBoxStorage",
        # "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
    },
    "staticfiles": {
        # "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        # "BACKEND": "storages.backends.s3boto3.S3Boto3Storage"
    },
}

# Uploaded files are private: they are only served by views that check permission.
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "admin-files/"  # links inside the Django admin panel, open to superusers only
FONT_DIR = BASE_DIR / "assets" / "fonts" # for pdf generation

# Anonymous responses are shown to the HoI and HoD only when a group has at least this many of them,
# because one or two could be traced to a person.
MIN_ANONYMOUS_RESPONSES = 3

# Grievances. The UGC regulations of 2023 ask for a report preferably within 15 working days. Sundays are not counted.
GRIEVANCE_DAYS = 15
GRIEVANCE_DAYS_URGENT = 7
GRIEVANCE_REOPEN_DAYS = 15
GRIEVANCE_MAX_FILES = 5
GRIEVANCE_MAX_MB = {"document": 10, "image": 10, "audio": 25, "video": 50}
GRIEVANCE_MAX_CONCERNED = 5

# The name of this platform, shown on the home page and in the menu. Its logo is static/img/logo.svg and logo-on-dark.svg.
PLATFORM_NAME = "VoiceMark"
PLATFORM_TAGLINE = "Feedback and appraisal for institutes"

MAX_ATTACHMENT_MB = 10
MAX_ATTACHMENTS_PER_SECTION = 8
ATTACHMENT_EXTENSIONS = ["pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png"]
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000  # a whole batch can be ticked at once

SESSION_COOKIE_AGE = 60 * 60 * 12
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "SAMEORIGIN"
if env_bool("HTTPS", False):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

EMAIL_HOST = env("EMAIL_HOST")
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 20

# Alerts in the browser. The key is made on first use. If it is lost, people only have to open the portal once more.
PUSH_KEY_FILE = BASE_DIR / ".push_key"
PUSH_PRIVATE_KEY = env("PUSH_PRIVATE_KEY")
PUSH_CONTACT = f"mailto:{env('PUSH_CONTACT', EMAIL_HOST_USER or 'admin@example.com')}"  # for the push services, if something goes wrong

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "appraisal-portal@localhost")
