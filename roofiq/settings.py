"""Django settings for RoofIQ."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = env("DJANGO_SECRET_KEY") or ("dev-insecure-key-change-me" if DEBUG else "")
if not SECRET_KEY:
    # Never fall back to a known key in production. A random per-process key keeps the container
    # bootable (e.g. first Cloud Run deploy), but sessions/logins are lost on every restart and do
    # not work across instances – set DJANGO_SECRET_KEY (Secret Manager) for real use.
    import secrets
    import sys

    SECRET_KEY = secrets.token_urlsafe(64)
    print("WARNING: DJANGO_SECRET_KEY is not set – using a random temporary key. "
          "Set DJANGO_SECRET_KEY in the service configuration.", file=sys.stderr)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
# Only needed for custom domains / cross-origin forms; same-origin HTTPS POSTs on *.run.app work without it
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

if not DEBUG:
    # Cloud Run terminates TLS at the proxy
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "core",
    "accounts",
    "buildings",
    "geodata",
    "roof_analysis",
    "solar_analysis",
    "ai_assistant",
    "reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "roofiq.urls"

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
                "core.context_processors.roofiq",
            ],
        },
    },
]

WSGI_APPLICATION = "roofiq.wsgi.application"

if env("DATABASE_ENGINE", "sqlite") == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DATABASE_NAME", "roofiq"),
            "USER": env("DATABASE_USER", "roofiq"),
            "PASSWORD": env("DATABASE_PASSWORD", ""),
            "HOST": env("DATABASE_HOST", "localhost"),
            "PORT": env("DATABASE_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "cs"
TIME_ZONE = "Europe/Prague"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
                    if not DEBUG else "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "core:dashboard"

# Cache pro opakovaně používaná geografická data (souborová – přežije restart serveru)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": Path(env("ROOFIQ_CACHE_DIR", BASE_DIR / ".cache")) / "django",
        "TIMEOUT": 60 * 60 * 24 * 7,
        "OPTIONS": {"MAX_ENTRIES": 5000},
    }
}

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "120/min"},
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "roofiq": {"handlers": ["console"], "level": env("ROOFIQ_LOG_LEVEL", "INFO"), "propagate": False},
        # Unhandled exceptions (HTTP 500) with traceback – visible in the container logs
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}

# ---------------------------------------------------------------------------
# RoofIQ – datové zdroje a parametry analýzy
# ---------------------------------------------------------------------------
ROOFIQ = {
    "OFFLINE": env_bool("ROOFIQ_OFFLINE", False),
    "HTTP_TIMEOUT": float(env("HTTP_TIMEOUT", "25")),
    "CUZK_RUIAN_URL": env("CUZK_RUIAN_URL", "https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer"),
    "CUZK_DMP_URL": env("CUZK_DMP_URL", "https://ags.cuzk.gov.cz/arcgis2/rest/services/dmp/ImageServer"),
    "CUZK_DMR_URL": env("CUZK_DMR_URL", "https://ags.cuzk.gov.cz/arcgis2/rest/services/dmr5g/ImageServer"),
    "CUZK_ORTOFOTO_URL": env("CUZK_ORTOFOTO_URL", "https://ags.cuzk.gov.cz/arcgis1/rest/services/ORTOFOTO/MapServer"),
    "CUZK_ORTOFOTO_TILES": env(
        "CUZK_ORTOFOTO_TILES",
        "https://ags.cuzk.gov.cz/arcgis1/rest/services/ORTOFOTO_WM/MapServer/tile/{z}/{y}/{x}",
    ),
    "CUZK_KM_WMS": env("CUZK_KM_WMS", "https://services.cuzk.gov.cz/wms/local-km-wms.asp"),
    "GEOCODER_URL": env("GEOCODER_URL", "https://nominatim.openstreetmap.org/search"),
    "GEOCODER_USER_AGENT": env("GEOCODER_USER_AGENT", "RoofIQ/1.0 (local development)"),
    "PVGIS_URL": env("PVGIS_URL", "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"),
    "PVGIS_ENABLED": env_bool("PVGIS_ENABLED", True),
    # Analýza střechy
    "DSM_RESOLUTION_M": 0.5,          # rozlišení DMP OK
    "SHADING_RADIUS_M": 60.0,         # dosah analýzy horizontu kolem budovy
    "FLAT_ROOF_MAX_SLOPE": 10.0,      # sklon pod touto hodnotou = plochá střecha
    "MIN_SEGMENT_AREA_M2": 4.0,
    # Výchozí parametry panelů (lze měnit v UI)
    "PANEL_DEFAULTS": {
        "panel_width_m": 1.134,
        "panel_height_m": 1.722,
        "panel_power_wp": 430,
        "panel_gap_m": 0.02,
        "edge_setback_m": 0.4,
        "system_loss_pct": 14.0,
        "flat_roof_tilt_deg": 15.0,
        "flat_roof_row_spacing_m": 0.8,
        "min_segment_score": 40,
    },
    # Váhy indexu RoofIQ Score (součet = 1)
    "SCORE_WEIGHTS": {
        "irradiation": 0.45,   # orientace + sklon -> relativní ozáření
        "shading": 0.25,
        "area": 0.20,
        "mounting": 0.10,      # vhodnost sklonu pro montáž
    },
    "SCORE_AREA_REFERENCE_M2": 25.0,  # plocha, od které je faktor plochy = 1
}

AI_PROVIDER = env("AI_PROVIDER", "anthropic").lower()
AI_MODEL = env("AI_MODEL", "claude-opus-5-5" if AI_PROVIDER == "anthropic" else "gpt-4o-mini")
PDF_FONT_PATH = env("PDF_FONT_PATH")
