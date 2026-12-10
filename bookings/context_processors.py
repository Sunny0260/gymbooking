from .prefs import get_cart, get_theme


def site_prefs(request):
    """Context processor (подключён в settings.TEMPLATES): значения из этой функции автоматически
    доступны в КАЖДОМ шаблоне, не нужно передавать их из каждого view.
    Делает тему (из cookie) и число выбранных броней (из сессии) доступными в любом шаблоне."""
    return {"theme": get_theme(request), "cart_count": len(get_cart(request))}
