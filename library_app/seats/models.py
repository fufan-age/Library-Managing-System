import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


ACTIVE_RESERVATION_STATUSES = ("pending", "active", "away")


class Seat(models.Model):
    floor = models.CharField(max_length=20)
    code = models.CharField(max_length=20)
    zone = models.CharField(max_length=50, blank=True)
    near_window = models.BooleanField(default=False)
    has_power = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("floor", "code")
        constraints = [
            models.UniqueConstraint(fields=("floor", "code"), name="unique_seat_floor_code"),
        ]

    def __str__(self):
        return f"{self.floor}-{self.code}"


class SeatReservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "待签到"
        ACTIVE = "active", "使用中"
        AWAY = "away", "暂离"
        COMPLETED = "completed", "已结束"
        CANCELLED = "cancelled", "已取消"
        VIOLATED = "violated", "违约"

    seat = models.ForeignKey(Seat, on_delete=models.PROTECT, related_name="reservations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="seat_reservations")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    checkin_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reserved_at = models.DateTimeField(auto_now_add=True)
    checkin_deadline = models.DateTimeField()
    checked_in_at = models.DateTimeField(null=True, blank=True)
    leave_started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    violation_reason = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ("-reserved_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("seat",),
                condition=Q(status__in=ACTIVE_RESERVATION_STATUSES),
                name="one_active_reservation_per_seat",
            ),
            models.UniqueConstraint(
                fields=("user",),
                condition=Q(status__in=ACTIVE_RESERVATION_STATUSES),
                name="one_active_seat_per_user",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.seat} ({self.get_status_display()})"


class SeatCreditAccount(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="seat_credit")
    score = models.PositiveSmallIntegerField(default=100)
    suspended_until = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user}: {self.score}"


class SeatCreditEvent(models.Model):
    account = models.ForeignKey(SeatCreditAccount, on_delete=models.CASCADE, related_name="events")
    reservation = models.ForeignKey(SeatReservation, on_delete=models.SET_NULL, null=True, blank=True)
    change = models.SmallIntegerField()
    reason = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.account.user}: {self.change:+d} ({self.reason})"
