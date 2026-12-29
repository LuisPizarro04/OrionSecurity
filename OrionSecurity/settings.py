"""
Django settings for OrionSecurity.

Plataforma de gestión de seguridad y control de acceso.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from django.core.exceptions import ImproperlyConfigured
from .configuracion_entorno import cargar_configuracion

# ==========================================================
# CONFIGURACIÓN BASE
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# ==========================================================
# SEGURIDAD
# ==========================================================

try:
    _config = cargar_configuracion(os.environ, BASE_DIR)
except ValueError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

# Sólo valores de configuración validados; no se registran secretos.
globals().update(_config)

# ==========================================================
# APLICACIONES
# ==========================================================

INSTALLED_APPS = [
    # Django Unfold
    "OrionSecurity.admin_site.OrionUnfoldConfig",

    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party applications
    "rest_framework",
    "rest_framework.authtoken",

    # OrionSecurity applications
    "users",
    "guardias",
    "turnos",
    "acceso_obra",
    "libro_novedades",
    "notificaciones",
    "api",
]

# ==========================================================
# MIDDLEWARE
# ==========================================================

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

# ==========================================================
# URLS Y TEMPLATES
# ==========================================================

ROOT_URLCONF = "OrionSecurity.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "OrionSecurity.wsgi.application"

# ==========================================================
# BASE DE DATOS
# ==========================================================

# DATABASES se define en cargar_configuracion.


# ==========================================================
# AUTENTICACIÓN Y CONTRASEÑAS
# ==========================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

# ==========================================================
# INTERNACIONALIZACIÓN
# ==========================================================

LANGUAGE_CODE = "es-cl"

TIME_ZONE = "America/Santiago"

USE_I18N = True

USE_TZ = True

# ==========================================================
# ARCHIVOS ESTÁTICOS
# ==========================================================

STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

if PRODUCTION:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

STATICFILES_DIRS = [
    BASE_DIR / "static",
] if (BASE_DIR / "static").exists() else []

# ==========================================================
# ARCHIVOS MULTIMEDIA
# ==========================================================

MEDIA_URL = "/media/"

# MEDIA_ROOT se define en cargar_configuracion.


# ==========================================================
# DJANGO REST FRAMEWORK
# ==========================================================

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

# ==========================================================
# DJANGO UNFOLD
# ==========================================================

UNFOLD = {
    "DASHBOARD_CALLBACK": "acceso_obra.dashboard.dashboard_callback",
    "SITE_TITLE": "OrionSecurity",
    "SITE_HEADER": "OrionSecurity",
    "SITE_SUBHEADER": "Gestión de seguridad y control de acceso",
    "SITE_SYMBOL": "shield",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "BORDER_RADIUS": "8px",
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": "OrionSecurity.navegacion.menu_admin",
    },
    "COLORS": {
        "primary": {
            "50": "#eff6ff",
            "100": "#dbeafe",
            "200": "#bfdbfe",
            "300": "#93b4fd",
            "400": "#6093f5",
            "500": "#3b76e8",
            "600": "#2856c6",
            "700": "#1745ad",
            "800": "#153889",
            "900": "#142d66",
            "950": "#142238",
        },
    },
}

# ==========================================================
# WHATSAPP CLOUD API - MARINA
# ==========================================================

WHATSAPP_ACCESS_TOKEN = os.getenv(
    "WHATSAPP_ACCESS_TOKEN", ""
)

WHATSAPP_PHONE_NUMBER_ID = os.getenv(
    "WHATSAPP_PHONE_NUMBER_ID", ""
)

WHATSAPP_API_VERSION = os.getenv(
    "WHATSAPP_API_VERSION", ""
)

WHATSAPP_TEMPLATE_QR = os.getenv(
    "WHATSAPP_TEMPLATE_QR", "orion_autorizacion_acceso"
)

WHATSAPP_TEMPLATE_LANGUAGE = os.getenv(
    "WHATSAPP_TEMPLATE_LANGUAGE", "es"
)

# ==========================================================
# CONFIGURACIÓN GENERAL
# ==========================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# OrionSecurity -> Marina (n8n). El modo real debe habilitarse explícitamente.
ORION_WHATSAPP_WEBHOOK_URL = os.getenv("ORION_WHATSAPP_WEBHOOK_URL", "").strip()
ORION_WHATSAPP_API_KEY = os.getenv("ORION_WHATSAPP_API_KEY", "").strip()
ORION_WHATSAPP_REAL_ENABLED = os.getenv("ORION_WHATSAPP_REAL_ENABLED", "False").lower() == "true"
