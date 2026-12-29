"""Configuración validada, independiente de Django y comprobable sin BD."""
from pathlib import Path


def booleano(env, nombre, defecto=False):
    valor = env.get(nombre, str(defecto)).strip().lower()
    if valor in {"true", "1", "yes", "on"}:
        return True
    if valor in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"{nombre} debe ser True o False.")


def requerido(env, nombre):
    valor = env.get(nombre, "")
    if not valor.strip():
        raise ValueError(f"Falta configurar {nombre}.")
    return valor


def lista_env(env, nombre, defecto=""):
    return [x.strip() for x in env.get(nombre, defecto).split(",") if x.strip()]


def cargar_configuracion(env, base_dir):
    base_dir = Path(base_dir)
    entorno = env.get("DJANGO_ENV", "development").strip().lower()
    if entorno not in {"development", "production"}:
        raise ValueError("DJANGO_ENV debe ser development o production.")
    produccion = entorno == "production"
    debug = booleano(env, "DJANGO_DEBUG")
    if produccion and debug:
        raise ValueError("DJANGO_DEBUG no puede ser True en producción.")
    secret_key = requerido(env, "DJANGO_SECRET_KEY")
    if produccion and (len(secret_key) < 50 or len(set(secret_key)) < 5
                       or secret_key.startswith("django-insecure-")):
        raise ValueError("DJANGO_SECRET_KEY de producción debe ser una clave aleatoria robusta.")
    hosts = lista_env(env, "DJANGO_ALLOWED_HOSTS", "" if produccion else "localhost,127.0.0.1")
    origins = lista_env(env, "DJANGO_CSRF_TRUSTED_ORIGINS")
    if produccion and (not hosts or any("*" in h or h.startswith(".") for h in hosts)):
        raise ValueError("Configura DJANGO_ALLOWED_HOSTS con nombres explícitos, sin comodines.")
    if produccion and any(not o.startswith("https://") or "*" in o for o in origins):
        raise ValueError("Los orígenes CSRF de producción deben usar HTTPS sin comodines.")

    motor = env.get("DB_ENGINE", "sqlite").strip().lower()
    if motor == "sqlite":
        if produccion:
            raise ValueError("Producción requiere DB_ENGINE=postgresql.")
        database = {"ENGINE": "django.db.backends.sqlite3",
                    "NAME": base_dir / "db.sqlite3", "OPTIONS": {"timeout": 20}}
    elif motor == "postgresql":
        host = requerido(env, "DB_HOST").strip()
        sslmode = env.get("DB_SSLMODE", "verify-full" if produccion else "prefer").strip().lower()
        if sslmode not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
            raise ValueError("DB_SSLMODE inválido.")
        if produccion and sslmode != "verify-full":
            raise ValueError("PostgreSQL de producción requiere DB_SSLMODE=verify-full.")
        options = {"sslmode": sslmode, "connect_timeout": 10}
        rootcert = env.get("DB_SSLROOTCERT", "").strip()
        if rootcert:
            options["sslrootcert"] = rootcert
        if produccion and not rootcert:
            raise ValueError("Configura DB_SSLROOTCERT con las CA de confianza.")
        port = env.get("DB_PORT", "5432").strip()
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise ValueError("DB_PORT inválido.")
        database = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": requerido(env, "DB_NAME").strip(),
            "USER": requerido(env, "DB_USER").strip(),
            "PASSWORD": requerido(env, "DB_PASSWORD"),
            "HOST": host, "PORT": port,
            "OPTIONS": options,
            "CONN_MAX_AGE": 60 if produccion else 0,
            "CONN_HEALTH_CHECKS": produccion,
        }
    else:
        raise ValueError("DB_ENGINE debe ser sqlite o postgresql.")

    media_root = Path(env.get("DJANGO_MEDIA_ROOT") or base_dir / "media")
    if produccion and (not env.get("DJANGO_MEDIA_ROOT") or not media_root.is_absolute()):
        raise ValueError("Configura DJANGO_MEDIA_ROOT con una ruta absoluta persistente.")
    proxy = booleano(env, "DJANGO_TRUST_PROXY")
    return {
        "PRODUCTION": produccion,
        "SECRET_KEY": secret_key, "DEBUG": debug,
        "ALLOWED_HOSTS": hosts, "CSRF_TRUSTED_ORIGINS": origins,
        "DATABASES": {"default": database},
        "MEDIA_ROOT": media_root,
        # Sólo se confía en X-Forwarded-Proto tras verificar el proxy.
        "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https") if produccion and proxy else None,
        "SECURE_SSL_REDIRECT": produccion,
        "SESSION_COOKIE_SECURE": produccion,
        "CSRF_COOKIE_SECURE": produccion,
        "SECURE_HSTS_SECONDS": 300 if produccion else 0,
        "SECURE_HSTS_INCLUDE_SUBDOMAINS": False,
        "SECURE_HSTS_PRELOAD": False,
    }
