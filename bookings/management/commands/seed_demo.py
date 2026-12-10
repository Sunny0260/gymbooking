from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from bookings.models import TimeSlot


class Command(BaseCommand):
    """Своя команда manage.py (ЛЗ 15): python manage.py seed_demo [--reset].
    Создаёт администратора и демо-расписание, чтобы проект можно было сразу показать.
    Повторный запуск ничего не дублирует (get_or_create)."""

    help = "Создаёт администратора (admin / admin12345) и демо-расписание на 14 дней."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="удалить старое расписание и создать заново")

    def handle(self, *args, **options):
        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", "admin12345", first_name="Админ")
            self.stdout.write(self.style.SUCCESS("Создан администратор: admin / admin12345"))

        if options["reset"]:
            TimeSlot.objects.all().delete()  # вместе со слотами удалятся и заявки на них
        elif TimeSlot.objects.exists():
            self.stdout.write("Расписание уже заполнено — пропускаю (--reset пересоздаст его).")
            return

        today = timezone.localdate()
        catalog = [
            ("Йога", time(8, 0), time(9, 0), 12),
            ("Пилатес", time(10, 0), time(11, 0), 10),
            ("Кроссфит", time(12, 0), time(13, 0), 15),
            ("Стретчинг", time(14, 0), time(15, 0), 12),
            ("Бокс", time(17, 0), time(18, 30), 8),
            ("Зумба", time(18, 30), time(19, 30), 20),
            ("Силовая тренировка", time(19, 30), time(21, 0), 14),
        ]
        # 14 дней, по 5 занятий в день; набор сдвигается, чтобы дни отличались.
        # get_or_create: если такой слот уже есть, второй раз не создаём.
        for offset in range(14):
            day = today + timedelta(days=offset)
            for i in range(5):
                title, start, end, capacity = catalog[(offset + i * 7 // 5) % len(catalog)]
                TimeSlot.objects.get_or_create(
                    title=title, date=day, start_time=start,
                    defaults={"end_time": end, "capacity": capacity},
                )
        self.stdout.write(self.style.SUCCESS("Демо-расписание создано."))
