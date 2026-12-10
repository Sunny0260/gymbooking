"""Формы поиска, фильтрации и сортировки для всех списков.

Форма отправляется методом GET, поэтому адрес страницы можно скопировать, добавить в
закладки и пролистывать страницы, не теряя условий. Все значения проверяются формой;
для сортировки допускаются только ключи из белого списка SORTS (в order_by не попадает
ничего, что пришло из адресной строки).

Как читать файл (ЛЗ 10):
    1. ListFilterForm — основа: умеет проверить параметры и применить фильтры + сортировку.
    2. Дальше по одной форме на каждый список: слоты (посетитель и админ), брони (админ и
       «мои»), пользователи. В каждой: поля формы, словарь SORTS и метод filter().
    3. Использование во view:   form = ...FilterForm(request.GET);  page = paginate(request, form.apply(queryset))
"""
from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Count, F, Q, Value
from django.db.models.functions import Greatest
from django.utils import timezone

from .listing import search_q
from .models import Booking, TimeSlot

User = get_user_model()


# ---------- общие части ----------

def annotate_slots(queryset):
    """Добавляет к слотам booked_count (занято) и free_count (свободно) одним запросом к БД.
    Без этого на каждой карточке выполнялся бы отдельный запрос."""
    # annotate = «посчитать в SQL и добавить как поле каждой строке». Count(..., filter=Q(...))
    # считает только активные брони. Greatest(..., 0) не даёт числу уйти в минус.
    return queryset.annotate(
        booked_count=Count("bookings", filter=Q(bookings__status__in=Booking.ACTIVE_STATUSES))
    ).annotate(free_count=Greatest(F("capacity") - F("booked_count"), Value(0)))


def past_q(prefix=""):
    """Условие «занятие уже прошло» (prefix='slot__' для брони)."""
    now = timezone.localtime()
    # «Прошло» = дата раньше сегодняшней ИЛИ (дата сегодня И время конца уже наступило).
    # Q-объекты можно соединять: | это ИЛИ, & это И, ~ это НЕ.
    return Q(**{f"{prefix}date__lt": now.date()}) | Q(
        **{f"{prefix}date": now.date(), f"{prefix}end_time__lte": now.time()}
    )


def date_input():
    return forms.DateInput(attrs={"type": "date"})


