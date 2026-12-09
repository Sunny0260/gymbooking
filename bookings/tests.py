from datetime import time, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Booking, TimeSlot

User = get_user_model()


def make_slot(**kwargs):
    defaults = dict(
        title="Тест",
        date=timezone.localdate() + timedelta(days=1),
        start_time=time(10, 0),
        end_time=time(11, 0),
        capacity=1,
    )
    defaults.update(kwargs)
    return TimeSlot.objects.create(**defaults)


class UserFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ivan", "ivan@example.com", "pass12345")
        self.other = User.objects.create_user("petr", "petr@example.com", "pass12345")
        self.slot = make_slot()

    def test_register(self):
        resp = self.client.post(
            reverse("register"),
            {
                "username": "newuser",
                "first_name": "Новый",
                "email": "new@example.com",
                "password1": "StrongPass!2026",
                "password2": "StrongPass!2026",
            },
        )
        self.assertRedirects(resp, reverse("home"))
        self.assertTrue(User.objects.filter(username="newuser").exists())

    def test_booking_requires_login(self):
        resp = self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login/", resp.url)
        self.assertEqual(Booking.objects.count(), 0)

    def test_book_and_no_duplicates(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.assertEqual(Booking.objects.filter(user=self.user).count(), 1)

    def test_capacity_limit(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.client.logout()
        self.client.login(username="petr", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.assertEqual(Booking.objects.count(), 1)

    def test_cancel_frees_place_and_allows_rebook(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        booking = Booking.objects.get()
        self.client.post(reverse("cancel_booking", args=[booking.pk]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.CANCELLED)
        self.assertEqual(self.slot.free_places, 1)
        self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.assertEqual(Booking.objects.filter(status=Booking.PENDING).count(), 1)

    def test_cannot_cancel_foreign_booking(self):
        booking = Booking.objects.create(user=self.other, slot=self.slot)
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.post(reverse("cancel_booking", args=[booking.pk]))
        self.assertEqual(resp.status_code, 404)


class AdminPanelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", "b@example.com", "pass12345", is_staff=True)
        self.user = User.objects.create_user("ivan", "ivan@example.com", "pass12345")
        self.slot = make_slot(capacity=5)

    def test_panel_forbidden_for_regular_user(self):
        self.client.login(username="ivan", password="pass12345")
        for name in ("panel_dashboard", "panel_slots", "panel_bookings", "panel_users"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_slot_crud(self):
        self.client.login(username="boss", password="pass12345")
        date = (timezone.localdate() + timedelta(days=2)).isoformat()
        resp = self.client.post(
            reverse("panel_slot_create"),
            {"title": "Йога", "date": date, "start_time": "09:00", "end_time": "10:00", "capacity": 8, "is_active": "on"},
        )
        self.assertRedirects(resp, reverse("panel_slots"))
        slot = TimeSlot.objects.get(title="Йога")
        self.client.post(
            reverse("panel_slot_edit", args=[slot.pk]),
            {"title": "Йога 2", "date": date, "start_time": "09:00", "end_time": "10:30", "capacity": 8, "is_active": "on"},
        )
        slot.refresh_from_db()
        self.assertEqual(slot.title, "Йога 2")
        self.client.post(reverse("panel_slot_delete", args=[slot.pk]))
        self.assertFalse(TimeSlot.objects.filter(pk=slot.pk).exists())

    def test_invalid_time_range_rejected(self):
        self.client.login(username="boss", password="pass12345")
        date = timezone.localdate().isoformat()
        resp = self.client.post(
            reverse("panel_slot_create"),
            {"title": "X", "date": date, "start_time": "12:00", "end_time": "11:00", "capacity": 5},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(TimeSlot.objects.filter(title="X").exists())

    def test_confirm_and_reject(self):
        booking = Booking.objects.create(user=self.user, slot=self.slot)
        self.client.login(username="boss", password="pass12345")
        self.client.post(reverse("panel_booking_status", args=[booking.pk]), {"status": "confirmed"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.CONFIRMED)
        self.client.post(reverse("panel_booking_status", args=[booking.pk]), {"status": "rejected"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.REJECTED)

    def test_block_and_delete_user(self):
        self.client.login(username="boss", password="pass12345")
        self.client.post(reverse("panel_user_toggle", args=[self.user.pk]))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.client.post(reverse("panel_user_delete", args=[self.user.pk]))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())


class SessionCartTests(TestCase):
    """Корзина слотов хранится в сессии."""

    def setUp(self):
        self.user = User.objects.create_user("ivan", "ivan@example.com", "pass12345")
        self.slot = make_slot(capacity=5)
        self.slot2 = make_slot(capacity=5, start_time=time(12, 0), end_time=time(13, 0))

    def test_guest_can_add_to_cart_and_it_lives_in_session(self):
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.assertEqual(self.client.session["cart"], [self.slot.pk])
        self.assertContains(self.client.get(reverse("cart")), self.slot.title)

    def test_no_duplicates_in_cart(self):
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.assertEqual(self.client.session["cart"], [self.slot.pk])

    def test_remove_and_clear(self):
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.client.post(reverse("cart_add", args=[self.slot2.pk]))
        self.client.post(reverse("cart_remove", args=[self.slot.pk]))
        self.assertEqual(self.client.session["cart"], [self.slot2.pk])
        self.client.post(reverse("cart_clear"))
        self.assertNotIn("cart", self.client.session)

    def test_closed_slot_not_added(self):
        self.slot.is_active = False
        self.slot.save()
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.assertNotIn("cart", self.client.session)

    def test_checkout_requires_login(self):
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        resp = self.client.post(reverse("cart_checkout"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login/", resp.url)
        self.assertEqual(Booking.objects.count(), 0)

    def test_cart_survives_login(self):
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.client.post(reverse("login"), {"username": "ivan", "password": "pass12345"})
        self.assertEqual(self.client.session["cart"], [self.slot.pk])

    def test_checkout_creates_bookings_and_clears_cart(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.client.post(reverse("cart_add", args=[self.slot2.pk]))
        resp = self.client.post(reverse("cart_checkout"))
        self.assertRedirects(resp, reverse("my_bookings"))
        self.assertEqual(Booking.objects.filter(user=self.user).count(), 2)
        self.assertNotIn("cart", self.client.session)

    def test_checkout_skips_full_slot(self):
        full = make_slot(capacity=1, start_time=time(15, 0), end_time=time(16, 0))
        other = User.objects.create_user("petr", "petr@example.com", "pass12345")
        Booking.objects.create(user=other, slot=full)
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("cart_add", args=[full.pk]))
        self.client.post(reverse("cart_add", args=[self.slot.pk]))
        self.client.post(reverse("cart_checkout"))
        self.assertEqual(Booking.objects.filter(user=self.user).count(), 1)
        self.assertFalse(Booking.objects.filter(user=self.user, slot=full).exists())

    def test_garbage_in_session_cart_is_ignored(self):
        session = self.client.session
        session["cart"] = ["abc", None, self.slot.pk]
        session.save()
        self.assertEqual(self.client.get(reverse("cart")).status_code, 200)


class CookieTests(TestCase):
    """Тема и время прошлого визита хранятся в cookies."""

    def test_theme_cookie_is_set(self):
        resp = self.client.post(reverse("set_theme"), {"theme": "dark"})
        self.assertEqual(resp.cookies["theme"].value, "dark")
        self.assertEqual(resp.cookies["theme"]["max-age"], 60 * 60 * 24 * 365)
        self.assertEqual(resp.cookies["theme"]["samesite"], "Lax")
        self.assertContains(self.client.get(reverse("home")), 'data-theme="dark"')

    def test_invalid_theme_rejected(self):
        resp = self.client.post(reverse("set_theme"), {"theme": "<script>"})
        self.assertNotIn("theme", resp.cookies)

    def test_tampered_theme_cookie_falls_back_to_light(self):
        self.client.cookies["theme"] = "hacked"
        self.assertContains(self.client.get(reverse("home")), 'data-theme="light"')

    def test_set_theme_does_not_redirect_to_foreign_site(self):
        resp = self.client.post(reverse("set_theme"), {"theme": "dark", "next": "https://evil.example/"})
        self.assertEqual(resp.url, reverse("home"))

    def test_last_visit_cookie_set_and_displayed(self):
        resp = self.client.get(reverse("home"))
        self.assertIn("last_visit", resp.cookies)
        self.assertContains(resp, "первый визит")
        self.client.cookies["last_visit"] = "2026-01-02T03:04"
        self.assertContains(self.client.get(reverse("home")), "02.01.2026 03:04")

    def test_garbage_last_visit_cookie_does_not_break_page(self):
        self.client.cookies["last_visit"] = "not-a-date"
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)

    def test_visit_counter_in_session(self):
        self.client.get(reverse("home"))
        self.client.get(reverse("home"))
        self.assertEqual(self.client.session["visits"], 2)

    def test_session_cookie_is_httponly(self):
        resp = self.client.get(reverse("home"))
        self.assertTrue(resp.cookies["sessionid"]["httponly"])


class RememberMeTests(TestCase):
    def setUp(self):
        User.objects.create_user("ivan", "ivan@example.com", "pass12345")

    def test_without_remember_me_session_ends_with_browser(self):
        self.client.post(reverse("login"), {"username": "ivan", "password": "pass12345"})
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_with_remember_me_session_lasts_14_days(self):
        self.client.post(
            reverse("login"), {"username": "ivan", "password": "pass12345", "remember_me": "on"}
        )
        session = self.client.session
        self.assertFalse(session.get_expire_at_browser_close())
        self.assertAlmostEqual(session.get_expiry_age(), 60 * 60 * 24 * 14, delta=60)


class SessionDemoTests(TestCase):
    def test_page_opens_for_guest(self):
        resp = self.client.get(reverse("session_demo"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "sessionid")
        self.assertContains(resp, "Посещений главной страницы")

    def test_set_and_clear_note(self):
        resp = self.client.post(reverse("session_demo_action"), {"action": "set", "note": "йога вечером"})
        self.assertEqual(self.client.session["demo_note"], "йога вечером")
        self.assertIn("demo_cookie", resp.cookies)
        resp = self.client.post(reverse("session_demo_action"), {"action": "clear"})
        self.assertNotIn("demo_note", self.client.session)
        self.assertEqual(resp.cookies["demo_cookie"]["max-age"], 0)

    def test_cyrillic_cookie_roundtrip(self):
        self.client.post(reverse("session_demo_action"), {"action": "set", "note": "привет"})
        self.assertContains(self.client.get(reverse("session_demo")), "привет")


class ListingTests(TestCase):
    """Поиск, фильтрация, сортировка и постраничный вывод."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("boss", "boss@example.com", "pass12345", is_staff=True)
        cls.ivan = User.objects.create_user("ivan", "ivan@example.com", "pass12345", first_name="Иван")
        cls.petr = User.objects.create_user("petr", "petr@example.com", "pass12345", is_active=False)
        d = timezone.localdate()
        cls.yoga = make_slot(title="Йога", date=d + timedelta(days=1), start_time=time(8, 0),
                             end_time=time(9, 0), capacity=5)
        cls.box = make_slot(title="Бокс", date=d + timedelta(days=2), start_time=time(18, 0),
                            end_time=time(19, 0), capacity=1)
        cls.pilates = make_slot(title="Пилатес", date=d + timedelta(days=3), start_time=time(13, 0),
                                end_time=time(14, 0), capacity=3)
        Booking.objects.create(user=cls.ivan, slot=cls.box)  # бокс заполнен

    def titles(self, resp):
        return [s.title for s in resp.context["slots"]]

    # --- главная ---
    def test_home_is_menu_with_links_and_upcoming(self):
        resp = self.client.get(reverse("home"))
        for name in ("schedule", "search", "my_bookings", "cart"):
            self.assertContains(resp, f'href="{reverse(name)}"')
        self.assertContains(resp, "Ближайшие тренировки")
        self.assertNotContains(resp, 'class="filter-bar')
        self.assertEqual(len(resp.context["upcoming"]), 3)

    def test_schedule_is_paginated_and_search_has_form(self):
        for i in range(14):
            make_slot(title=f"Доп {i}", start_time=time(7, i), end_time=time(7, i + 1))
        resp = self.client.get(reverse("schedule"))
        self.assertEqual(len(resp.context["slots"]), 12)
        self.assertEqual(resp.context["page_obj"].paginator.num_pages, 2)
        self.assertContains(resp, "page=2")
        self.assertContains(resp, reverse("search"))
        self.assertContains(self.client.get(reverse("search")), 'class="filter-bar')

    def test_search_results_are_flat_grid_with_date_in_card(self):
        resp = self.client.get(reverse("search"))
        self.assertFalse(resp.context["group_by_date"])
        self.assertNotContains(resp, "<h2 style=\"font-size:18px")  # нет заголовков дней
        self.assertContains(resp, self.box.date.strftime("%d.%m.%Y"))

    def test_search_is_case_insensitive_for_cyrillic(self):
        for query in ("йога", "ЙОГА", "Йога", "йо"):
            resp = self.client.get(reverse("search"), {"q": query})
            self.assertEqual(self.titles(resp), ["Йога"], query)

    def test_search_nothing_found(self):
        resp = self.client.get(reverse("search"), {"q": "плавание"})
        self.assertEqual(self.titles(resp), [])
        self.assertContains(resp, "Ничего не найдено")

    def test_only_free_filter(self):
        resp = self.client.get(reverse("search"), {"only_free": "on"})
        self.assertNotIn("Бокс", self.titles(resp))
        self.assertEqual(resp.context["total"], 2)

    def test_part_of_day_filter(self):
        self.assertEqual(self.titles(self.client.get(reverse("search"), {"part": "morning"})), ["Йога"])
        self.assertEqual(self.titles(self.client.get(reverse("search"), {"part": "day"})), ["Пилатес"])
        self.assertEqual(self.titles(self.client.get(reverse("search"), {"part": "evening"})), ["Бокс"])

    def test_date_range_filter(self):
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        resp = self.client.get(reverse("search"), {"date_from": day, "date_to": day})
        self.assertEqual(self.titles(resp), ["Бокс"])

    def test_invalid_date_range_shows_error_and_ignores_filters(self):
        a = (timezone.localdate() + timedelta(days=3)).isoformat()
        b = (timezone.localdate() + timedelta(days=1)).isoformat()
        resp = self.client.get(reverse("search"), {"date_from": a, "date_to": b})
        self.assertContains(resp, "не может быть раньше")
        self.assertEqual(resp.context["total"], 3)

    def test_sorting(self):
        resp = self.client.get(reverse("search"), {"sort": "title"})
        self.assertEqual(self.titles(resp), ["Бокс", "Йога", "Пилатес"])
        resp = self.client.get(reverse("search"), {"sort": "free"})
        self.assertEqual(self.titles(resp)[0], "Йога")  # 5 свободных мест
        self.assertEqual(self.titles(resp)[-1], "Бокс")  # 0 свободных

    def test_unknown_sort_falls_back_to_default(self):
        resp = self.client.get(reverse("search"), {"sort": "password; DROP TABLE"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.titles(resp), ["Йога", "Бокс", "Пилатес"])

    def test_free_places_counted_without_extra_query_per_slot(self):
        with self.assertNumQueries(2):  # число не зависит от количества слотов
            self.client.get(reverse("schedule"))
        for i in range(10):
            make_slot(title=f"Доп {i}", start_time=time(20, i))
        with self.assertNumQueries(2):
            self.client.get(reverse("schedule"))

    def test_pagination_keeps_filters_and_survives_garbage(self):
        for i in range(14):
            make_slot(title=f"Кросс {i}", start_time=time(7, i), end_time=time(7, i + 1))
        resp = self.client.get(reverse("search"), {"q": "кросс"})
        self.assertEqual(len(resp.context["slots"]), 12)
        self.assertEqual(resp.context["total"], 14)
        self.assertContains(resp, "q=%D0%BA%D1%80%D0%BE%D1%81%D1%81&amp;page=2")
        resp = self.client.get(reverse("search"), {"q": "кросс", "page": 2})
        self.assertEqual(len(resp.context["slots"]), 2)
        for bad in ("abc", "0", "-3", "999"):
            self.assertEqual(self.client.get(reverse("search"), {"page": bad}).status_code, 200)

    # --- мои брони ---
    def test_my_bookings_filters_only_own(self):
        Booking.objects.create(user=self.admin, slot=self.yoga)
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.get(reverse("my_bookings"), {"q": "бокс"})
        self.assertEqual(resp.context["total"], 1)
        resp = self.client.get(reverse("my_bookings"), {"q": "йога"})
        self.assertEqual(resp.context["total"], 0)
        resp = self.client.get(reverse("my_bookings"), {"status": "cancelled"})
        self.assertEqual(resp.context["total"], 0)

    # --- панель ---
    def test_panel_pages_require_staff(self):
        self.client.login(username="ivan", password="pass12345")
        for name in ("panel_slots", "panel_bookings", "panel_users"):
            self.assertEqual(self.client.get(reverse(name), {"q": "x"}).status_code, 403)

    def test_panel_slots_search_state_and_sort(self):
        TimeSlot.objects.filter(pk=self.pilates.pk).update(is_active=False)
        self.client.login(username="boss", password="pass12345")
        url = reverse("panel_slots")
        self.assertEqual(self.client.get(url, {"state": "closed"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"state": "open"}).context["total"], 2)
        resp = self.client.get(url, {"sort": "date_desc"})
        self.assertEqual([s.title for s in resp.context["slots"]], ["Пилатес", "Бокс", "Йога"])
        resp = self.client.get(url, {"sort": "busy"})
        self.assertEqual(resp.context["slots"][0].title, "Бокс")

    def test_panel_bookings_filters(self):
        Booking.objects.create(user=self.petr, slot=self.yoga, status=Booking.CONFIRMED, comment="Первый раз")
        self.client.login(username="boss", password="pass12345")
        url = reverse("panel_bookings")
        self.assertEqual(self.client.get(url).context["total"], 2)
        self.assertEqual(self.client.get(url, {"status": "confirmed"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"q": "ПЕРВЫЙ"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"q": "ivan@example"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"status": "bogus"}).context["total"], 2)  # ошибка формы, фильтр не применён

    def test_panel_users_filters_and_sort(self):
        Booking.objects.create(user=self.ivan, slot=self.yoga)
        self.client.login(username="boss", password="pass12345")
        url = reverse("panel_users")
        self.assertEqual(self.client.get(url, {"role": "admin"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"role": "client"}).context["total"], 2)
        self.assertEqual(self.client.get(url, {"active": "0"}).context["total"], 1)
        self.assertEqual(self.client.get(url, {"q": "иван"}).context["total"], 1)  # поиск по имени
        resp = self.client.get(url, {"sort": "bookings"})
        self.assertEqual(resp.context["users"][0].username, "ivan")


class StaticAssetsTests(TestCase):
    def test_css_is_linked_from_static_and_served(self):
        from django.contrib.staticfiles import finders

        resp = self.client.get(reverse("home"))
        self.assertContains(resp, '<link rel="stylesheet" href="/static/bookings/css/site.css">')
        self.assertNotContains(resp, "<style>")  # стили не вшиты в страницу
        self.assertIsNotNone(finders.find("bookings/css/site.css"))


class AjaxTests(TestCase):
    """ЛЗ 11: действия без перезагрузки страницы. Заголовок X-Requested-With: fetch -> JSON."""

    AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("boss", "b@example.com", "pass12345", is_staff=True)
        cls.ivan = User.objects.create_user("ivan", "i@example.com", "pass12345")
        cls.petr = User.objects.create_user("petr", "p@example.com", "pass12345")
        cls.slot = make_slot(capacity=2)

    def test_book_returns_json_with_new_free_places(self):
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.post(reverse("book_slot", args=[self.slot.pk]), **self.AJAX)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["slot"], {"id": self.slot.pk, "free": 1, "capacity": 2})
        self.assertEqual(Booking.objects.filter(user=self.ivan).count(), 1)

    def test_book_twice_is_reported_not_duplicated(self):
        self.client.login(username="ivan", password="pass12345")
        url = reverse("book_slot", args=[self.slot.pk])
        self.client.post(url, **self.AJAX)
        data = self.client.post(url, **self.AJAX).json()
        self.assertFalse(data["ok"])
        self.assertEqual(data["level"], "warning")
        self.assertEqual(Booking.objects.filter(user=self.ivan).count(), 1)

    def test_ajax_does_not_leave_flash_messages_for_next_page(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]), **self.AJAX)
        self.assertNotContains(self.client.get(reverse("home")), 'class="messages"')

    def test_without_header_it_still_redirects(self):
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.post(reverse("book_slot", args=[self.slot.pk]))
        self.assertRedirects(resp, reverse("home"))

    def test_guest_ajax_booking_redirects_to_login(self):
        resp = self.client.post(reverse("book_slot", args=[self.slot.pk]), **self.AJAX)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login/", resp.url)

    def test_cancel_returns_status(self):
        booking = Booking.objects.create(user=self.ivan, slot=self.slot)
        self.client.login(username="ivan", password="pass12345")
        data = self.client.post(reverse("cancel_booking", args=[booking.pk]), **self.AJAX).json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["booking"]["status"], "cancelled")
        data = self.client.post(reverse("cancel_booking", args=[booking.pk]), **self.AJAX).json()
        self.assertFalse(data["ok"])  # повторно отменить нельзя

    def test_cannot_cancel_someone_elses_booking(self):
        booking = Booking.objects.create(user=self.petr, slot=self.slot)
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.post(reverse("cancel_booking", args=[booking.pk]), **self.AJAX)
        self.assertEqual(resp.status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.PENDING)

    def test_admin_status_change_json_and_invalid_status(self):
        booking = Booking.objects.create(user=self.ivan, slot=self.slot)
        self.client.login(username="boss", password="pass12345")
        url = reverse("panel_booking_status", args=[booking.pk])
        data = self.client.post(url, {"status": "confirmed"}, **self.AJAX).json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["booking"]["label"], "Подтверждена")
        resp = self.client.post(url, {"status": "hacked"}, **self.AJAX)
        self.assertEqual(resp.status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.CONFIRMED)

    def test_client_cannot_use_admin_ajax(self):
        booking = Booking.objects.create(user=self.petr, slot=self.slot)
        self.client.login(username="ivan", password="pass12345")
        resp = self.client.post(reverse("panel_booking_status", args=[booking.pk]), {"status": "confirmed"}, **self.AJAX)
        self.assertEqual(resp.status_code, 403)

    def test_cart_add_returns_count(self):
        data = self.client.post(reverse("cart_add", args=[self.slot.pk]), **self.AJAX).json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["cart_count"], 1)

    def test_live_search_returns_fragment_only(self):
        resp = self.client.get(reverse("search"), {"q": "тест"}, **self.AJAX)
        self.assertContains(resp, "Найдено")
        self.assertNotContains(resp, "<html")
        self.assertNotContains(resp, "filter-bar")
        full = self.client.get(reverse("search"), {"q": "тест"})
        self.assertContains(full, "<html")
        self.assertContains(full, "data-live-search")
        self.assertContains(full, 'id="search-results"')

    def test_ajax_markup_present(self):
        self.client.login(username="ivan", password="pass12345")
        page = self.client.get(reverse("schedule"))
        self.assertContains(page, 'data-ajax="book"')
        self.assertContains(page, 'data-slot="%d"' % self.slot.pk)
        self.assertContains(page, "bookings/js/app.js")


class SecurityTests(TestCase):
    """ЛЗ 12: проверка защитных механизмов на типичных атаках."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("boss", "b@example.com", "pass12345", is_staff=True)
        cls.ivan = User.objects.create_user("ivan", "i@example.com", "pass12345")
        cls.petr = User.objects.create_user("petr", "p@example.com", "pass12345")
        cls.slot = make_slot(capacity=5)

    # --- XSS: пользовательский ввод экранируется ---
    def test_xss_in_comment_is_escaped_in_admin_list(self):
        Booking.objects.create(user=self.ivan, slot=self.slot, comment="<script>alert(1)</script>")
        self.client.login(username="boss", password="pass12345")
        resp = self.client.get(reverse("panel_bookings"))
        self.assertNotContains(resp, "<script>alert(1)</script>")
        self.assertContains(resp, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_xss_in_slot_title_is_escaped_everywhere(self):
        evil = make_slot(title='"><img src=x onerror=alert(1)>', start_time=time(15, 0), end_time=time(16, 0))
        self.client.login(username="ivan", password="pass12345")
        Booking.objects.create(user=self.ivan, slot=evil)
        for name in ("home", "schedule", "search", "my_bookings"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertNotIn("<img src=x", html, name)
            self.assertNotIn('"><img', html, name)  # не ломает атрибуты (data-confirm и др.)

    def test_xss_in_username_is_escaped_in_user_list(self):
        User.objects.create_user("<b>hack</b>", "h@example.com", "pass12345")
        self.client.login(username="boss", password="pass12345")
        self.assertNotContains(self.client.get(reverse("panel_users")), "<b>hack</b>")

    def test_xss_in_search_query_is_escaped(self):
        resp = self.client.get(reverse("search"), {"q": "<script>alert(1)</script>"})
        self.assertNotContains(resp, "<script>alert(1)</script>")

    # --- SQL-инъекции: ORM параметризует запросы, сортировка из белого списка ---
    def test_sql_injection_payloads_are_harmless(self):
        payloads = ["' OR '1'='1", "'; DROP TABLE bookings_timeslot; --", "%' UNION SELECT 1 --"]
        for payload in payloads:
            for name, param in (("search", "q"), ("panel_bookings", "q"), ("panel_users", "q")):
                if name != "search":
                    self.client.login(username="boss", password="pass12345")
                resp = self.client.get(reverse(name), {param: payload, "sort": payload})
                self.assertEqual(resp.status_code, 200, (name, payload))
        self.assertEqual(TimeSlot.objects.filter(pk=self.slot.pk).count(), 1)  # таблица на месте

    # --- CSRF ---
    def test_post_without_csrf_token_is_rejected(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.login(username="ivan", password="pass12345")
        for url in (reverse("book_slot", args=[self.slot.pk]), reverse("cart_add", args=[self.slot.pk]),
                    reverse("set_theme"), reverse("logout")):
            self.assertEqual(client.post(url).status_code, 403, url)
        self.assertEqual(Booking.objects.count(), 0)

    def test_forms_contain_csrf_token(self):
        self.client.login(username="ivan", password="pass12345")
        self.assertContains(self.client.get(reverse("schedule")), "csrfmiddlewaretoken")

    # --- Контроль доступа и роли ---
    def test_state_changing_urls_reject_get(self):
        self.client.login(username="boss", password="pass12345")
        booking = Booking.objects.create(user=self.ivan, slot=self.slot)
        for url in (reverse("book_slot", args=[self.slot.pk]), reverse("cancel_booking", args=[booking.pk]),
                    reverse("panel_booking_status", args=[booking.pk]), reverse("cart_checkout"),
                    reverse("panel_user_delete", args=[self.petr.pk]), reverse("panel_user_toggle", args=[self.petr.pk])):
            self.assertEqual(self.client.get(url).status_code, 405, url)

    def test_anonymous_is_redirected_from_private_pages(self):
        for name in ("my_bookings", "panel_dashboard", "panel_slots", "panel_bookings", "panel_users", "panel_slot_create"):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn("/login/", resp.url)

    def test_client_cannot_use_any_admin_action(self):
        self.client.login(username="ivan", password="pass12345")
        booking = Booking.objects.create(user=self.petr, slot=self.slot)
        attempts = [
            ("post", reverse("panel_user_delete", args=[self.petr.pk])),
            ("post", reverse("panel_user_toggle", args=[self.petr.pk])),
            ("post", reverse("panel_booking_status", args=[booking.pk])),
            ("get", reverse("panel_slot_edit", args=[self.slot.pk])),
            ("post", reverse("panel_slot_delete", args=[self.slot.pk])),
            ("post", reverse("panel_slot_create")),
        ]
        for method, url in attempts:
            self.assertEqual(getattr(self.client, method)(url).status_code, 403, url)
        self.assertTrue(User.objects.filter(pk=self.petr.pk).exists())
        self.assertTrue(TimeSlot.objects.filter(pk=self.slot.pk).exists())

    def test_admin_cannot_delete_or_block_self_or_superuser(self):
        root = User.objects.create_superuser("root", "r@example.com", "pass12345")
        self.client.login(username="boss", password="pass12345")
        self.client.post(reverse("panel_user_delete", args=[self.admin.pk]))
        self.client.post(reverse("panel_user_delete", args=[root.pk]))
        self.client.post(reverse("panel_user_toggle", args=[root.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        self.assertTrue(User.objects.get(pk=root.pk).is_active)

    def test_blocked_user_loses_access_immediately(self):
        self.client.login(username="ivan", password="pass12345")
        self.assertEqual(self.client.get(reverse("my_bookings")).status_code, 200)
        User.objects.filter(pk=self.ivan.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("my_bookings")).status_code, 302)
        self.assertFalse(self.client.login(username="ivan", password="pass12345"))

    def test_open_redirect_is_blocked(self):
        resp = self.client.post(reverse("set_theme"), {"theme": "dark", "next": "https://evil.example.com/"})
        self.assertEqual(resp.url, reverse("home"))
        resp = self.client.post(reverse("login"), {"username": "ivan", "password": "pass12345", "next": "//evil.example.com"})
        self.assertNotIn("evil", resp.url)

    # --- Заголовки и настройки ---
    def test_security_headers_present(self):
        resp = self.client.get(reverse("home"))
        csp = resp.headers["Content-Security-Policy"]
        for part in ("default-src 'self'", "script-src 'self'", "frame-ancestors 'none'", "object-src 'none'"):
            self.assertIn(part, csp)
        self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("Permissions-Policy", resp.headers)

    def test_pages_have_no_inline_scripts_or_handlers(self):
        import re

        self.client.login(username="boss", password="pass12345")
        Booking.objects.create(user=self.ivan, slot=self.slot)
        for name in ("home", "schedule", "search", "my_bookings", "panel_dashboard", "panel_slots",
                     "panel_bookings", "panel_users", "session_demo", "login", "register"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertFalse(re.search(r"<script(?![^>]*\bsrc=)", html), name)  # только внешние скрипты
            self.assertFalse(re.search(r"\bon[a-z]+=\"", html), name)           # нет onclick/onsubmit

    def test_session_and_csrf_cookie_flags(self):
        from django.conf import settings

        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")

    def test_registration_password_rules_and_help_markup(self):
        resp = self.client.get(reverse("register"))
        self.assertContains(resp, "<ul>")  # подсказки о пароле выводятся как список, а не как текст с тегами
        resp = self.client.post(reverse("register"), {
            "username": "weak", "first_name": "W", "email": "w@example.com",
            "password1": "12345678", "password2": "12345678",
        })
        self.assertFalse(User.objects.filter(username="weak").exists())

    def test_duplicate_email_rejected_case_insensitively(self):
        resp = self.client.post(reverse("register"), {
            "username": "newbie", "first_name": "N", "email": "I@EXAMPLE.com",
            "password1": "StrongPass!2026", "password2": "StrongPass!2026",
        })
        self.assertFalse(User.objects.filter(username="newbie").exists())
        self.assertContains(resp, "уже зарегистрирован")

    def test_comment_length_is_limited_on_server(self):
        self.client.login(username="ivan", password="pass12345")
        self.client.post(reverse("book_slot", args=[self.slot.pk]), {"comment": "x" * 5000})
        self.assertEqual(len(Booking.objects.get().comment), 200)


class LoginThrottleTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = User.objects.create_user("ivan", "i@example.com", "pass12345")

    def attempt(self, password):
        return self.client.post(reverse("login"), {"username": "ivan", "password": password})

    def test_lockout_after_too_many_failures_even_with_correct_password(self):
        for _ in range(5):
            self.assertEqual(self.attempt("wrong").status_code, 200)
        resp = self.attempt("pass12345")  # верный пароль, но вход уже закрыт
        self.assertEqual(resp.status_code, 429)
        self.assertContains(resp, "Слишком много", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_success_resets_counter(self):
        for _ in range(3):
            self.attempt("wrong")
        self.assertEqual(self.attempt("pass12345").status_code, 302)
        self.client.logout()
        for _ in range(4):
            self.assertEqual(self.attempt("wrong").status_code, 200)  # счётчик начался заново

    def test_other_username_is_not_locked(self):
        User.objects.create_user("petr", "p@example.com", "pass12345")
        for _ in range(5):
            self.attempt("wrong")
        resp = self.client.post(reverse("login"), {"username": "petr", "password": "pass12345"})
        self.assertEqual(resp.status_code, 302)


class BusinessRuleEdgeTests(TestCase):
    """ЛЗ 13: граничные случаи правил бронирования и фильтров."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("boss", "b@example.com", "pass12345", is_staff=True)
        cls.ivan = User.objects.create_user("ivan", "i@example.com", "pass12345")
        today = timezone.localdate()
        cls.past = make_slot(title="Вчера", date=today - timedelta(days=2))
        cls.closed = make_slot(title="Закрыт", is_active=False)
        cls.ok = make_slot(title="Открыт", capacity=1, start_time=time(11, 0), end_time=time(12, 0))

    def login(self, name="ivan"):
        self.client.login(username=name, password="pass12345")

    def test_cannot_book_past_or_closed_slot(self):
        self.login()
        for slot in (self.past, self.closed):
            self.client.post(reverse("book_slot", args=[slot.pk]))
        self.assertEqual(Booking.objects.count(), 0)

    def test_cannot_book_missing_slot(self):
        self.login()
        self.assertEqual(self.client.post(reverse("book_slot", args=[99999])).status_code, 404)

    def test_cancelled_booking_frees_place_and_allows_rebooking(self):
        self.login()
        self.client.post(reverse("book_slot", args=[self.ok.pk]))
        booking = Booking.objects.get()
        self.assertEqual(TimeSlot.objects.get(pk=self.ok.pk).free_places, 0)
        self.client.post(reverse("cancel_booking", args=[booking.pk]))
        self.assertEqual(TimeSlot.objects.get(pk=self.ok.pk).free_places, 1)
        self.client.post(reverse("book_slot", args=[self.ok.pk]))
        self.assertEqual(Booking.objects.filter(status=Booking.PENDING).count(), 1)

    def test_rejected_booking_frees_place(self):
        booking = Booking.objects.create(user=self.ivan, slot=self.ok)
        self.login("boss")
        self.client.post(reverse("panel_booking_status", args=[booking.pk]), {"status": "rejected"})
        self.assertEqual(TimeSlot.objects.get(pk=self.ok.pk).free_places, 1)

    def test_admin_cannot_change_cancelled_booking(self):
        booking = Booking.objects.create(user=self.ivan, slot=self.ok, status=Booking.CANCELLED)
        self.login("boss")
        self.client.post(reverse("panel_booking_status", args=[booking.pk]), {"status": "confirmed"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.CANCELLED)

    def test_cart_add_rules(self):
        self.login()
        add = lambda slot: self.client.post(reverse("cart_add", args=[slot.pk]), HTTP_X_REQUESTED_WITH="fetch").json()
        self.assertEqual(add(self.past)["level"], "error")
        self.assertEqual(add(self.closed)["level"], "error")
        self.assertTrue(add(self.ok)["ok"])
        self.assertEqual(add(self.ok)["level"], "info")  # уже выбран
        Booking.objects.create(user=self.ivan, slot=self.closed)
        self.client.post(reverse("cart_clear"))
        Booking.objects.create(user=self.ivan, slot=self.ok)
        self.assertEqual(add(self.ok)["level"], "warning")  # уже записан

    def test_empty_checkout(self):
        self.login()
        resp = self.client.post(reverse("cart_checkout"), follow=True)
        self.assertContains(resp, "Нет выбранных броней")

    def test_checkout_reports_problems_per_slot(self):
        self.login()
        for slot in (self.ok,):
            self.client.post(reverse("cart_add", args=[slot.pk]))
        TimeSlot.objects.filter(pk=self.ok.pk).update(is_active=False)  # пока лежало в списке, слот закрыли
        resp = self.client.post(reverse("cart_checkout"), follow=True)
        self.assertContains(resp, "недоступен")
        self.assertEqual(Booking.objects.count(), 0)

    def test_model_validation_messages(self):
        from django.core.exceptions import ValidationError

        slot = TimeSlot(title="X", date=timezone.localdate(), start_time=time(12, 0), end_time=time(11, 0), capacity=5)
        with self.assertRaises(ValidationError):
            slot.full_clean()
        slot = TimeSlot(title="X", date=timezone.localdate(), start_time=time(10, 0), end_time=time(11, 0), capacity=0)
        with self.assertRaises(ValidationError):
            slot.clean()
        booking = Booking.objects.create(user=self.ivan, slot=self.ok)
        self.assertIn("ivan", str(booking))
        self.assertIn("Открыт", str(self.ok))

    def test_admin_slot_crud_flow(self):
        self.login("boss")
        data = {"title": "Танцы", "date": (timezone.localdate() + timedelta(days=3)).isoformat(),
                "start_time": "09:00", "end_time": "10:00", "capacity": 8, "is_active": "on"}
        self.client.post(reverse("panel_slot_create"), data)
        slot = TimeSlot.objects.get(title="Танцы")
        self.client.post(reverse("panel_slot_edit", args=[slot.pk]), {**data, "capacity": 9})
        slot.refresh_from_db()
        self.assertEqual(slot.capacity, 9)
        bad = self.client.post(reverse("panel_slot_create"), {**data, "end_time": "08:00"})
        self.assertContains(bad, "позже времени начала")
        self.client.post(reverse("panel_slot_delete", args=[slot.pk]))
        self.assertFalse(TimeSlot.objects.filter(pk=slot.pk).exists())

    def test_admin_blocks_and_unblocks_and_deletes_user(self):
        self.login("boss")
        self.client.post(reverse("panel_user_toggle", args=[self.ivan.pk]))
        self.assertFalse(User.objects.get(pk=self.ivan.pk).is_active)
        self.client.post(reverse("panel_user_toggle", args=[self.ivan.pk]))
        self.assertTrue(User.objects.get(pk=self.ivan.pk).is_active)
        self.client.post(reverse("panel_user_delete", args=[self.ivan.pk]))
        self.assertFalse(User.objects.filter(pk=self.ivan.pk).exists())

    def test_panel_slot_state_filters(self):
        self.login("boss")
        url = reverse("panel_slots")
        titles = lambda state: {s.title for s in self.client.get(url, {"state": state}).context["slots"]}
        self.assertEqual(titles("past"), {"Вчера"})
        self.assertNotIn("Вчера", titles("upcoming"))
        self.assertEqual(titles("closed"), {"Закрыт"})

    def test_booking_filters_by_slot_date_and_my_bookings_when(self):
        Booking.objects.create(user=self.ivan, slot=self.past)
        Booking.objects.create(user=self.ivan, slot=self.ok)
        self.login("boss")
        day = self.ok.date.isoformat()
        resp = self.client.get(reverse("panel_bookings"), {"date_from": day, "date_to": day})
        self.assertEqual(resp.context["total"], 1)
        self.client.logout()
        self.login()
        self.assertEqual(self.client.get(reverse("my_bookings"), {"when": "past"}).context["total"], 1)
        self.assertEqual(self.client.get(reverse("my_bookings"), {"when": "upcoming"}).context["total"], 1)

    def test_session_demo_validation_and_clear(self):
        resp = self.client.post(reverse("session_demo_action"), {"action": "set", "note": "  "}, follow=True)
        self.assertContains(resp, "Введите текст заметки")
        resp = self.client.post(reverse("session_demo_action"), {"action": "boom"}, follow=True)
        self.assertContains(resp, "Неизвестное действие")
        self.client.session  # создаём сессию без «запомнить меня»
        self.client.post(reverse("login"), {"username": "ivan", "password": "pass12345"})
        self.assertContains(self.client.get(reverse("session_demo")), "до закрытия браузера")


class SeedCommandTests(TestCase):
    def test_seed_creates_admin_and_varied_schedule_and_is_idempotent(self):
        from django.core.management import call_command

        call_command("seed_demo", stdout=StringIO())
        self.assertTrue(User.objects.get(username="admin").is_superuser)
        count = TimeSlot.objects.count()
        self.assertGreaterEqual(count, 60)
        self.assertGreaterEqual(TimeSlot.objects.values("title").distinct().count(), 6)
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(TimeSlot.objects.count(), count)  # повторный запуск ничего не дублирует

    def test_reset_recreates_schedule_and_removes_old_bookings(self):
        from django.core.management import call_command

        call_command("seed_demo", stdout=StringIO())
        user = User.objects.create_user("ivan", "i@e.com", "pass12345")
        Booking.objects.create(user=user, slot=TimeSlot.objects.first())
        call_command("seed_demo", reset=True, stdout=StringIO())
        self.assertEqual(Booking.objects.count(), 0)
        self.assertGreaterEqual(TimeSlot.objects.count(), 60)
