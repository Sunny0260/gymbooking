from django.contrib import admin

from .models import Booking, TimeSlot


@admin.register(TimeSlot)
class TimeSlotAdmin(admin.ModelAdmin):
    list_display = ("title", "date", "start_time", "end_time", "capacity", "is_active")
    list_filter = ("is_active", "date")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("user", "slot", "status", "created_at")
    list_filter = ("status",)
