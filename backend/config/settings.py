"""Django settings.

Ported from the previous FastAPI build's `app/core/config.py`. Every setting
is still an environment variable — see `.env.example` at the repo root, which
is unchanged except for the two SQLAlchemy-pool-specific variables noted
there. `validate_runtime()` below reproduces the old fail-fast startup checks
(weights sum to 1.0, no dev secrets in production).
"""

from __future__ import annotations

import os
from pathlib import Path

import environ
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# `.env` lives at the repo root (one level above `backend/`), matching the
# previous FastAPI app's `pydantic-settings` search path.
_env_file = BASE_DIR.parent / ".env"
if _env_file.exists():
    environ.Env.read_env(str(_env_file))

# --------------------------------------------------------------------- general

ENVIRONMENT = env.str("ENVIRONMENT", default="local")
DEBUG = ENVIRONMENT == "local"
SECRET_KEY = env.str("SECRET_KEY", default="dev-secret-key-not-for-production")

# Public host names come from the environment. The internal names are always
# accepted: the container health check calls `localhost` and the Next.js server
# calls `api`, and neither is reachable from outside the stack.
_public_hosts = env.list("ALLOWED_HOSTS", default=[])
ALLOWED_HOSTS = ["*"] if DEBUG and not _public_hosts else [
    *_public_hosts, "localhost", "127.0.0.1", "api",
]

# ---------------------------------------------------------- transport security

# Turn off only for a first start over plain HTTP, before a certificate exists.
HTTPS_ENABLED = env.bool("HTTPS_ENABLED", default=not DEBUG)
SESSION_COOKIE_SECURE = HTTPS_ENABLED
CSRF_COOKIE_SECURE = HTTPS_ENABLED
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
if not DEBUG:
    # nginx overwrites this header on every request, so it can be trusted. The
    # HTTP to HTTPS redirect and HSTS also live in nginx, which serves the
    # frontend as well.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ----------------------------------------------------------------- applications

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",  # Needed for GinIndex (trigram course-title search).
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    "common",
    "accounts",
    "catalog",
    "questionnaire",
    "recommendations",
    "sync.apps.SyncConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves Django Admin's static assets directly from gunicorn — no shared
    # volume or extra nginx location needed for what is a supplementary
    # staff tool, not the primary UI (that's the Next.js admin dashboard).
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.RequestContextMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ------------------------------------------------------------------- database

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.str("POSTGRES_DB", default="mft_recommender"),
        "USER": env.str("POSTGRES_USER", default="mft"),
        "PASSWORD": env.str("POSTGRES_PASSWORD", default=""),
        "HOST": env.str("POSTGRES_HOST", default="localhost"),
        "PORT": env.str("POSTGRES_PORT", default="5432"),
        # Persistent connections instead of SQLAlchemy's DB_POOL_SIZE /
        # DB_MAX_OVERFLOW — Django/psycopg reuse one connection per worker
        # thread for this long rather than pooling a set.
        "CONN_MAX_AGE": env.int("DB_CONN_MAX_AGE", default=600),
        # A connection kept across a database restart would otherwise fail the
        # first request that reuses it.
        "CONN_HEALTH_CHECKS": True,
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------- auth

AUTH_USER_MODEL = "accounts.User"

# Argon2id first, matching the previous Argon2 params (time_cost=3,
# memory_cost=65536, parallelism=4) as closely as Django's hasher allows;
# the legacy hashers stay listed so any password hashed some other way still
# verifies, then gets transparently rehashed to Argon2 on next login.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
]

# ----------------------------------------------------------------------- i18n

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

# ------------------------------------------------------------------- static

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# ---------------------------------------------------------------------- cors

CORS_ALLOWED_ORIGINS = env.list("CORS_ORIGINS", default=["http://localhost:3000"])
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS
CORS_EXPOSE_HEADERS = ["X-Session-Id", "X-Request-Id"]
# Exposing a header only lets the browser *read* it off a response; sending one
# needs it allowed as well, and `X-Session-Id` rides on every non-anonymous
# request from `lib/api.ts`. Without this the preflight omits the header, the
# browser blocks the request, and the whole anonymous wizard fails with a
# connection error. It stays hidden under nginx and under `next dev`, since both
# make the API same-origin — it only surfaces on a genuinely cross-origin client.
CORS_ALLOW_HEADERS = [*default_headers, "x-session-id"]

# ---------------------------------------------------------------------- drf

