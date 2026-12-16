from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from books.models import Book
from users.notifications import create_notification

from .models import Reservation


WAITING_DAYS = 7
PICKUP_WINDOW = timedelta(hours=24)


def _expired(now):
    return Q(status=Reservation.Status.PENDING, expiry_date__lt=timezone.localdate(now)) | Q(
        status=Reservation.Status.READY, pickup_deadline__lte=now
    )


def _ineligible_reader():
    return ~Q(user__is_active=True, user__role__role_name="Reader")


def release_hold(book, reservation, status):
    if reservation.held_copy_id:
        book.copies.filter(pk=reservation.held_copy_id, status="Reserved").update(status="Available")
    reservation.status = status
    reservation.held_copy = None
    reservation.save(update_fields=["status", "held_copy"])


def reconcile_queue(book, now):
    """Run inside the transaction that locked this book and its queue."""
    reservations = Reservation.objects.filter(book=book)
    closed = list(
        reservations.filter(status__in=Reservation.ACTIVE_STATUSES)
        .filter(_expired(now) | _ineligible_reader())
        .select_related("user")
    )
    expired_count = 0
    for reservation in closed:
        expired = (
            reservation.pickup_deadline <= now
            if reservation.status == Reservation.Status.READY
            else reservation.expiry_date < timezone.localdate(now)
        )
        status = Reservation.Status.EXPIRED if expired else Reservation.Status.CANCELLED
        release_hold(book, reservation, status)
        if expired:
            expired_count += 1
            create_notification(
                reservation.user, "图书预约已过期", f"《{book.title}》的预约已过期。",
                notification_type="reservation", link=reverse("dashboard"),
            )

    waiting = reservations.filter(status=Reservation.Status.PENDING).select_related("user")
    available = book.copies.filter(status="Available").order_by("pk")
    for copy, reservation in zip(available, waiting.order_by("reservation_date", "pk")):
        copy.status = "Reserved"
        copy.save(update_fields=["status"])
        reservation.status = Reservation.Status.READY
        reservation.held_copy = copy
        reservation.pickup_deadline = now + PICKUP_WINDOW
        reservation.save(update_fields=["status", "held_copy", "pickup_deadline"])
        create_notification(
            reservation.user, "预约图书待领取", f"《{book.title}》已为你保留 24 小时，请在截止前领取。",
            notification_type="reservation", link=reverse("books:book_detail", args=[book.pk]),
        )

    Book.objects.filter(pk=book.pk).update(available_copies=book.copies.filter(status="Available").count())
    return expired_count


def refresh_reservations(book_ids=None):
    """Refresh overdue or newly fulfillable queues without locking unchanged books."""
    now = timezone.now()
    active = Reservation.objects.filter(status__in=Reservation.ACTIVE_STATUSES, book__deleted_at__isnull=True)
    if book_ids is not None:
        active = active.filter(book_id__in=book_ids)
    affected = list(
        active.filter(
            _expired(now) | _ineligible_reader()
            | Q(status=Reservation.Status.PENDING, book__copies__status="Available")
        ).order_by("book_id").values_list("book_id", flat=True).distinct()
    )
    expired_count = 0
    for book_id in affected:
        with transaction.atomic():
            book = Book.objects.select_for_update().filter(pk=book_id).first()
            if book:
                expired_count += reconcile_queue(book, timezone.now())
    return expired_count
