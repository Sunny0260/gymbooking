"""Ограничение числа неудачных попыток входа (защита от подбора пароля, ЛЗ 12).

Счётчик хранится в кэше Django (по умолчанию — в памяти процесса) и привязан к паре
«IP-адрес + логин»: подбор пароля к чужому логину с одного адреса быстро упирается в блокировку,
а настоящий владелец с другого адреса не страдает. Успешный вход счётчик сбрасывает.
"""
from django.conf import settings
from django.core.cache import cache


def _key(request, username):
    # REMOTE_ADDR, а не X-Forwarded-For: заголовок может подделать любой клиент.
    ip = request.META.get("REMOTE_ADDR", "")
    return f"login-fail:{ip}:{(username or '').strip().lower()[:150]}"


def is_locked(request, username):
    return cache.get(_key(request, username), 0) >= settings.LOGIN_MAX_ATTEMPTS


def register_failure(request, username):
    key = _key(request, username)
    cache.add(key, 0, settings.LOGIN_LOCKOUT_SECONDS)
    try:
        cache.incr(key)
    except ValueError:  # ключ успел истечь
        cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)


def reset(request, username):
    cache.delete(_key(request, username))
