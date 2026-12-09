from .prefs import get_cart, get_theme


def site_prefs(request):
    """Делает тему (из cookie) и число выбранных броней (из сессии) доступными в любом шаблоне."""
    return {"theme": get_theme(request), "cart_count": len(get_cart(request))}
