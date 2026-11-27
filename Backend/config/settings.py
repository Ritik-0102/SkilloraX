import os
import re
from pathlib import Path
from datetime import timedelta
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me-before-deployment")
DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() == "true"
ALLOWED_HOSTS = [host.strip() for host in os.getenv(
    "DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost"
).split(",") if host.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "accounts",
    "courses",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

USE_SQLITE = os.getenv("USE_SQLITE", "False").lower() == "true"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DB_SSLMODE = os.getenv("DB_SSLMODE", "").strip()
DB_SEARCH_PATH_RAW = os.getenv("DB_SEARCH_PATH", "public").strip()
DB_SEARCH_PATH_SCHEMAS = [
    part.strip()
    for part in DB_SEARCH_PATH_RAW.split(",")
    if part.strip()
]
for schema_name in DB_SEARCH_PATH_SCHEMAS:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema_name):
        raise ImproperlyConfigured(
            f"Invalid PostgreSQL schema name in DB_SEARCH_PATH: {schema_name!r}"
        )

if USE_SQLITE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
elif DATABASE_URL:
    is_pooled = "-pooler." in DATABASE_URL
    default_conn_max_age = "0" if is_pooled else "600"
    conn_max_age = int(os.getenv("DB_CONN_MAX_AGE", default_conn_max_age))
    ssl_mode = DB_SSLMODE or "require"

    db_config = dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=conn_max_age,
        ssl_require=(ssl_mode.lower() != "disable"),
    )
    options = dict(db_config.get("OPTIONS") or {})
    if ssl_mode:
        options["sslmode"] = ssl_mode
    if DB_SEARCH_PATH_SCHEMAS and not is_pooled and "options" not in options:
        options["options"] = f"-c search_path={','.join(DB_SEARCH_PATH_SCHEMAS)}"
    if options:
        db_config["OPTIONS"] = options

    DATABASES = {"default": db_config}
else:
    DB_NAME = os.getenv("DB_NAME", "").strip()
    DB_USER = os.getenv("DB_USER", "").strip()
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_HOST = os.getenv("DB_HOST", "localhost").strip()
    DB_PORT = os.getenv("DB_PORT", "5432").strip()

    if not DB_NAME or not DB_USER or not DB_PASSWORD:
        raise ImproperlyConfigured(
            "PostgreSQL credentials (DB_NAME, DB_USER, DB_PASSWORD) or DATABASE_URL "
            "must be set in the environment. Set USE_SQLITE=True only for explicit local SQLite fallback."
        )

    is_pooled = "-pooler." in DB_HOST
    default_conn_max_age = "0" if is_pooled else "600"
    db_config = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": DB_NAME,
        "USER": DB_USER,
        "PASSWORD": DB_PASSWORD,
        "HOST": DB_HOST,
        "PORT": DB_PORT,
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", default_conn_max_age)),
    }
    options = {}
    if DB_SSLMODE:
        options["sslmode"] = DB_SSLMODE
    if DB_SEARCH_PATH_SCHEMAS and not is_pooled:
        options["options"] = f"-c search_path={','.join(DB_SEARCH_PATH_SCHEMAS)}"
    if options:
        db_config["OPTIONS"] = options

    DATABASES = {"default": db_config}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv(
    "CORS_ALLOWED_ORIGINS",
    "http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:3000,http://localhost:3000,https://skillora-x.vercel.app",
).split(",") if origin.strip()]
CORS_ALLOW_CREDENTIALS = True

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.SkilloraXJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "100/hour", "user": "1000/hour"},
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=20),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# Razorpay Configuration (Test Mode by default; read exclusively from environment)
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
RAZORPAY_CURRENCY = os.getenv("RAZORPAY_CURRENCY", "INR").strip().upper() or "INR"
RAZORPAY_ENABLED = os.getenv("RAZORPAY_ENABLED", "True").lower() == "true"

# Production deployment must set DEBUG=False, a strong SECRET_KEY, correct hosts,
# HTTPS settings, and secure token storage. Do not commit .env.
