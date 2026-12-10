"""Настройки проекта (ЛЗ 1, 4, 7, 8, 12).

Главное: что подключено (INSTALLED_APPS, MIDDLEWARE), где база данных, как работают сессии и cookies,
и какие меры безопасности включены.
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# --- Основные настройки безопасности (ЛЗ 12) ---
# DEBUG=True нужен только для учебного запуска: показывает подробные ошибки.
# На настоящем сервере его выключают, а SECRET_KEY хранят вне кода.
DEBUG = True
SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

# Подключённые приложения. «bookings» — наше; остальные встроены в Django
# (admin — админка, auth — пользователи, sessions — сессии, messages — всплывающие сообщения,
# staticfiles — CSS/JS).
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "bookings",
]

# Middleware — цепочка обработчиков, через которую проходит каждый запрос и ответ.
# Sessions -> сессии, Csrf -> защита от подделки запросов, Authentication -> request.user,
# XFrameOptions -> запрет показывать сайт во фрейме чужих страниц.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Главный файл маршрутов (он подключает bookings/urls.py).
ROOT_URLCONF = "config.urls"

# Шаблоны (HTML). APP_DIRS=True: Django ищет их в папке templates/ внутри приложений.
# context_processors — значения, доступные во всех шаблонах (request, user, messages, наши тема и корзина).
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

# База данных (ЛЗ 4): файл SQLite db.sqlite3 в корне проекта. Для боевого сервера обычно берут PostgreSQL.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Правила для паролей при регистрации (ЛЗ 7, 12): не похож на логин, не короче 8 символов,
# не из списка популярных, не только цифры.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Язык интерфейса, часовой пояс (USE_TZ=True — время в БД хранится в UTC, показывается местное).
LANGUAGE_CODE = "ru"
TIME_ZONE = "Asia/Almaty"
USE_I18N = True
USE_TZ = True

# Статические файлы (CSS, JS): лежат в bookings/static/ и отдаются по адресу /static/.
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Куда отправлять гостя, который открыл закрытую страницу, и куда — после входа и выхода.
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

# Браузеру запрещено «угадывать» тип файла и показывать сайт во фрейме чужих страниц.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_COOKIE_HTTPONLY = True   # формы получают токен из шаблона, JavaScript читать cookie не нужно
