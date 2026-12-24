"""
Django settings for the Atypical Pronunciation Detector API.

All environment-specific values come from environment variables so the same
code runs locally, in Docker and in the cloud. See ``.env.example``.
"""
import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# --- Core security ---------------------------------------------------------

DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set (or set DJANGO_DEBUG=1 for local development)."
        )
    SECRET_KEY = "django-insecure-local-development-only"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

# Origins allowed to call the API from a browser (the Next.js frontend).
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:3000")

# Auth cookie flags. ``Secure`` must be on whenever the site is served over HTTPS.
AUTH_COOKIE_NAME = "jwt"
AUTH_COOKIE_SECURE = env_bool("AUTH_COOKIE_SECURE", not DEBUG)
AUTH_COOKIE_SAMESITE = os.environ.get("AUTH_COOKIE_SAMESITE", "Lax")
JWT_LIFETIME_MINUTES = int(os.environ.get("JWT_LIFETIME_MINUTES", "60"))

# HTTPS hardening: on by default outside DEBUG (override for plain-http demos).
SESSION_COOKIE_SECURE = AUTH_COOKIE_SECURE
CSRF_COOKIE_SECURE = AUTH_COOKIE_SECURE
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "0"))
if env_bool("BEHIND_PROXY", False):  # e.g. behind an AWS load balancer terminating TLS
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# --- Applications ----------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "atypical_pronunciation",
]

MIDDLEWARE = [
    "atypical_pronunciation.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "server.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "server.wsgi.application"


# --- Database --------------------------------------------------------------
# DATABASE_URL=postgres://user:pass@host:5432/dbname in Docker/cloud;
# falls back to a local SQLite file for quick local development.

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}


# --- Auth / REST framework -------------------------------------------------

AUTH_USER_MODEL = "atypical_pronunciation.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["atypical_pronunciation.authentication.CookieJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Atypical Pronunciation Detector API",
    "DESCRIPTION": "REST API for practising spoken English and scoring pronunciation with Wav2Vec 2.0.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}


# --- Internationalization --------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True


# --- Static & media --------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
# Serve uploaded media from Django itself (dev/demo only; use S3/CDN in production).
SERVE_MEDIA = env_bool("SERVE_MEDIA", DEBUG and not os.environ.get("AWS_STORAGE_BUCKET_NAME"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Uploaded media (phrase prompts and learner recordings) goes to a private S3
# bucket when AWS_STORAGE_BUCKET_NAME is set, otherwise to MEDIA_ROOT on disk.
# On AWS, credentials come from the task's IAM role; nothing is stored here.
AWS_STORAGE_BUCKET_NAME = os.environ.get("AWS_STORAGE_BUCKET_NAME", "")
AWS_S3_REGION_NAME = os.environ.get("AWS_REGION", "eu-west-1")
USE_S3 = bool(AWS_STORAGE_BUCKET_NAME)
AWS_S3_SIGNATURE_VERSION = "s3v4"
AWS_QUERYSTRING_AUTH = True          # bucket is private: URLs are short-lived signed links
AWS_QUERYSTRING_EXPIRE = 3600
AWS_DEFAULT_ACL = None
AWS_S3_FILE_OVERWRITE = False

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage" if USE_S3 else "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


# --- Audio uploads ---------------------------------------------------------

# Recordings arrive as base64 WAV inside a JSON body; cap them.
MAX_AUDIO_BYTES = int(os.environ.get("MAX_AUDIO_BYTES", 8 * 1024 * 1024))
DATA_UPLOAD_MAX_MEMORY_SIZE = int(MAX_AUDIO_BYTES * 4 / 3) + 4096


# --- Background jobs (Celery) ----------------------------------------------
# Speech recognition is CPU-heavy, so it runs in separate worker processes
# instead of inside web requests. Set CELERY_TASK_ALWAYS_EAGER=1 to run tasks
# inline (no Redis needed) for quick local development and tests.

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = None  # results live in the database, not the broker
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
CELERY_TASK_ACKS_LATE = True            # re-deliver if a worker dies mid-task
CELERY_WORKER_PREFETCH_MULTIPLIER = 1   # long tasks: don't hoard messages
CELERY_TASK_TIME_LIMIT = int(os.environ.get("CELERY_TASK_TIME_LIMIT", "300"))
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_DEFAULT_QUEUE = os.environ.get("CELERY_QUEUE_NAME", "apd-scoring")

if CELERY_BROKER_URL.startswith("sqs"):
    # Use Amazon SQS (broker URL "sqs://"; credentials from the IAM role).
    # visibility_timeout must exceed the task time limit or SQS re-delivers
    # a message that is still being processed.
    CELERY_BROKER_TRANSPORT_OPTIONS = {
        "region": AWS_S3_REGION_NAME,
        "visibility_timeout": CELERY_TASK_TIME_LIMIT + 60,
        "wait_time_seconds": 20,   # long polling: fewer empty receives, lower cost
    }
    # SQS has no fan-out channel for Celery's remote-control/event features.
    CELERY_WORKER_ENABLE_REMOTE_CONTROL = False
    CELERY_WORKER_SEND_TASK_EVENTS = False
    if os.environ.get("SQS_QUEUE_URL"):  # queue is created by Terraform, not by Celery
        CELERY_BROKER_TRANSPORT_OPTIONS["predefined_queues"] = {
            CELERY_TASK_DEFAULT_QUEUE: {"url": os.environ["SQS_QUEUE_URL"]}
        }
