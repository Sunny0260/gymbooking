from datetime import datetime
from functools import wraps
from urllib.parse import quote, unquote

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, UpdateView

from .filters import (
    MyBookingFilterForm, PanelBookingFilterForm, PanelSlotFilterForm, PublicSlotFilterForm,
    UserFilterForm, annotate_slots,
)
from .forms import RegisterForm, RememberLoginForm, SlotForm
from . import throttle
from .listing import paginate
from .models import Booking, TimeSlot
from .prefs import (
    CART_KEY, DEMO_COOKIE, HOUR, LAST_VISIT_COOKIE, MONTH, NOTE_KEY, REMEMBER_ME_AGE,
    THEME_COOKIE, THEMES, VISITS_KEY, YEAR, get_cart, safe_next,
)

User = get_user_model()


# ---------- helpers ----------

def staff_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def wants_json(request):
    """AJAX-запрос: наш JavaScript (static/bookings/js/app.js) добавляет этот заголовок.
    Обычная отправка формы без JavaScript его не содержит и получает редирект, как раньше."""
    return request.headers.get("X-Requested-With") == "fetch"


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_staff


# ---------- публичная часть ----------

def _open_slots(now):
    """Открытые будущие слоты (с посчитанным числом занятых мест)."""
    return annotate_slots(
        TimeSlot.objects.filter(is_active=True, date__gte=now.date()).exclude(
            date=now.date(), end_time__lte=now.time()
        )
    )


def _slot_card_context(request):
    """Что нужно карточкам слотов: на что я уже записан и что выбрано в сессии."""
    my_ids = set()
    if request.user.is_authenticated:
        my_ids = set(
            Booking.objects.filter(
                user=request.user, status__in=Booking.ACTIVE_STATUSES
            ).values_list("slot_id", flat=True)
        )
    return {"my_ids": my_ids, "cart_ids": set(get_cart(request))}


def home(request):
    """Главное меню: разделы сайта и ближайшие тренировки."""
    now = timezone.localtime()
    upcoming = _open_slots(now).order_by("date", "start_time", "pk")[:6]

    # СЕССИЯ: счётчик посещений хранится на сервере, привязан к браузеру через cookie sessionid
    request.session[VISITS_KEY] = request.session.get(VISITS_KEY, 0) + 1

    # COOKIE: время прошлого визита читаем из cookie браузера. Значению доверять нельзя —
    # пользователь может его изменить, поэтому разбираем с проверкой.
    last_visit = _parse_last_visit(request.COOKIES.get(LAST_VISIT_COOKIE))

    response = render(
        request,
        "bookings/home.html",
        {
            "upcoming": upcoming,
            "group_by_date": False,  # в карточке показываем дату
            "visits": request.session[VISITS_KEY],
            "last_visit": last_visit,
            **_slot_card_context(request),
        },
    )
    # COOKIE: записываем время текущего визита на 30 дней
    response.set_cookie(
        LAST_VISIT_COOKIE, now.strftime("%Y-%m-%dT%H:%M"), max_age=MONTH, samesite="Lax"
    )
    return response


def schedule(request):
    """Расписание тренировок: все предстоящие занятия по страницам, по дням."""
    now = timezone.localtime()
    page = paginate(
        request, _open_slots(now).order_by("date", "start_time", "pk"), per_page=12
    )
    return render(
        request,
        "bookings/schedule.html",
        {"slots": page, "page_obj": page, "group_by_date": True, **_slot_card_context(request)},
    )


def search_slots(request):
    """Страница поиска: поиск, фильтры и сортировка расписания."""
    form = PublicSlotFilterForm(request.GET)
    page = paginate(request, form.apply(_open_slots(timezone.localtime())), per_page=12)
    # «Живой поиск»: JavaScript запрашивает только блок с результатами, без шапки и формы
    template = "bookings/_search_results.html" if wants_json(request) else "bookings/search.html"
    return render(
        request,
        template,
        {
            "slots": page,
            "page_obj": page,
            "form": form,
            "total": page.paginator.count,
            "group_by_date": False,  # на странице поиска карточки идут сеткой, дата показана в самой карточке
            **_slot_card_context(request),
        },
    )


def _parse_last_visit(raw):
    try:
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M") if raw else None
    except ValueError:
        return None


