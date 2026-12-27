import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from django.core.exceptions import ImproperlyConfigured
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, make_aware
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() == "true"
if DEBUG and os.getenv("SHOPGENIE_CLOUD") == "1":
    raise ImproperlyConfigured("Disable debug mode for cloud hosting.")
if not SECRET_KEY or SECRET_KEY.startswith("YOUR_") or SECRET_KEY == "change-me":
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be configured with a non-placeholder value."
    )
ALLOWED_HOSTS = [h for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,10.0.2.2" if DEBUG else "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "django_filters",
    "accounts",
    "customer_activity",
    "products",
    "inventory",
    "billing",
    "workers",
    "shops",
    "admin_panel",
]

MIDDLEWARE = [
    "shopgenie.middleware.DatabaseAvailabilityMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "shopgenie.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "shopgenie.wsgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL:
    database_url = urlparse(DATABASE_URL)
    if database_url.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL connection URL.")
    database_options = parse_qs(database_url.query)
    if not database_url.path.strip("/") or not database_url.username or not database_url.hostname:
        raise ImproperlyConfigured(
            "DATABASE_URL must include a database name, user, and host."
        )
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(database_url.path.lstrip("/")),
            "USER": unquote(database_url.username or ""),
            "PASSWORD": unquote(database_url.password or ""),
            "HOST": database_url.hostname or "",
            "PORT": str(database_url.port or 5432),
            "CONN_MAX_AGE": 0,
            "DISABLE_SERVER_SIDE_CURSORS": True,
            "OPTIONS": {
                "connect_timeout": 8,
                "sslmode": database_options.get(
                    "sslmode", [os.getenv("DB_SSLMODE", "require")]
                )[0],
            },
        }
    }
else:
    DB_ENGINE = os.getenv("DB_ENGINE", "django.db.backends.postgresql")
    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINE,
            "NAME": (BASE_DIR / os.getenv("DB_NAME", "db.sqlite3")) if DB_ENGINE.endswith("sqlite3") else os.getenv("DB_NAME", "shopgenie_dev"),
            "USER": os.getenv("DB_USER", ""),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost" if DEBUG else ""),
            "PORT": os.getenv("DB_PORT", "5432"),
            "OPTIONS": {"sslmode": os.getenv("DB_SSLMODE", "require"), "connect_timeout": 8} if DB_ENGINE.endswith("postgresql") else {},
        }
    }

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
CUSTOMER_OAUTH_SUPABASE_KEY = os.getenv("CUSTOMER_OAUTH_SUPABASE_KEY", "").strip()
CUSTOMER_OAUTH_REDIRECTS = tuple(
    item.strip() for item in os.getenv(
        "CUSTOMER_OAUTH_REDIRECTS", "http://127.0.0.1:8766/" if DEBUG else ""
    ).split(",") if item.strip()
)
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "").strip()
SUPABASE_JWKS_URL = os.getenv(
    "SUPABASE_JWKS_URL",
    f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else "",
).strip()

AUTH_USER_MODEL = "accounts.CustomUser"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
SUPABASE_MEDIA_BUCKET = os.getenv("SUPABASE_MEDIA_BUCKET", "").strip()
SUPABASE_STORAGE_KEY = os.getenv("SUPABASE_STORAGE_KEY", "").strip()
if os.getenv("REQUIRE_PRIVATE_MEDIA") == "1" and not SUPABASE_MEDIA_BUCKET:
    raise ImproperlyConfigured("Private media storage is required.")
