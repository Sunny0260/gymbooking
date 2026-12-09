from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class TimeSlot(models.Model):
    title = models.CharField("Занятие", max_length=100, default="Свободное посещение")
    date = models.DateField("Дата")
    start_time = models.TimeField("Начало")
    end_time = models.TimeField("Конец")
    capacity = models.PositiveIntegerField("Мест всего", default=10)
    is_active = models.BooleanField("Открыт для записи", default=True)

    class Meta:
        ordering = ["date", "start_time"]
        verbose_name = "слот расписания"
        verbose_name_plural = "слоты расписания"

    def __str__(self):
        return f"{self.title}: {self.date:%d.%m.%Y} {self.start_time:%H:%M}–{self.end_time:%H:%M}"

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError("Время окончания должно быть позже времени начала.")
        if self.capacity is not None and self.capacity < 1:
            raise ValidationError("Вместимость должна быть не меньше 1.")

    @property
    def taken(self):
        # Если слот пришёл из annotate_slots(), число уже посчитано в том же запросе.
        if "booked_count" in self.__dict__:
            return self.booked_count
        return self.bookings.filter(status__in=Booking.ACTIVE_STATUSES).count()

    @property
    def free_places(self):
        return max(self.capacity - self.taken, 0)

    @property
    def is_past(self):
        now = timezone.localtime()
        return (self.date, self.end_time) <= (now.date(), now.time())


class Booking(models.Model):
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
    ACTIVE_STATUSES = (PENDING, CONFIRMED)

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
    created_at = models.DateTimeField("Создана", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "бронирование"
        verbose_name_plural = "бронирования"
        constraints = [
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
        return self.status in self.ACTIVE_STATUSES
