"""Дополнительные заголовки безопасности (ЛЗ 12)."""

# Политика безопасности контента (CSP): браузер выполняет скрипты и грузит стили только
# с нашего сайта. Даже если в страницу попадёт чужой <script> (XSS), браузер его не запустит.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",   # в шаблонах есть небольшие style="..."
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",                 # формы можно отправлять только на наш сайт
    "frame-ancestors 'none'",             # сайт нельзя встроить в чужую страницу (clickjacking)
])


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response