def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Регистрация прошла успешно. Добро пожаловать!")
        return redirect("home")
    return render(request, "registration/register.html", {"form": form})


@login_required
@require_POST
def book_slot(request, pk):
    get_object_or_404(TimeSlot, pk=pk)
    level, text = _try_book(request.user, pk, request.POST.get("comment", ""))
    if wants_json(request):
        slot = annotate_slots(TimeSlot.objects.filter(pk=pk)).first()
        return JsonResponse({
            "ok": level == "success", "level": level, "message": text,
            "slot": {"id": pk, "free": slot.free_places, "capacity": slot.capacity},
        })
    messages.add_message(request, getattr(messages, level.upper()), text)
    return redirect("home")


def _try_book(user, slot_pk, comment=""):
    """Пытается записать пользователя на слот. Возвращает (уровень сообщения, текст).
    Используется и обычной записью, и оформлением выбранных броней."""
    with transaction.atomic():
        slot = TimeSlot.objects.select_for_update().filter(pk=slot_pk).first()
        if slot is None:
            return "error", "Слот не найден."
        if not slot.is_active or slot.is_past:
            return "error", "Этот слот недоступен для записи."
        if Booking.objects.filter(
            user=user, slot=slot, status__in=Booking.ACTIVE_STATUSES
        ).exists():
            return "warning", "Вы уже записаны на это занятие."
        if slot.free_places <= 0:
            return "error", "Свободных мест не осталось."
        Booking.objects.create(user=user, slot=slot, comment=comment[:200])
    return "success", "Заявка отправлена. Ожидайте подтверждения администратора."


@login_required
def my_bookings(request):
    base = Booking.objects.filter(user=request.user).select_related("slot")
    form = MyBookingFilterForm(request.GET)
    page = paginate(request, form.apply(base), per_page=10)
    return render(
        request,
        "bookings/my_bookings.html",
        {"bookings": page, "page_obj": page, "form": form, "total": page.paginator.count},
    )


@login_required
@require_POST
def cancel_booking(request, pk):
    booking = get_object_or_404(Booking, pk=pk, user=request.user)
    if booking.is_active:
        booking.status = Booking.CANCELLED
        booking.save(update_fields=["status"])
        level, text = "success", "Бронирование отменено."
    else:
        level, text = "warning", "Эту бронь уже нельзя отменить."
    if wants_json(request):
        return JsonResponse({
            "ok": level == "success", "level": level, "message": text,
            "booking": {"id": booking.pk, "status": booking.status, "label": booking.get_status_display()},
        })
    messages.add_message(request, getattr(messages, level.upper()), text)
    return redirect("my_bookings")


# ---------- панель администратора ----------

@staff_required
def panel_dashboard(request):
    context = {
        "slots_count": TimeSlot.objects.count(),
        "pending_count": Booking.objects.filter(status=Booking.PENDING).count(),
        "confirmed_count": Booking.objects.filter(status=Booking.CONFIRMED).count(),
        "users_count": User.objects.filter(is_staff=False).count(),
        "latest_pending": Booking.objects.filter(status=Booking.PENDING).select_related("user", "slot")[:5],
    }
    return render(request, "panel/dashboard.html", context)


@staff_required
def panel_slots(request):
    form = PanelSlotFilterForm(request.GET)
    page = paginate(request, form.apply(annotate_slots(TimeSlot.objects.all())), per_page=15)
    return render(
        request,
        "panel/slot_list.html",
        {"slots": page, "page_obj": page, "form": form, "total": page.paginator.count},
    )


class SlotCreateView(StaffRequiredMixin, CreateView):
    model = TimeSlot
    form_class = SlotForm
    template_name = "panel/slot_form.html"
    success_url = reverse_lazy("panel_slots")

    def form_valid(self, form):
        messages.success(self.request, "Слот добавлен.")
        return super().form_valid(form)


class SlotUpdateView(StaffRequiredMixin, UpdateView):
    model = TimeSlot
    form_class = SlotForm
    template_name = "panel/slot_form.html"
    success_url = reverse_lazy("panel_slots")

    def form_valid(self, form):
        messages.success(self.request, "Слот обновлён.")
        return super().form_valid(form)