REST_FRAMEWORK = {
    # Custom, not djangorestframework-simplejwt: the previous FastAPI build's
    # auth scheme (opaque, stateful, rotating refresh tokens stored only as a
    # SHA-256 digest, with replay-triggered chain revocation and login
    # lockout) doesn't map onto simplejwt's own RefreshToken/blacklist model,
    # so access-token issuance/verification is hand-rolled with PyJWT instead
    # — see `accounts/tokens.py` and `accounts/authentication.py`, ports of
    # the old `app/core/security.py` and `app/api/deps.py`.
    "DEFAULT_AUTHENTICATION_CLASSES": ("accounts.authentication.JWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.AllowAny",),
    "DEFAULT_PAGINATION_CLASS": "common.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "common.exceptions.exception_handler",
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Applies only to views that set `throttle_scope`. The limits are per IP
    # address and deliberately not tight: a classroom, or a mobile carrier's
    # customers, share one address. nginx applies its own limit in front.
    "DEFAULT_THROTTLE_CLASSES": ("common.throttling.ScopedThrottle",),
    "DEFAULT_THROTTLE_RATES": {
        "recommend": env.str("THROTTLE_RECOMMEND", default="30/min"),
        "write": env.str("THROTTLE_WRITE", default="240/min"),
        "auth": env.str("THROTTLE_AUTH", default="20/min"),
    },
    # How many proxies in front of Django append to X-Forwarded-For. With one
    # (nginx), the last entry is the real client and earlier ones are whatever
    # the client chose to send. Zero ignores the header.
    "NUM_PROXIES": env.int("TRUSTED_PROXY_COUNT", default=0 if DEBUG else 1),
}

