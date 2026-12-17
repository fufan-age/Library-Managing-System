from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import ACTIVE_RESERVATION_STATUSES, Seat, SeatCreditAccount, SeatCreditEvent, SeatReservation

CHECKIN_MINUTES = 15
MAX_AWAY_MINUTES = 30
VIOLATION_POINTS = 5
ON_TIME_POINTS = 1
MINIMUM_SCORE = 80
SUSPENSION_DAYS = 7


def _credit_account(user):
    return SeatCreditAccount.objects.get_or_create(user=user)[0]


def _change_credit(reservation, change, reason, now):
    account = SeatCreditAccount.objects.select_for_update().filter(user=reservation.user).first()
    if account is None:
        account = SeatCreditAccount.objects.create(user=reservation.user)
    account.score = max(0, account.score + change)
    if account.score < MINIMUM_SCORE:
        account.suspended_until = now + timedelta(days=SUSPENSION_DAYS)
    account.save(update_fields=("score", "suspended_until"))
    SeatCreditEvent.objects.create(
        account=account,
        reservation=reservation,
        change=change,
        reason=reason,
    )


def _violate(reservation, reason, now):
    reservation.status = SeatReservation.Status.VIOLATED
    reservation.violation_reason = reason
    reservation.finished_at = now
    reservation.save(update_fields=("status", "violation_reason", "finished_at"))
    _change_credit(reservation, -VIOLATION_POINTS, reason, now)


@transaction.atomic
def process_expired_reservations(now=None):
    now = now or timezone.now()
    expired_ids = list(
        SeatReservation.objects.filter(
            status=SeatReservation.Status.PENDING,
            checkin_deadline__lte=now,
        ).values_list("id", flat=True)
    )
    for reservation_id in expired_ids:
        reservation = SeatReservation.objects.select_for_update().select_related("user").get(id=reservation_id)
        if reservation.status == SeatReservation.Status.PENDING and reservation.checkin_deadline <= now:
            _violate(reservation, "预约后 15 分钟内未签到", now)

    away_cutoff = now - timedelta(minutes=MAX_AWAY_MINUTES)
    away_ids = list(
        SeatReservation.objects.filter(
            status=SeatReservation.Status.AWAY,
            leave_started_at__lte=away_cutoff,
        ).values_list("id", flat=True)
    )
    for reservation_id in away_ids:
        reservation = SeatReservation.objects.select_for_update().select_related("user").get(id=reservation_id)
        if (
            reservation.status == SeatReservation.Status.AWAY
            and reservation.leave_started_at
            and reservation.leave_started_at <= away_cutoff
        ):
            _violate(reservation, "暂离超过 30 分钟", now)


@transaction.atomic
def reserve_seat(user, seat_id, now=None):
    now = now or timezone.now()
    process_expired_reservations(now)
    account = _credit_account(user)
    if account.score < MINIMUM_SCORE or (account.suspended_until and account.suspended_until > now):
        raise ValidationError("信用分不足或仍在暂停期，暂时不能预约座位。")
    if SeatReservation.objects.filter(user=user, status__in=("pending", "active", "away")).exists():
        raise ValidationError("你已有一笔未结束的座位预约。")

    try:
        seat = Seat.objects.select_for_update().get(id=seat_id, is_active=True)
        reservation = SeatReservation.objects.create(
            seat=seat,
            user=user,
            status=SeatReservation.Status.PENDING,
            checkin_deadline=now + timedelta(minutes=CHECKIN_MINUTES),
        )
    except Seat.DoesNotExist as exc:
        raise ValidationError("该座位不存在或暂不可用。") from exc
    except IntegrityError as exc:
        raise ValidationError("该座位刚被其他读者预约，请刷新座位图。") from exc
    return reservation


@transaction.atomic
def cancel_reservation(reservation, now=None):
    if reservation.status != SeatReservation.Status.PENDING:
        raise ValidationError("只有待签到的预约可以取消。")
    reservation.status = SeatReservation.Status.CANCELLED
    reservation.finished_at = now or timezone.now()
    reservation.save(update_fields=("status", "finished_at"))
    return reservation


@transaction.atomic
def check_in(reservation, token, now=None):
    now = now or timezone.now()
    reservation = SeatReservation.objects.select_for_update().select_related("user").get(id=reservation.id)
    if str(reservation.checkin_token) != str(token):
        raise ValidationError("签到码无效。")
    if reservation.status != SeatReservation.Status.PENDING:
        raise ValidationError("该预约当前不能签到。")
    if reservation.checkin_deadline <= now:
        _violate(reservation, "预约后 15 分钟内未签到", now)
        return reservation
    reservation.status = SeatReservation.Status.ACTIVE
    reservation.checked_in_at = now
    reservation.save(update_fields=("status", "checked_in_at"))
    return reservation


@transaction.atomic
def start_temporary_leave(reservation, now=None):
    if reservation.status != SeatReservation.Status.ACTIVE:
        raise ValidationError("只有签到后正在使用的座位可以暂离。")
    reservation.status = SeatReservation.Status.AWAY
    reservation.leave_started_at = now or timezone.now()
    reservation.save(update_fields=("status", "leave_started_at"))
    return reservation


@transaction.atomic
def return_from_temporary_leave(reservation, now=None):
    now = now or timezone.now()
    reservation = SeatReservation.objects.select_for_update().select_related("user").get(id=reservation.id)
    if reservation.status != SeatReservation.Status.AWAY or not reservation.leave_started_at:
        raise ValidationError("当前没有待返回的暂离记录。")
    if reservation.leave_started_at + timedelta(minutes=MAX_AWAY_MINUTES) <= now:
        _violate(reservation, "暂离超过 30 分钟", now)
        return reservation
    reservation.status = SeatReservation.Status.ACTIVE
    reservation.leave_started_at = None
    reservation.save(update_fields=("status", "leave_started_at"))
    return reservation


@transaction.atomic
def finish_reservation(reservation, now=None):
    now = now or timezone.now()
    reservation = SeatReservation.objects.select_for_update().select_related("user").get(id=reservation.id)
    if reservation.status not in (SeatReservation.Status.ACTIVE, SeatReservation.Status.AWAY):
        raise ValidationError("当前预约不能结束。")
    if reservation.status == SeatReservation.Status.AWAY and reservation.leave_started_at:
        if reservation.leave_started_at + timedelta(minutes=MAX_AWAY_MINUTES) <= now:
            _violate(reservation, "暂离超过 30 分钟", now)
            return reservation
    reservation.status = SeatReservation.Status.COMPLETED
    reservation.finished_at = now
    reservation.leave_started_at = None
    reservation.save(update_fields=("status", "finished_at", "leave_started_at"))
    _change_credit(reservation, ON_TIME_POINTS, "按时离馆", now)
    return reservation