class ListFilterForm(forms.Form):
    """Основа: умеет применять фильтры и сортировку к queryset."""

    SORTS = {}          # ключ -> (подпись в списке, поля для order_by). Это «белый список» сортировок.
    DEFAULT_SORT = ""   # ключ сортировки, если пользователь ничего не выбрал или прислал мусор

    sort = forms.ChoiceField(label="Сортировка", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sort"].choices = [(key, value[0]) for key, value in self.SORTS.items()]
        self.fields["sort"] = self.fields.pop("sort")  # «Сортировка» — последним полем

    @property
    def current_sort(self):
        """Выбранная сортировка. Если ключа нет в SORTS (например, подделан в адресе) — берём по умолчанию."""
        value = self.data.get("sort")
        return value if value in self.SORTS else self.DEFAULT_SORT

    @property
    def has_filters(self):
        """Заполнено ли хоть одно поле: нужно для кнопки «Сбросить» и текста «применены условия»."""
        return any(self.data.get(name) for name in self.fields)

    def filter(self, queryset):
        """Переопределяется в каждой форме: сужает queryset по cleaned_data."""
        return queryset

    def apply(self, queryset):
        """Фильтры (только если форма корректна) + сортировка."""
        if self.is_valid():  # если есть ошибки (например, неверная дата), фильтры не применяем
            queryset = self.filter(queryset)
        # В order_by попадают только поля из белого списка SORTS. Последнее поле (pk) делает порядок
        # однозначным: иначе при одинаковых значениях строки могли бы «прыгать» между страницами.
        return queryset.order_by(*self.SORTS[self.current_sort][1])

    def clean(self):
        """Проверка сразу нескольких полей: «дата по» не раньше «даты с»."""
        cleaned = super().clean()
        start, end = cleaned.get("date_from"), cleaned.get("date_to")
        if start and end and end < start:
            self.add_error("date_to", "Дата «по» не может быть раньше даты «с».")
        return cleaned


# ---------- слоты расписания ----------

class _SlotBase(ListFilterForm):
    q = forms.CharField(label="Поиск", required=False, max_length=50,
                        widget=forms.TextInput(attrs={"placeholder": "Название занятия"}))
    date_from = forms.DateField(label="Дата с", required=False, widget=date_input())
    date_to = forms.DateField(label="Дата по", required=False, widget=date_input())
    part = forms.ChoiceField(
        label="Время суток", required=False,
        choices=[("", "Любое"), ("morning", "Утро (до 12:00)"),
                 ("day", "День (12:00–17:00)"), ("evening", "Вечер (с 17:00)")],
    )

    def filter(self, queryset):
        d = self.cleaned_data
        if d["q"]:
            queryset = queryset.filter(search_q(d["q"], "title"))
        if d["date_from"]:
            queryset = queryset.filter(date__gte=d["date_from"])
        if d["date_to"]:
            queryset = queryset.filter(date__lte=d["date_to"])
        if d["part"] == "morning":
            queryset = queryset.filter(start_time__lt="12:00")
        elif d["part"] == "day":
            queryset = queryset.filter(start_time__gte="12:00", start_time__lt="17:00")
        elif d["part"] == "evening":
            queryset = queryset.filter(start_time__gte="17:00")
        return queryset


class PublicSlotFilterForm(_SlotBase):
    """Расписание для посетителей."""

    only_free = forms.BooleanField(label="Только со свободными местами", required=False)

    SORTS = {
        "date": ("По дате и времени", ("date", "start_time", "pk")),
        "free": ("Больше свободных мест", ("-free_count", "date", "start_time", "pk")),
        "title": ("По названию", ("title", "date", "start_time", "pk")),
    }
    DEFAULT_SORT = "date"

    def filter(self, queryset):
        queryset = super().filter(queryset)
        if self.cleaned_data["only_free"]:
            queryset = queryset.filter(free_count__gt=0)
        return queryset


class PanelSlotFilterForm(_SlotBase):
    """Расписание в панели администратора."""

    state = forms.ChoiceField(
        label="Показать", required=False,
        choices=[("", "Все"), ("upcoming", "Предстоящие"), ("past", "Прошедшие"),
                 ("open", "Открыты для записи"), ("closed", "Закрыты для записи")],
    )

    SORTS = {
        "date": ("Дата: сначала ранние", ("date", "start_time", "pk")),
        "date_desc": ("Дата: сначала поздние", ("-date", "-start_time", "-pk")),
        "title": ("По названию", ("title", "date", "start_time", "pk")),
        "busy": ("Больше занято мест", ("-booked_count", "date", "start_time", "pk")),
        "capacity": ("Больше вместимость", ("-capacity", "date", "start_time", "pk")),
    }
    DEFAULT_SORT = "date"

    def filter(self, queryset):
        queryset = super().filter(queryset)
        state = self.cleaned_data["state"]
        if state == "upcoming":
            queryset = queryset.exclude(past_q())
        elif state == "past":
            queryset = queryset.filter(past_q())
        elif state == "open":
            queryset = queryset.filter(is_active=True)
        elif state == "closed":
            queryset = queryset.filter(is_active=False)
        return queryset


# ---------- брони ----------

STATUS_CHOICES = [("", "Любой статус")] + Booking.STATUS_CHOICES


class PanelBookingFilterForm(ListFilterForm):
    """Заявки в панели администратора."""

    q = forms.CharField(label="Поиск", required=False, max_length=50,
                        widget=forms.TextInput(attrs={"placeholder": "Логин, email, занятие, комментарий"}))
    status = forms.ChoiceField(label="Статус", required=False, choices=STATUS_CHOICES)
    date_from = forms.DateField(label="Занятие с", required=False, widget=date_input())
    date_to = forms.DateField(label="Занятие по", required=False, widget=date_input())

    SORTS = {
        "created_desc": ("Сначала новые заявки", ("-created_at", "-pk")),
        "created_asc": ("Сначала старые заявки", ("created_at", "pk")),
        "slot": ("По дате занятия", ("slot__date", "slot__start_time", "pk")),
        "user": ("По логину", ("user__username", "-created_at", "pk")),
    }
    DEFAULT_SORT = "created_desc"

    def filter(self, queryset):
        d = self.cleaned_data
        if d["q"]:
            queryset = queryset.filter(
                search_q(d["q"], "user__username", "user__email", "slot__title", "comment")
            )
        if d["status"]:
            queryset = queryset.filter(status=d["status"])
        if d["date_from"]:
            queryset = queryset.filter(slot__date__gte=d["date_from"])
        if d["date_to"]:
            queryset = queryset.filter(slot__date__lte=d["date_to"])
        return queryset


class MyBookingFilterForm(ListFilterForm):
    """«Мои брони» у посетителя."""

    q = forms.CharField(label="Поиск", required=False, max_length=50,
                        widget=forms.TextInput(attrs={"placeholder": "Занятие или комментарий"}))
    status = forms.ChoiceField(label="Статус", required=False, choices=STATUS_CHOICES)
    when = forms.ChoiceField(
        label="Занятие", required=False,
        choices=[("", "Все"), ("upcoming", "Предстоящие"), ("past", "Прошедшие")],
    )

    SORTS = {
        "created_desc": ("Сначала новые заявки", ("-created_at", "-pk")),
        "slot": ("По дате занятия: ранние", ("slot__date", "slot__start_time", "pk")),
        "slot_desc": ("По дате занятия: поздние", ("-slot__date", "-slot__start_time", "-pk")),
    }
    DEFAULT_SORT = "created_desc"

    def filter(self, queryset):
        d = self.cleaned_data
        if d["q"]:
            queryset = queryset.filter(search_q(d["q"], "slot__title", "comment"))
        if d["status"]:
            queryset = queryset.filter(status=d["status"])
        if d["when"] == "upcoming":
            queryset = queryset.exclude(past_q("slot__"))
        elif d["when"] == "past":
            queryset = queryset.filter(past_q("slot__"))
        return queryset


# ---------- пользователи ----------

class UserFilterForm(ListFilterForm):
    """Пользователи в панели администратора."""

    q = forms.CharField(label="Поиск", required=False, max_length=50,
                        widget=forms.TextInput(attrs={"placeholder": "Логин, имя, email"}))
    role = forms.ChoiceField(
        label="Роль", required=False,
        choices=[("", "Все"), ("client", "Клиенты"), ("admin", "Администраторы")],
    )
    active = forms.ChoiceField(
        label="Доступ", required=False,
        choices=[("", "Все"), ("1", "Активные"), ("0", "Заблокированные")],
    )

    SORTS = {
        "username": ("По логину", ("username", "pk")),
        "newest": ("Сначала новые", ("-date_joined", "-pk")),
        "bookings": ("Больше активных броней", ("-active_bookings", "username", "pk")),
    }
    DEFAULT_SORT = "username"

    def filter(self, queryset):
        d = self.cleaned_data
        if d["q"]:
            queryset = queryset.filter(
                search_q(d["q"], "username", "first_name", "last_name", "email")
            )
        if d["role"] == "client":
            queryset = queryset.filter(is_staff=False)
        elif d["role"] == "admin":
            queryset = queryset.filter(is_staff=True)
        if d["active"]:
            queryset = queryset.filter(is_active=d["active"] == "1")
        return queryset
