import os
import secrets
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Variables opcionales desde un archivo .env (formato CLAVE=valor), sin dependencias extra.
_env = BASE_DIR / ".env"
if _env.exists():
    for _linea in _env.read_text(encoding="utf-8").splitlines():
        _clave, _sep, _valor = _linea.strip().partition("=")
        if _sep and not _clave.startswith("#"):
            os.environ.setdefault(_clave.strip(), _valor.strip().strip('"').strip("'"))


def _bool(nombre, defecto=False):
    return os.environ.get(nombre, "1" if defecto else "0").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def _lista(nombre, defecto=""):
    return [x.strip() for x in os.environ.get(nombre, defecto).split(",") if x.strip()]


PRUEBAS = "test" in sys.argv or "auditar" in sys.argv

# ---------------------------------------------------------------------------
# Seguridad básica (ver «Seguridad» en el README)
# ---------------------------------------------------------------------------
# DEBUG está APAGADO por defecto. Para desarrollar con páginas de error detalladas: DJANGO_DEBUG=1 en .env.
DEBUG = _bool("DJANGO_DEBUG", False)
HTTPS = _bool("DJANGO_HTTPS", False)              # actívalo detrás de HTTPS (producción)
CONFIAR_EN_PROXY = _bool("DJANGO_PROXY", False)   # sólo si hay un proxy inverso propio que pone X-Forwarded-For

# La clave secreta nunca vive en el código: variable de entorno o archivo local .secret_key (se crea solo, está en .gitignore).
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    _archivo_clave = BASE_DIR / ".secret_key"
    if not _archivo_clave.exists():
        _archivo_clave.write_text(secrets.token_urlsafe(64), encoding="utf-8")
        try:
            _archivo_clave.chmod(0o600)
        except OSError:
            pass
    SECRET_KEY = _archivo_clave.read_text(encoding="utf-8").strip()
if len(SECRET_KEY) < 40 or SECRET_KEY.startswith("django-insecure"):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY es demasiado corta o insegura (mínimo 40 caracteres aleatorios).")

ALLOWED_HOSTS = _lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1") + (["testserver"] if PRUEBAS else [])
CSRF_TRUSTED_ORIGINS = _lista("DJANGO_CSRF_ORIGINS")
if HTTPS and not DEBUG and ALLOWED_HOSTS in (["*"], []):
    raise ImproperlyConfigured("Define DJANGO_ALLOWED_HOSTS con tu dominio.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "diagnostico",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",   # sirve /static/ también con DEBUG apagado
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "diagnostico.seguridad.CabecerasSeguridad",     # CSP con nonce, Permissions-Policy, no-store
]

ROOT_URLCONF = "cafe_project.urls"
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
                "diagnostico.contexto.rol",
                "diagnostico.seguridad.contexto_csp",
            ],
        },
    },
]
WSGI_APPLICATION = "cafe_project.wsgi.application"

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

# Contraseñas: validadores de Django activos (mínimo 10 caracteres, no común, no numérica, no parecida al usuario)
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_ROOT.mkdir(exist_ok=True)
WHITENOISE_USE_FINDERS = True
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"    # las fotos NO se sirven como estáticos: pasan por diagnostico.seguridad.servir_media
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "panel"
LOGOUT_REDIRECT_URL = "login"

# Registro de usuarios nuevos: ciérralo (DJANGO_REGISTRO_ABIERTO=0) cuando ya estén creadas las cuentas.
REGISTRO_ABIERTO = _bool("DJANGO_REGISTRO_ABIERTO", True)
# Ruta del panel de administración; cámbiala en producción (p. ej. DJANGO_ADMIN_URL=panel-interno-x7k2/).
ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip("/") + "/"