class SlotDeleteView(StaffRequiredMixin, DeleteView):
    model = TimeSlot
    template_name = "panel/slot_confirm_delete.html"
    success_url = reverse_lazy("panel_slots")

    def form_valid(self, form):
        messages.success(self.request, "Слот удалён вместе с заявками на него.")
        return super().form_valid(form)


@staff_required
def panel_bookings(request):
    form = PanelBookingFilterForm(request.GET)
    page = paginate(request, form.apply(Booking.objects.select_related("user", "slot")), per_page=15)
    return render(
        request,
        "panel/booking_list.html",
        {"bookings": page, "page_obj": page, "form": form, "total": page.paginator.count},
    )


@staff_required
@require_POST
def panel_booking_status(request, pk):
    booking = get_object_or_404(Booking, pk=pk)
    new_status = request.POST.get("status")
    if new_status not in (Booking.CONFIRMED, Booking.REJECTED):
        level, text = "error", "Недопустимый статус."
    elif booking.status == Booking.CANCELLED:
        level, text = "warning", "Заявка уже отменена пользователем."
    else:
        booking.status = new_status
        booking.save(update_fields=["status"])
        level, text = "success", f"Статус заявки: {booking.get_status_display().lower()}."
    if wants_json(request):
        return JsonResponse({
            "ok": level == "success", "level": level, "message": text,
            "booking": {"id": booking.pk, "status": booking.status, "label": booking.get_status_display()},
        }, status=400 if level == "error" else 200)
    messages.add_message(request, getattr(messages, level.upper()), text)
    return redirect(safe_next(request, "panel_bookings"))


@staff_required
def panel_users(request):
    base = User.objects.annotate(
        active_bookings=Count("bookings", filter=Q(bookings__status__in=Booking.ACTIVE_STATUSES))
    )
    form = UserFilterForm(request.GET)
    page = paginate(request, form.apply(base), per_page=15)
    return render(
        request,
        "panel/user_list.html",
        {"users": page, "page_obj": page, "form": form, "total": page.paginator.count},
    )


