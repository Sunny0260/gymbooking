import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Читает необязательный файл .env (строки KEY=VALUE) в os.environ.
    Значения, уже заданные в окружении, не перезаписываются. Файл .env не попадает в Git."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv(BASE_DIR / ".env")


def env_bool(name, default):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# --- Безопасность: настройки берутся из окружения (ЛЗ 12) ---
# Для учебного запуска «из коробки» DEBUG включён. На боевом сервере задайте DJANGO_DEBUG=0:
# тогда обязательны собственный SECRET_KEY и список ALLOWED_HOSTS, а cookies и заголовки
# переключаются в защищённый режим (см. блок в конце файла).
DEBUG = env_bool("DJANGO_DEBUG", True)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Задайте переменную окружения DJANGO_SECRET_KEY (см. .env.example).")
    SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "bookings",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "bookings.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "bookings.context_processors.site_prefs",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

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
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = "Asia/Almaty"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

# --- Сессии и cookies (ЛЗ 8) ---
# Где хранятся данные сессии: в таблице django_session базы данных (значение по умолчанию).
# Браузеру отдаётся только случайный идентификатор в cookie «sessionid».
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_NAME = "sessionid"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14   # срок жизни сессии по умолчанию: 14 дней
SESSION_COOKIE_HTTPONLY = True           # JavaScript не видит cookie сессии (защита от XSS)
SESSION_COOKIE_SAMESITE = "Lax"          # cookie не отправляется с чужих сайтов при POST (защита от CSRF)
SESSION_COOKIE_SECURE = False            # на боевом сервере с HTTPS поставить True
SESSION_EXPIRE_AT_BROWSER_CLOSE = False  # по умолчанию сессия живёт SESSION_COOKIE_AGE; при входе без
                                         # «запомнить меня» срок меняется на «до закрытия браузера»
SESSION_SAVE_EVERY_REQUEST = False       # True продлевало бы сессию при каждом запросе
CSRF_COOKIE_SAMESITE = "Lax"

# --- Защита от перебора пароля (ЛЗ 12): см. bookings/throttle.py ---
LOGIN_MAX_ATTEMPTS = 5           # неудачных попыток входа ...
LOGIN_LOCKOUT_SECONDS = 5 * 60   # ... и вход блокируется на 5 минут (для пары «адрес + логин»)

# --- Защищённый режим для боевого сервера (DJANGO_DEBUG=0) ---
if not DEBUG:
    SESSION_COOKIE_SECURE = True               # cookie сессии только по HTTPS
    CSRF_COOKIE_SECURE = True                  # cookie CSRF только по HTTPS
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)  # http -> https
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365   # браузер запоминает: сайт только по HTTPS
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("DJANGO_BEHIND_PROXY", False) else None

# Всегда: браузеру запрещено «угадывать» тип файла и показывать сайт во фрейме чужих страниц.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_COOKIE_HTTPONLY = True   # формы получают токен из шаблона, JavaScript читать cookie не нужно