# ---------------------------------------------------------------------------
# Sesiones, cookies, cabeceras y límites de carga
# ---------------------------------------------------------------------------
SESSION_COOKIE_AGE = int(os.environ.get("DJANGO_SESION_HORAS", "12")) * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False   # el JS de la app lee el token del formulario, no de la cookie; Django lo gestiona
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = HTTPS
SECURE_SSL_REDIRECT = HTTPS
SECURE_HSTS_SECONDS = 31536000 if HTTPS else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = HTTPS
SECURE_HSTS_PRELOAD = HTTPS
if CONFIAR_EN_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024       # cuerpo de la petición sin archivos
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024       # por encima se escribe a disco temporal
DATA_UPLOAD_MAX_NUMBER_FIELDS = 500

# Registro de eventos de seguridad (logins, bloqueos, accesos denegados) en logs/seguridad.log
(BASE_DIR / "logs").mkdir(exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(message)s"},
                   "servidor": {"()": "django.utils.log.ServerFormatter", "format": "[{server_time}] {message}", "style": "{"}},
    # «Broken pipe» = el navegador cerró la conexión antes de recibir la respuesta (cambió rápido de página): no es un error.
    "filters": {"sin_broken_pipe": {"()": "django.utils.log.CallbackFilter",
                                    "callback": lambda registro: "Broken pipe" not in registro.getMessage()}},
    "handlers": {
        "servidor": {"class": "logging.StreamHandler", "formatter": "servidor", "filters": ["sin_broken_pipe"]},
        # Al correr las pruebas no se escribe en los registros reales (simulan fallos y ataques a propósito).
        "archivo": {"class": "logging.NullHandler"} if PRUEBAS else
                   {"class": "logging.handlers.RotatingFileHandler", "filename": BASE_DIR / "logs" / "seguridad.log",
                    "maxBytes": 1_000_000, "backupCount": 5, "formatter": "simple", "encoding": "utf-8"},
        "consola": {"class": "logging.StreamHandler", "formatter": "simple"},
        # Errores 500 con su traza completa (con DEBUG=False Django no los muestra en ningún lado).
        "errores": {"class": "logging.NullHandler"} if PRUEBAS else
                   {"class": "logging.handlers.RotatingFileHandler", "filename": BASE_DIR / "logs" / "errores.log",
                    "maxBytes": 1_000_000, "backupCount": 3, "formatter": "simple", "encoding": "utf-8"},
    },
    "loggers": {
        "seguridad": {"handlers": ["archivo"] + ([] if PRUEBAS else ["consola"]), "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["errores"] + ([] if PRUEBAS else ["consola"]), "level": "ERROR", "propagate": False},
        "django.server": {"handlers": ["servidor"], "level": "INFO", "propagate": False},
        # Motivo de los rechazos CSRF (origen, referer o cookie), útil detrás de proxies.
        "django.security.csrf": {"handlers": ["consola"], "level": "WARNING", "propagate": False},
    },
}

# Intenta traer los precios oficiales del DANE cuando están vencidos y hay conexión (no se usa al correr pruebas).
PRECIOS_ACTUALIZACION_AUTOMATICA = not PRUEBAS
MODEL_PATH = BASE_DIR / "cafe_ai_efficientnet_b0_v3_best.pth"
MODEL_CAMPO_PATH = BASE_DIR / "cafe_ai_efficientnet_b2_campo_pro_best.pth"
# Modelo v4 (detector + ensamble YOLO11): carpeta con final_config.json, leaf_detector.pt y cls/s1_f0..f4.pt.
# Con CAFE_V4_TTA=0 se apaga el promedio de 8 vistas (más rápido en CPU; los niveles se calibraron con TTA).
MODEL_V4_DIR = Path(os.environ.get("CAFE_V4_DIR", BASE_DIR / "modelos_v4"))

# Búsqueda de direcciones (diagnostico/geocoding.py). Las claves son opcionales:
# sin ellas se usan Esri, Photon y Nominatim, que no requieren registro.
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
ARCGIS_API_KEY = os.environ.get("ARCGIS_API_KEY", "")
GEOCODER_PAIS = os.environ.get("GEOCODER_PAIS", "CO")  # vacío = todo el mundo
