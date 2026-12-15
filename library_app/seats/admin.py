from django.contrib import admin

from .models import Seat, SeatCreditAccount, SeatCreditEvent, SeatReservation


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ("floor", "code", "zone", "near_window", "has_power", "is_active")
    list_filter = ("floor", "zone", "is_active", "near_window", "has_power")
    search_fields = ("code", "zone")


@admin.register(SeatReservation)
class SeatReservationAdmin(admin.ModelAdmin):
    list_display = ("seat", "user", "status", "reserved_at", "checkin_deadline", "finished_at")
    list_filter = ("status", "seat__floor")
    search_fields = ("seat__code", "user__username", "user__first_name")
    readonly_fields = ("checkin_token", "reserved_at", "checked_in_at", "finished_at")


@admin.register(SeatCreditAccount)
class SeatCreditAccountAdmin(admin.ModelAdmin):
    list_display = ("user", "score", "suspended_until")
    search_fields = ("user__username", "user__first_name")


@admin.register(SeatCreditEvent)
class SeatCreditEventAdmin(admin.ModelAdmin):
    list_display = ("account", "change", "reason", "created_at")
    list_filter = ("reason", "created_at")
