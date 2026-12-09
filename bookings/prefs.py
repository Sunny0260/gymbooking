"""Общие константы и помощники для работы с сессией и cookies (ЛЗ 8)."""
from django.utils.http import url_has_allowed_host_and_scheme

# --- ключи сессии ---
CART_KEY = "cart"          # список id выбранных слотов (хранится в сессии на сервере)
VISITS_KEY = "visits"      # счётчик посещений главной страницы
NOTE_KEY = "demo_note"     # заметка для демо-страницы

# --- имена cookies ---
THEME_COOKIE = "theme"             # выбранная тема оформления
LAST_VISIT_COOKIE = "last_visit"   # время прошлого визита
DEMO_COOKIE = "demo_cookie"        # cookie для демо-страницы

THEMES = ("light", "dark")

# --- сроки жизни, секунды ---
HOUR = 60 * 60
MONTH = 60 * 60 * 24 * 30
YEAR = 60 * 60 * 24 * 365
REMEMBER_ME_AGE = 60 * 60 * 24 * 14   # «запомнить меня» = 14 дней


def get_theme(request):
    """Тема из cookie. Значение приходит от браузера, поэтому ему нельзя доверять:
    допускаем только известные варианты."""
    value = request.COOKIES.get(THEME_COOKIE)
    return value if value in THEMES else "light"


def get_cart(request):
    """Список выбранных слотов из сессии: список целых id слотов (с защитой от мусора)."""
    cart = request.session.get(CART_KEY, [])
    if not isinstance(cart, list):
        return []
    return [i for i in cart if isinstance(i, int)]


def safe_next(request, default="home"):
    """Безопасный адрес возврата из параметра next (защита от open redirect)."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return target if ok else default
