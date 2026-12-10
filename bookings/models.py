"""Модели = таблицы базы данных (ЛЗ 4 и 5).

Django ORM превращает класс в таблицу, а поле класса — в столбец. SQL писать не нужно:
TimeSlot.objects.filter(...) сам формирует запрос.

Связи между таблицами:
    User (встроенная таблица Django) 1 ──── * Booking * ──── 1 TimeSlot
То есть один пользователь может иметь много броней, а на один слот может быть много броней.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class TimeSlot(models.Model):
    """Слот расписания: одно занятие в зале (например, «Йога, 8:00–9:00, 12 мест»)."""

    # Первый аргумент поля — подпись, которую Django покажет в формах и админке.
    title = models.CharField("Занятие", max_length=100, default="Свободное посещение")
    date = models.DateField("Дата")
    start_time = models.TimeField("Начало")
    end_time = models.TimeField("Конец")
    capacity = models.PositiveIntegerField("Мест всего", default=10)   # PositiveInteger: отрицательным быть не может
    is_active = models.BooleanField("Открыт для записи", default=True)  # администратор может «закрыть» слот

    class Meta:
        # Сортировка по умолчанию: сначала по дате, потом по времени начала.
        ordering = ["date", "start_time"]
        verbose_name = "слот расписания"
        verbose_name_plural = "слоты расписания"

    def __str__(self):
        # Как объект выглядит в тексте (админка, сообщения): «Йога: 05.12.2026 08:00–09:00»
        return f"{self.title}: {self.date:%d.%m.%Y} {self.start_time:%H:%M}–{self.end_time:%H:%M}"

    def clean(self):
        """Проверка данных на уровне модели (ЛЗ 6). Вызывается формой при сохранении слота:
        сообщение об ошибке показывается пользователю под формой."""
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError("Время окончания должно быть позже времени начала.")
        if self.capacity is not None and self.capacity < 1:
            raise ValidationError("Вместимость должна быть не меньше 1.")

    # @property — метод, который читается как поле: slot.taken (без скобок).

    @property
    def taken(self):
        """Сколько мест занято: считаются брони со статусами «ожидает» и «подтверждена»."""
        # Если слот получен через annotate_slots() (filters.py), число уже посчитано в том же
        # SQL-запросе — тогда не делаем лишний запрос на каждую карточку.
        if "booked_count" in self.__dict__:
            return self.booked_count
        return self.bookings.filter(status__in=Booking.ACTIVE_STATUSES).count()

    @property
    def free_places(self):
        """Свободные места; max(..., 0) — чтобы число никогда не стало отрицательным."""
        return max(self.capacity - self.taken, 0)

    @property
    def is_past(self):
        """Занятие уже закончилось? Сравниваем пару (дата, время конца) с текущим моментом."""
        now = timezone.localtime()
        return (self.date, self.end_time) <= (now.date(), now.time())


class Booking(models.Model):
    """Бронь: «пользователь X записался на слот Y». Хранит статус заявки."""

    # Статусы заявки. Первое значение — то, что хранится в БД, второе — что видит человек.
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (PENDING, "Ожидает подтверждения"),
        (CONFIRMED, "Подтверждена"),
        (REJECTED, "Отклонена"),
        (CANCELLED, "Отменена"),
    ]
    # «Активные» брони занимают место в зале. Отклонённая и отменённая место освобождают.
    ACTIVE_STATUSES = (PENDING, CONFIRMED)

    # ForeignKey = «внешний ключ»: ссылка на строку другой таблицы.
    # on_delete=CASCADE: удалили пользователя (или слот) — его брони удалятся автоматически.
    # related_name="bookings": позволяет писать user.bookings.all() и slot.bookings.all().
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bookings",
        verbose_name="Пользователь",
    )
    slot = models.ForeignKey(
        TimeSlot,
        on_delete=models.CASCADE,
        related_name="bookings",
        verbose_name="Слот",
    )
    status = models.CharField("Статус", max_length=10, choices=STATUS_CHOICES, default=PENDING)
    comment = models.CharField("Комментарий", max_length=200, blank=True)
    created_at = models.DateTimeField("Создана", auto_now_add=True)  # ставится автоматически при создании

    class Meta:
        ordering = ["-created_at"]  # минус = от новых к старым
        verbose_name = "бронирование"
        verbose_name_plural = "бронирования"
        constraints = [
            # Защита на уровне БД: у одного пользователя не может быть двух АКТИВНЫХ броней
            # на один и тот же слот. Это работает, даже если два запроса придут одновременно.
            # Условие (condition) нужно, чтобы отменённую бронь можно было создать заново.
            models.UniqueConstraint(
                fields=["user", "slot"],
                condition=models.Q(status__in=["pending", "confirmed"]),
                name="unique_active_booking",
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.slot} ({self.get_status_display()})"

    @property
    def is_active(self):
        """Бронь ещё действует (её можно отменить, она занимает место)."""
        return self.status in self.ACTIVE_STATUSES