if SUPABASE_MEDIA_BUCKET:
    if not SUPABASE_STORAGE_KEY:
        raise ImproperlyConfigured("Private storage requires a server credential.")
    STORAGES = {
        "default": {"BACKEND": "shopgenie.storage.PrivateMediaStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 3600
    if os.getenv("TRUST_HTTPS_PROXY") == "1":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS configuration
cors_origins_env = os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173" if DEBUG else "")
if cors_origins_env:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in cors_origins_env.split(",") if o.strip()]
else:
    CORS_ALLOWED_ORIGINS = []
    CORS_ALLOW_ALL_ORIGINS = DEBUG

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.SupabaseJWTAuthentication",
        "accounts.authentication.WorkerJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": ("django_filters.rest_framework.DjangoFilterBackend",),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_RATES": {
        "worker_login": "10/min",
        "login": "20/min",
        "login_email": "20/min",
        "registration": "5/hour",
        "registration_email": "5/hour",
        "verification": "5/10min",
        "verification_email": "5/10min",
        "verification_resend": "3/hour",
        "verification_resend_email": "3/hour",
        "password_reset": "5/hour",
        "password_reset_email": "5/hour",
        "developer_login": "5/min",
        "product_scan": "30/min",
    },
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "shopgenie_cache",
    }
}

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.getenv("EMAIL_HOST", "in-v3.mailjet.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() == "true"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "")

grace_deadline_value = os.getenv("EMAIL_VERIFICATION_GRACE_UNTIL", "").strip()
EMAIL_VERIFICATION_GRACE_UNTIL = (
    parse_datetime(grace_deadline_value) if grace_deadline_value else None
)
if grace_deadline_value and EMAIL_VERIFICATION_GRACE_UNTIL is None:
    raise ImproperlyConfigured(
        "EMAIL_VERIFICATION_GRACE_UNTIL must be an ISO-8601 datetime."
    )
if EMAIL_VERIFICATION_GRACE_UNTIL and is_naive(EMAIL_VERIFICATION_GRACE_UNTIL):
    EMAIL_VERIFICATION_GRACE_UNTIL = make_aware(EMAIL_VERIFICATION_GRACE_UNTIL)
if not DEBUG and EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
    raise ImproperlyConfigured(
        "Production email verification requires the SMTP email backend."
    )
if not DEBUG:
    missing_mail_settings = [
        name
        for name, value in {
            "EMAIL_HOST_USER": EMAIL_HOST_USER,
            "EMAIL_HOST_PASSWORD": EMAIL_HOST_PASSWORD,
            "DEFAULT_FROM_EMAIL": DEFAULT_FROM_EMAIL,
        }.items()
        if not value or value.startswith("YOUR_") or "example.com" in value
    ]
    if missing_mail_settings:
        raise ImproperlyConfigured(
            "SMTP settings are required in production: "
            + ", ".join(missing_mail_settings)
        )
from datetime import timedelta
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
}

# AI Scanning Service Configuration
AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8001" if DEBUG else "").rstrip("/")
AI_INTERNAL_KEY = os.getenv("AI_INTERNAL_KEY", "")
AI_TIMEOUT_SECONDS = int(os.getenv("AI_TIMEOUT_SECONDS", "30"))
AI_MIN_CONFIDENCE = float(os.getenv("AI_MIN_CONFIDENCE", "0.75"))
if not 0 < AI_MIN_CONFIDENCE <= 1:
    raise ImproperlyConfigured("Set AI_MIN_CONFIDENCE between 0 and 1.")
if not DEBUG:
    scanner = urlparse(AI_SERVICE_URL)
    if (not AI_INTERNAL_KEY or scanner.scheme != "https" or not scanner.hostname
            or scanner.username or scanner.path or scanner.query or scanner.fragment):
        raise ImproperlyConfigured("Configure an HTTPS scanner and an internal API key.")
    if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
        raise ImproperlyConfigured("Production requires PostgreSQL.")
    if DATABASES["default"]["OPTIONS"]["sslmode"] not in {"require", "verify-ca", "verify-full"}:
        raise ImproperlyConfigured("Production PostgreSQL connections require TLS.")
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured("Set explicit production hosts.")
    if os.getenv("SHOPGENIE_CLOUD") == "1":
        from ipaddress import ip_address

        def public_host(host):
            if not host or "." not in host or host.endswith((".localhost", ".local", ".invalid")):
                return False
            try:
                return ip_address(host).is_global
            except ValueError:
                return True

        hosts = [*ALLOWED_HOSTS, scanner.hostname, DATABASES["default"]["HOST"],
                 urlparse(SUPABASE_URL).hostname, *(urlparse(o).hostname for o in CORS_ALLOWED_ORIGINS)]
        if not DATABASE_URL or not all(public_host(h) for h in hosts):
            raise ImproperlyConfigured("Cloud hosting requires explicit external origins.")
        DATABASES["default"]["OPTIONS"].update(sslmode="verify-full", sslrootcert="system")
        if not SUPABASE_MEDIA_BUCKET or not CUSTOMER_OAUTH_SUPABASE_KEY or not CUSTOMER_OAUTH_REDIRECTS:
            raise ImproperlyConfigured("Configure cloud media and Customer Google authentication.")
        if len(AI_INTERNAL_KEY) < 32 or urlparse(SUPABASE_URL).scheme != "https":
            raise ImproperlyConfigured("Configure a strong scanner key and HTTPS Supabase.")