@staff_required
@require_POST
def panel_user_toggle(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user or user.is_superuser:
        messages.error(request, "Этого пользователя нельзя заблокировать.")
    else:
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        messages.success(
            request, f"Пользователь {user.username} {'разблокирован' if user.is_active else 'заблокирован'}."
        )
    return redirect("panel_users")


@staff_required
@require_POST
def panel_user_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user or user.is_superuser:
        messages.error(request, "Этого пользователя нельзя удалить.")
    else:
        user.delete()
        messages.success(request, "Пользователь удалён.")
    return redirect("panel_users")


# =====================================================================
#  ЛЗ 8. Сессии и cookies
# =====================================================================

# ---------- «Запомнить меня» при входе: срок жизни сессии ----------

class RememberLoginView(LoginView):
    """Вход с флажком «Запомнить меня».

    - флажок отмечен  -> сессия живёт 14 дней (cookie с датой окончания);
    - флажок не отмечен -> сессия «до закрытия браузера» (cookie без срока).
    """

    authentication_form = RememberLoginForm

    def post(self, request, *args, **kwargs):
        # Защита от подбора пароля: после нескольких неудач вход временно закрыт
        username = request.POST.get("username", "")
        if throttle.is_locked(request, username):
            # пароль даже не проверяем: ответ одинаков, правильный он или нет
            messages.error(request, "Слишком много неудачных попыток входа. Подождите несколько минут.")
            return self.render_to_response(self.get_context_data(form=self.get_form_class()(request)), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        throttle.register_failure(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)

    def form_valid(self, form):
        throttle.reset(self.request, self.request.POST.get("username", ""))
        response = super().form_valid(form)  # здесь пользователь входит, создаётся сессия
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(REMEMBER_ME_AGE)
        else:
            self.request.session.set_expiry(0)
        return response


# ---------- Выбранные брони (корзина слотов): данные в СЕССИИ ----------

@require_POST
def cart_add(request, pk):
    slot = get_object_or_404(TimeSlot, pk=pk)
    cart = get_cart(request)
    if not slot.is_active or slot.is_past:
        level, text = "error", "Этот слот недоступен для записи."
    elif slot.pk in cart:
        level, text = "info", "Слот уже выбран."
    elif request.user.is_authenticated and Booking.objects.filter(
        user=request.user, slot=slot, status__in=Booking.ACTIVE_STATUSES
    ).exists():
        level, text = "warning", "Вы уже записаны на это занятие."
    else:
        # Присваиваем НОВЫЙ список: так Django замечает, что сессию нужно сохранить.
        request.session[CART_KEY] = cart + [slot.pk]
        level, text = "success", f"Слот выбран: {slot}."
    if wants_json(request):
        return JsonResponse({
            "ok": level in ("success", "info"), "level": level, "message": text,
            "cart_count": len(get_cart(request)),
        })
    messages.add_message(request, getattr(messages, level.upper()), text)
    return redirect(safe_next(request))


@require_POST
def cart_remove(request, pk):
    request.session[CART_KEY] = [i for i in get_cart(request) if i != pk]
    messages.success(request, "Слот убран из выбранных.")
    return redirect("cart")


@require_POST
def cart_clear(request):
    request.session.pop(CART_KEY, None)
    messages.success(request, "Список выбранных очищен.")
    return redirect("cart")


def cart_view(request):
    ids = get_cart(request)
    slots = TimeSlot.objects.filter(pk__in=ids)
    return render(request, "bookings/cart.html", {"slots": slots})


@login_required
@require_POST
def cart_checkout(request):
    """Оформляет все выбранные слоты одной операцией и очищает список."""
    ids = get_cart(request)
    if not ids:
        messages.warning(request, "Нет выбранных броней.")
        return redirect("cart")
    done = 0
    problems = []
    for pk in ids:
        level, text = _try_book(request.user, pk)
        if level == "success":
            done += 1
        else:
            slot = TimeSlot.objects.filter(pk=pk).first()
            problems.append(f"{slot if slot else 'Слот №%s' % pk}: {text}")
    request.session.pop(CART_KEY, None)
    if done:
        messages.success(request, f"Оформлено заявок: {done}. Ожидайте подтверждения администратора.")
    for line in problems:
        messages.error(request, line)
    return redirect("my_bookings" if done else "cart")


# ---------- Тема оформления: данные в COOKIE ----------

@require_POST
def set_theme(request):
    theme = request.POST.get("theme")
    response = redirect(safe_next(request))
    if theme in THEMES:
        # max_age — срок жизни в секундах; samesite="Lax" — не отправлять с чужих сайтов
        response.set_cookie(THEME_COOKIE, theme, max_age=YEAR, samesite="Lax")
    else:
        messages.error(request, "Неизвестная тема оформления.")
    return response


# ---------- Демо-страница: что лежит в сессии и cookies ----------

def session_demo(request):
    session = request.session
    demo_value = request.COOKIES.get(DEMO_COOKIE)

    # срок жизни сессии простым текстом
    if session.get_expire_at_browser_close():
        expiry_text = "до закрытия браузера"
    else:
        expiry_text = f"примерно {round(session.get_expiry_age() / 86400)} дн."

    # только cookies нашего приложения: (имя, значение, зачем нужна)
    cookie_rows = [
        ("theme", request.COOKIES.get(THEME_COOKIE), "тема оформления"),
        ("last_visit", request.COOKIES.get(LAST_VISIT_COOKIE), "время прошлого визита"),
        ("demo_cookie", unquote(demo_value) if demo_value else None, "заметка из формы ниже"),
    ]

    return render(
        request,
        "bookings/session_demo.html",
        {
            "visits": session.get(VISITS_KEY, 0),
            "note": session.get(NOTE_KEY),
            "expiry_text": expiry_text,
            "cookie_rows": cookie_rows,
        },
    )


@require_POST
def session_demo_action(request):
    action = request.POST.get("action")
    response = redirect("session_demo")

    if action == "set":
        note = request.POST.get("note", "").strip()[:100]
        if not note:
            messages.warning(request, "Введите текст заметки.")
            return response
        request.session[NOTE_KEY] = note                      # в сессию (на сервере)
        response.set_cookie(                                  # и в cookie (в браузере)
            DEMO_COOKIE, quote(note, safe=""), max_age=HOUR, samesite="Lax"
        )
        messages.success(request, "Заметка записана в сессию и в cookie на 1 час.")
    elif action == "clear":
        request.session.pop(NOTE_KEY, None)
        response.delete_cookie(DEMO_COOKIE)
        messages.success(request, "Заметка удалена из сессии и из cookie.")
    else:
        messages.error(request, "Неизвестное действие.")
    return response
