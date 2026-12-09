# Безопасность GymBook (ЛЗ 12)

Анализ учебного приложения на уязвимости и применённые защитные механизмы.
Каждая защита проверяется автотестами (`SecurityTests`, `LoginThrottleTests`, `AjaxTests` в `bookings/tests.py`).

## Таблица угроз

| Угроза | Как защищено | Где в коде | Тест |
|---|---|---|---|
| **XSS** (внедрение скрипта через комментарий, название слота, логин, поиск) | Шаблоны Django экранируют вывод автоматически; `\|safe` и `mark_safe` не используются; JavaScript выводит текст через `textContent`; **CSP** запрещает чужие и встроенные скрипты (`script-src 'self'`) | шаблоны, `middleware.py`, `static/bookings/js/app.js` | `test_xss_*`, `test_pages_have_no_inline_scripts_or_handlers`, `test_security_headers_present` |
| **SQL-инъекция** | Только Django ORM (параметризованные запросы), сырого SQL нет; поле сортировки берётся из белого списка `SORTS`; поля фильтров проверяются формами | `filters.py`, `listing.py` | `test_sql_injection_payloads_are_harmless` |
| **CSRF** (запрос от имени пользователя с чужого сайта) | `CsrfViewMiddleware`, `{% csrf_token %}` во всех POST-формах, AJAX отправляет токен в теле формы; cookie `SameSite=Lax`; CSP `form-action 'self'` | `settings.py`, шаблоны | `test_post_without_csrf_token_is_rejected`, `test_forms_contain_csrf_token` |
| **Подбор пароля** | После 5 неудачных попыток вход для пары «IP + логин» закрыт на 5 минут (ответ 429); пароль при блокировке не проверяется; счётчик сбрасывается после успешного входа; валидаторы пароля (длина, не из топа, не только цифры, не похож на логин) | `throttle.py`, `RememberLoginView`, `AUTH_PASSWORD_VALIDATORS` | `LoginThrottleTests`, `test_registration_password_rules_and_help_markup` |
| **Нарушение контроля доступа** (клиент вызывает действия администратора, чужие брони) | `@login_required`, `@staff_required`, `StaffRequiredMixin` (403 для клиента, редирект на вход для гостя); чужая бронь отменяется только через `get_object_or_404(..., user=request.user)`; нельзя удалить/заблокировать себя и суперпользователя; заблокированный пользователь теряет доступ сразу | `views.py` | `test_client_cannot_use_any_admin_action`, `test_anonymous_is_redirected_from_private_pages`, `test_cannot_cancel_someone_elses_booking`, `test_admin_cannot_delete_or_block_self_or_superuser`, `test_blocked_user_loses_access_immediately` |
| **Изменение данных через GET** | Все действия, меняющие данные, только `@require_POST` (GET -> 405) | `views.py` | `test_state_changing_urls_reject_get` |
| **Open redirect** (перенаправление на чужой сайт через `next`) | `url_has_allowed_host_and_scheme` | `prefs.safe_next` | `test_open_redirect_is_blocked` |
| **Clickjacking** (сайт во фрейме чужой страницы) | `X-Frame-Options: DENY` и CSP `frame-ancestors 'none'` | `settings.py`, `middleware.py` | `test_security_headers_present` |
| **Кража cookie сессии** | `HttpOnly` (JavaScript не видит), `SameSite=Lax`, при `DEBUG=0` ещё `Secure` + HSTS + редирект на HTTPS | `settings.py` | `test_session_and_csrf_cookie_flags` |
| **Подделка cookie** (тема, дата визита) | Значения из cookie проверяются, неизвестные отбрасываются | `prefs.py`, `views._parse_last_visit` | `CookieTests` |
| **Перерасход мест / двойная запись** (гонка запросов) | Транзакция + `select_for_update`, условное ограничение уникальности в БД | `views._try_book`, `models.Booking.Meta` | `UserFlowTests` |
| **Утечка секретов** | `SECRET_KEY` и `DEBUG` из окружения, `.env` в `.gitignore`; при `DEBUG=0` без ключа сайт не запустится | `settings.py`, `.env.example` | `manage.py check --deploy` |
| **Избыточные данные в запросах** | Ограничены длины: комментарий 200 символов (и на сервере), поиск 50, не более 5 слов в поиске | `views.py`, `filters.py`, `listing.py` | `test_comment_length_is_limited_on_server` |

## Заголовки ответа

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
Referrer-Policy: same-origin
Permissions-Policy: camera=(), microphone=(), geolocation=()
```

## Проверка перед запуском на боевом сервере

```
set DJANGO_DEBUG=0
set DJANGO_SECRET_KEY=<длинная случайная строка>
set DJANGO_ALLOWED_HOSTS=example.com
python manage.py check --deploy      # замечаний быть не должно
```

## Известные ограничения (честно)

- Счётчик попыток входа хранится в памяти процесса. При нескольких процессах сервера нужен общий кэш (Redis/БД).
- `style-src` разрешает встроенные `style="..."` (небольшие стили в шаблонах); скрипты встроенными быть не могут.
- Встроенная админка Django (`/django-admin/`) доступна только суперпользователю и использует собственные механизмы Django.
- Нет подтверждения email и двухфакторной аутентификации — для учебного проекта это вне объёма.
