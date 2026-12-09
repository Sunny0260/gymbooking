# GymBook — система бронирования спортивного зала

Веб-приложение на **Python + Django** (SQLite). Посетители регистрируются, выбирают время занятия и оформляют бронь; администратор управляет расписанием, заявками и пользователями.

## Возможности

**Посетитель**
- регистрация, вход («запомнить меня»), выход;
- главное меню, расписание тренировок по дням (постранично);
- поиск, фильтры и сортировка по расписанию («живой поиск» без перезагрузки);
- запись на занятие и отмена брони без перезагрузки страницы;
- «Выбранные брони» (корзина слотов в сессии), «Мои брони» с фильтрами;
- тёмная/светлая тема (cookie).

**Администратор** (`/panel/`)
- расписание: создание, изменение, удаление слотов (CRUD);
- заявки: подтверждение и отклонение без перезагрузки, поиск/фильтры/сортировка;
- пользователи: поиск, фильтры, блокировка, удаление.

**Правила бронирования:** нельзя записаться дважды на один слот; нельзя превысить вместимость; прошедшие и закрытые слоты недоступны; отменённые и отклонённые заявки освобождают место.

## Быстрый запуск

Требуется Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo        # админ admin / admin12345 и расписание на 14 дней
python manage.py runserver
```

Открыть: <http://127.0.0.1:8000/>. Администратор: `admin` / `admin12345` (меню «Панель администратора»).

Пересоздать демо-расписание: `python manage.py seed_demo --reset` (старые слоты и заявки на них удалятся).

## Конфигурация

Настройки берутся из переменных окружения или файла `.env` (образец — `.env.example`).

| Переменная | Значение по умолчанию | Назначение |
|---|---|---|
| `DJANGO_DEBUG` | `1` | `0` — боевой режим (защищённые cookie, HTTPS, HSTS) |
| `DJANGO_SECRET_KEY` | — | обязателен при `DJANGO_DEBUG=0` |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | допустимые адреса сайта |
| `DJANGO_SSL_REDIRECT` | `1` | только при `DEBUG=0` |
| `DJANGO_BEHIND_PROXY` | `0` | `1`, если перед Django стоит прокси с `X-Forwarded-Proto` |

Проверка боевых настроек: `python manage.py check --deploy`.

## Тесты

```bash
python manage.py test                       # 102 теста
pip install -r requirements-dev.txt
coverage run --source=bookings,config manage.py test
coverage report --omit="*/migrations/*,*/tests.py"      # покрытие около 97 %
```

Тесты охватывают пользовательские сценарии (регистрация, запись, отмена), правила бронирования, роли и доступ, сессии и cookies, поиск/фильтры/сортировку/пагинацию, AJAX-ответы, защиту от XSS/SQL-инъекций/CSRF, блокировку перебора пароля, команду `seed_demo`.

## Соответствие лабораторным работам

| ЛЗ | Тема | Где в проекте |
|---|---|---|
| 1–2 | Первое приложение, маршруты, представления, шаблоны | `config/`, `bookings/urls.py`, `views.py`, `templates/` |
| 3 | Единая структура интерфейса, наследование шаблонов | `templates/base.html`, `panel/base_panel.html` |
| 4 | Проектирование БД | `models.py` (`TimeSlot`, `Booking`), `migrations/0001_initial.py` |
| 5 | CRUD через ORM | `views.py`: `SlotCreateView`, `SlotUpdateView`, `SlotDeleteView`, панель |
| 6 | Формы и валидация | `forms.py` (`ModelForm`, `UserCreationForm`), `models.TimeSlot.clean`, `filters.py` |
| 7 | Аутентификация и роли | регистрация/вход, `staff_required`, `StaffRequiredMixin`, блокировка пользователей |
| 8 | Сессии и cookies | `prefs.py`, корзина в сессии, тема и `last_visit` в cookie, страница `/session-demo/` |
| 9 | Динамические компоненты и события | `static/bookings/js/app.js`: счётчик символов, подтверждения, уведомления |
| 10 | Отображение, поиск, фильтрация, сортировка, пагинация | `filters.py`, `listing.py`, `/schedule/`, `/search/`, списки панели |
| 11 | Fetch/AJAX без перезагрузки | `app.js` + JSON-ответы в `views.py` (`wants_json`), живой поиск |
| 12 | Безопасность | `SECURITY.md`, `middleware.py` (CSP), `throttle.py`, `settings.py` |
| 13 | Тестирование | `bookings/tests.py`, покрытие ~97 % |
| 14 | Git, ветки, слияние | `GIT_WORKFLOW.md`, история коммитов (`git log --graph`) |
| 15 | Документация, конфигурация, запуск, демонстрация | этот файл, `.env.example`, `DEMO.md` |

## Структура проекта

```
config/                        настройки, корневые маршруты
bookings/
  models.py                    TimeSlot, Booking
  views.py                     страницы, панель администратора, AJAX-ответы
  forms.py                     регистрация, вход, форма слота
  filters.py                   формы поиска/фильтров/сортировки списков
  listing.py                   поиск по полям, пагинация
  prefs.py, context_processors.py   сессия и cookies
  middleware.py                CSP и заголовки безопасности
  throttle.py                  ограничение попыток входа
  static/bookings/css|js/      стили и клиентский скрипт
  templates/                   base.html, bookings/, panel/, registration/
  management/commands/seed_demo.py   демо-данные
  tests.py                     автотесты
SECURITY.md  GIT_WORKFLOW.md  DEMO.md  .env.example
```

## База данных

| Таблица | Поля |
|---|---|
| `auth_user` (встроенная) | username, email, first_name, password, is_staff, is_active |
| `bookings_timeslot` | title, date, start_time, end_time, capacity, is_active |
| `bookings_booking` | user → User, slot → TimeSlot, status, comment, created_at |

Связи: один пользователь — много броней; один слот — много броней. Условное ограничение уникальности не даёт создать вторую активную бронь пользователя на тот же слот.

## Основные адреса

| Адрес | Что это |
|---|---|
| `/` | главное меню и ближайшие тренировки |
| `/schedule/` | расписание по дням, постранично |
| `/search/` | поиск, фильтры, сортировка |
| `/my/` | мои брони |
| `/cart/` | выбранные брони (сессия) |
| `/session-demo/` | что лежит в сессии и cookies |
| `/panel/` | панель администратора (`slots/`, `bookings/`, `users/`) |
| `/django-admin/` | встроенная админка Django |

Подробнее о защите — в `SECURITY.md`; о порядке работы с Git — в `GIT_WORKFLOW.md`; сценарий показа проекта — в `DEMO.md`.