# Interactive OpenAPI schema/Swagger UI at /api/v1/docs — replaces FastAPI's
# `/docs`, which was local-environment-only; kept the same way here (see
# config/urls.py, only mounted when DEBUG is true).
SPECTACULAR_SETTINGS = {
    "TITLE": "MFT Recommender API",
    "DESCRIPTION": "Course recommendation platform for مجتمع فنی تهران — نمایندگی شیراز.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TTL_MINUTES = env.int("ACCESS_TOKEN_TTL_MINUTES", default=30)
REFRESH_TOKEN_TTL_DAYS = env.int("REFRESH_TOKEN_TTL_DAYS", default=14)

# ----------------------------------------------------------- WordPress sync

WP_BASE_URL = env.str("WP_BASE_URL", default="https://mftshiraz.ir")
WP_PRODUCT_REST_BASE = env.str("WP_PRODUCT_REST_BASE", default="product")
WP_CATEGORY_REST_BASE = env.str("WP_CATEGORY_REST_BASE", default="product_cat")
WP_PAGE_SIZE = env.int("WP_PAGE_SIZE", default=100)
WP_MAX_CONCURRENCY = env.int("WP_MAX_CONCURRENCY", default=4)
WP_MIN_REQUEST_INTERVAL_SECONDS = env.float("WP_MIN_REQUEST_INTERVAL_SECONDS", default=0.25)
WP_REQUEST_TIMEOUT_SECONDS = env.float("WP_REQUEST_TIMEOUT_SECONDS", default=30)
WP_MAX_RETRIES = env.int("WP_MAX_RETRIES", default=3)
WP_USER_AGENT = env.str(
    "WP_USER_AGENT", default="MFT-Recommender-Sync/1.0 (+https://mftshiraz.ir)"
)
WC_CONSUMER_KEY = env.str("WC_CONSUMER_KEY", default="")
WC_CONSUMER_SECRET = env.str("WC_CONSUMER_SECRET", default="")
WP_ARCHIVED_CATEGORY_SLUGS = env.list(
    "WP_ARCHIVED_CATEGORY_SLUGS",
    default=["دوره-های-برگزاره-شده", "دوره-های-برگزار-شده"],
)
SYNC_ENABLED = env.bool("SYNC_ENABLED", default=True)
SYNC_SCHEDULE_CRON = env.str("SYNC_SCHEDULE_CRON", default="0 3 * * *")

# ------------------------------------------------------------------------ nlp

EMBEDDING_MODEL = env.str(
    "EMBEDDING_MODEL", default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
EMBEDDING_DIMENSIONS = env.int("EMBEDDING_DIMENSIONS", default=384)
EMBEDDING_BATCH_SIZE = env.int("EMBEDDING_BATCH_SIZE", default=16)
EMBEDDING_DEVICE = env.str("EMBEDDING_DEVICE", default="cpu")
# Relative paths are taken from `backend/`, not from wherever the command was
# started; otherwise each working directory would grow its own index and model.
MODEL_CACHE_DIR = str(BASE_DIR / env.str("MODEL_CACHE_DIR", default=".model_cache"))
HF_OFFLINE = env.bool("HF_OFFLINE", default=False)
if HF_OFFLINE:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# Caps the CPU threads one embedding may use; 0 leaves it to PyTorch, which
# takes every core.
EMBEDDING_THREADS = env.int("EMBEDDING_THREADS", default=0)

# FAISS is a single library; `chroma` also works but must be installed
# separately (requirements-chroma.txt) and needs far more memory.
VECTOR_BACKEND = env.str("VECTOR_BACKEND", default="faiss")
VECTOR_STORE_PATH = str(BASE_DIR / env.str("VECTOR_STORE_PATH", default=".vector_store"))
VECTOR_COLLECTION = env.str("VECTOR_COLLECTION", default="courses")

# ---------------------------------------------------------- recommendation

RECOMMENDATION_TOP_N = env.int("RECOMMENDATION_TOP_N", default=5)
RECOMMENDATION_CANDIDATE_POOL = env.int("RECOMMENDATION_CANDIDATE_POOL", default=60)
WEIGHT_SEMANTIC = env.float("WEIGHT_SEMANTIC", default=0.35)
WEIGHT_CONTENT = env.float("WEIGHT_CONTENT", default=0.25)
WEIGHT_RULE = env.float("WEIGHT_RULE", default=0.30)
WEIGHT_POPULARITY = env.float("WEIGHT_POPULARITY", default=0.10)
MIN_CONFIDENCE_THRESHOLD = env.float("MIN_CONFIDENCE_THRESHOLD", default=0.30)
# Below this, the result page reads as broken rather than honestly sparse.
# When the catalogue has more (hard-filter-passing) candidates than cleared
# the confidence bar, the gap is padded with the next-best courses, clearly
# labelled as lower-confidence rather than blended in silently. A true
# empty/short state still occurs when the catalogue itself lacks candidates.
RECOMMENDATION_MIN_RESULTS = env.int("RECOMMENDATION_MIN_RESULTS", default=3)

# --------------------------------------------------------------- LLM provider

LLM_PROVIDER = env.str("LLM_PROVIDER", default="local")
LLM_MODEL = env.str("LLM_MODEL", default="")
LLM_API_KEY = env.str("LLM_API_KEY", default="")
LLM_TIMEOUT_SECONDS = env.float("LLM_TIMEOUT_SECONDS", default=20)
LLM_FALLBACK_TO_LOCAL = env.bool("LLM_FALLBACK_TO_LOCAL", default=True)

# ----------------------------------------------------------- redis / caching

# Holds only throttle counters. Local development needs no Redis.
REDIS_URL = env.str("REDIS_URL", default="redis://localhost:6379/0")
CACHE_BACKEND = env.str("CACHE_BACKEND", default="memory" if DEBUG else "redis")
CACHES = {
    "default": (
        {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "mft",
            "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
        }
        if CACHE_BACKEND == "redis"
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

# ------------------------------------------------------------------- logging

LOG_LEVEL = env.str("LOG_LEVEL", default="INFO")
LOG_JSON = env.bool("LOG_JSON", default=ENVIRONMENT != "local")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "common.logging.JsonFormatter",
        },
        "console": {
            "format": "%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "default": {
            "class": "logging.StreamHandler",
            "formatter": "json" if LOG_JSON else "console",
        },
    },
    "root": {"handlers": ["default"], "level": LOG_LEVEL},
    "loggers": {
        "django.server": {"handlers": ["default"], "level": LOG_LEVEL, "propagate": False},
    },
}

# --------------------------------------------------------------- first admin

FIRST_ADMIN_EMAIL = env.str("FIRST_ADMIN_EMAIL", default="admin@mftshiraz.ir")
FIRST_ADMIN_PASSWORD = env.str("FIRST_ADMIN_PASSWORD", default="change-me-in-dev")


def _is_placeholder(value: str, development_default: str) -> bool:
    """Whether a secret was left at its default or at the template's CHANGE_ME."""
    return value == development_default or value.upper().startswith("CHANGE_ME")


def validate_runtime() -> None:
    """Fail-fast checks, called from `config/wsgi.py` and `config/asgi.py`.

    Deliberately not called from settings.py itself or from an `AppConfig.ready()`
    hook, since those also run for `manage.py makemigrations`/`check`/etc., and a
    missing production secret should fail the server boot, not every CLI command.
    """
    weight_sum = WEIGHT_SEMANTIC + WEIGHT_CONTENT + WEIGHT_RULE + WEIGHT_POPULARITY
    if abs(weight_sum - 1.0) > 1e-6:
        raise RuntimeError(
            f"Recommendation weights must sum to 1.0, got {weight_sum} "
            f"(semantic={WEIGHT_SEMANTIC}, content={WEIGHT_CONTENT}, "
            f"rule={WEIGHT_RULE}, popularity={WEIGHT_POPULARITY})"
        )
    if ENVIRONMENT == "production":
        if _is_placeholder(SECRET_KEY, "dev-secret-key-not-for-production") or len(SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be a random value of at least 32 characters in production")
        if _is_placeholder(FIRST_ADMIN_PASSWORD, "change-me-in-dev"):
            raise RuntimeError("FIRST_ADMIN_PASSWORD must be set to a real value in production")
        if _is_placeholder(DATABASES["default"]["PASSWORD"], ""):
            raise RuntimeError("POSTGRES_PASSWORD must be set to a real value in production")
        if not _public_hosts or "*" in _public_hosts:
            raise RuntimeError("ALLOWED_HOSTS must list the public host name(s) in production")
        if LLM_PROVIDER != "local" and not LLM_API_KEY:
            raise RuntimeError(f"LLM_API_KEY is required when LLM_PROVIDER={LLM_PROVIDER!r}")
