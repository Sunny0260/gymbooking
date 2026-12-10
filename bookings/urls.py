"""Маршруты приложения: какой адрес какая функция обрабатывает."""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

# Таблица маршрутов (ЛЗ 2). path(адрес, функция, name=...):
#   - "<int:pk>" — число из адреса, которое попадает в функцию как параметр pk;
#   - name — имя маршрута: в шаблонах пишем {% url 'home' %}, а не «зашиваем» адрес руками,
#     поэтому при смене адреса ссылки не ломаются.
urlpatterns = [
    # --- публичная часть ---
    path("", views.home, name="home"),
    path("schedule/", views.schedule, name="schedule"),
    path("search/", views.search_slots, name="search"),
    path("register/", views.register, name="register"),
    path("login/", views.RememberLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("book/<int:pk>/", views.book_slot, name="book_slot"),
    path("my/", views.my_bookings, name="my_bookings"),
    path("my/<int:pk>/cancel/", views.cancel_booking, name="cancel_booking"),
    # --- выбранные брони / корзина слотов (хранится в сессии, ЛЗ 8) ---
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/<int:pk>/", views.cart_add, name="cart_add"),
    path("cart/remove/<int:pk>/", views.cart_remove, name="cart_remove"),
    path("cart/clear/", views.cart_clear, name="cart_clear"),
    path("cart/checkout/", views.cart_checkout, name="cart_checkout"),
    # --- cookies и демонстрация сессии (ЛЗ 8) ---
    path("theme/", views.set_theme, name="set_theme"),
    path("session-demo/", views.session_demo, name="session_demo"),
    path("session-demo/action/", views.session_demo_action, name="session_demo_action"),
    # --- панель администратора (доступ только is_staff) ---
    path("panel/", views.panel_dashboard, name="panel_dashboard"),
    path("panel/slots/", views.panel_slots, name="panel_slots"),
    path("panel/slots/new/", views.SlotCreateView.as_view(), name="panel_slot_create"),
    path("panel/slots/<int:pk>/edit/", views.SlotUpdateView.as_view(), name="panel_slot_edit"),
    path("panel/slots/<int:pk>/delete/", views.SlotDeleteView.as_view(), name="panel_slot_delete"),
    path("panel/bookings/", views.panel_bookings, name="panel_bookings"),
    path("panel/bookings/<int:pk>/status/", views.panel_booking_status, name="panel_booking_status"),
    path("panel/users/", views.panel_users, name="panel_users"),
    path("panel/users/<int:pk>/toggle/", views.panel_user_toggle, name="panel_user_toggle"),
    path("panel/users/<int:pk>/delete/", views.panel_user_delete, name="panel_user_delete"),
]
