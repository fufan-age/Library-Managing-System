from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from books.models import Book
from users.models import CustomUser
from users.notifications import create_notification

from .models import Fine, LibraryPolicy, Loan, Reservation
from .reservations import WAITING_DAYS, reconcile_queue, release_hold


class CirculationService:
    FINE_PER_DAY = Decimal('5.00')
    MAX_RENEW_DAYS = 7
    MAX_RENEWS = 2

    @staticmethod
    def _book_operation(book_id, operation, *args):
        with transaction.atomic():
            book = Book.objects.select_for_update().filter(pk=book_id).first()
            if book is None:
                raise ValidationError("该书目已下架。")
            now = timezone.now()
            reconcile_queue(book, now)
            # Keep expiry and reassignment even when the requested action is rejected.
            try:
                with transaction.atomic():
                    return operation(book, now, *args)
            except ValidationError as exc:
                failure = exc
        raise failure

    @staticmethod
    def borrow_book(user, copy):
        return CirculationService._book_operation(copy.book_id, CirculationService._borrow, user.pk, copy.pk)

    @staticmethod
    def _borrow(book, now, user_id, copy_id):
        copy = book.copies.filter(pk=copy_id, status="Available").first()
        if copy is None:
            raise ValidationError("该副本当前不可直接借阅。")
        return CirculationService._issue_copy(book, now, user_id, copy)

    @staticmethod
    def _issue_copy(book, now, user_id, copy):
        user = CustomUser.objects.select_for_update().get(pk=user_id)
        if user.total_fines > 0:
            raise ValidationError("请先结清欠费再办理借阅。")
        active_loans = Loan.objects.filter(user=user, status__in=["Active", "Overdue"]).count()
        if active_loans >= user.borrowing_limit:
            raise ValidationError(f"你已达到借阅上限（{user.borrowing_limit} 册）。")

        loan_days = LibraryPolicy.get_solo().default_loan_days
        due_date = timezone.localdate(now) + timedelta(days=loan_days)
        loan = Loan.objects.create(user=user, copy=copy, due_date=due_date, status="Active")
        copy.status = "Issued"
        copy.save(update_fields=["status"])
        Book.objects.filter(pk=book.pk).update(available_copies=book.copies.filter(status="Available").count())
        create_notification(
            user, "借阅成功", f"已借阅《{book.title}》，应还日期 {due_date}。",
            link=reverse("circulation:my_books"),
        )
        return loan

    @staticmethod
    def return_book(loan):
        return CirculationService._book_operation(loan.copy.book_id, CirculationService._return, loan.pk)

    @staticmethod
    def _return(book, now, loan_id):
        loan = Loan.objects.select_for_update().get(pk=loan_id, copy__book=book)
        if loan.status not in ("Active", "Overdue"):
            raise ValidationError("该借阅单当前不可归还。")

        today = timezone.localdate(now)
        loan.return_date = today
        loan.status = "Returned"
        fine_amount = Decimal("0.00")
        if loan.due_date < today:
            fine_amount = (today - loan.due_date).days * CirculationService.FINE_PER_DAY
            loan.fine_amount = fine_amount
            user = CustomUser.objects.select_for_update().get(pk=loan.user_id)
            Fine.objects.create(loan=loan, user=user, amount=fine_amount, status="Unpaid")
            user.total_fines += fine_amount
            user.save(update_fields=["total_fines"])
        loan.save(update_fields=["return_date", "status", "fine_amount"])

        book.copies.filter(pk=loan.copy_id).update(status="Available")
        reconcile_queue(book, now)
        if fine_amount:
            create_notification(
                loan.user, "Fine Applied", f'A fine of ₹{fine_amount} was applied for overdue book "{book.title}".',
                notification_type="fine", link=reverse("fine_history"), send_email=True,
            )
        else:
            create_notification(
                loan.user, "归还成功", f"已归还《{book.title}》。",
                link=reverse("circulation:my_books"),
            )
        return loan, fine_amount

    @staticmethod
    @transaction.atomic
    def renew_book(loan):
        # Acquire locks in the same order as return so stale requests cannot undo a return.
        Book.objects.select_for_update().get(pk=loan.copy.book_id)
        loan = Loan.objects.select_for_update().get(pk=loan.pk)
        if loan.status not in ['Active', 'Overdue']:
            raise ValidationError("Only active or overdue loans can be renewed.")

        if loan.fine_amount and loan.fine_amount > 0:
            raise ValidationError("Please clear the fine before renewing.")

        loan.due_date = loan.due_date + timedelta(days=CirculationService.MAX_RENEW_DAYS)
        loan.status = 'Active'
        loan.save(update_fields=["due_date", "status"])
        create_notification(
            loan.user, "Book Renewed",
            f'Your book "{loan.copy.book.title}" was renewed. New due date: {loan.due_date}.',
            link=reverse("circulation:my_books"),
        )
        return loan

    @staticmethod
    def reserve_book(user, book):
        return CirculationService._book_operation(book.pk, CirculationService._reserve, user.pk)

    @staticmethod
    def _reserve(book, now, user_id):
        if Reservation.objects.filter(
            user_id=user_id, book=book, status__in=Reservation.ACTIVE_STATUSES
        ).exists():
            raise ValidationError("你已有这本书的有效预约。")
        if book.copies.filter(status="Available").exists():
            raise ValidationError("这本书当前有可借副本，请直接借阅。")

        reservation = Reservation.objects.create(
            user_id=user_id, book=book, expiry_date=timezone.localdate(now) + timedelta(days=WAITING_DAYS),
        )
        create_notification(
            reservation.user, "图书预约已提交", f"《{book.title}》已加入预约队列。",
            notification_type="reservation", link=reverse("dashboard"),
        )
        return reservation

    @staticmethod
    def claim_reservation(user, reservation):
        return CirculationService._book_operation(
            reservation.book_id, CirculationService._claim, user.pk, reservation.pk,
        )

    @staticmethod
    def _claim(book, now, user_id, reservation_id):
        reservation = Reservation.objects.filter(
            pk=reservation_id, book=book, user_id=user_id, status=Reservation.Status.READY,
        ).first()
        if reservation is None:
            raise ValidationError("这条预约当前不可领取，请查看最新状态。")
        copy = book.copies.filter(pk=reservation.held_copy_id, status="Reserved").first()
        if copy is None:
            raise ValidationError("保留副本当前不可领取，请联系馆员。")

        loan = CirculationService._issue_copy(book, now, user_id, copy)
        reservation.status = Reservation.Status.FULFILLED
        reservation.save(update_fields=["status"])
        return loan

    @staticmethod
    def cancel_reservation(user, reservation):
        return CirculationService._book_operation(
            reservation.book_id, CirculationService._cancel, user.pk, reservation.pk,
        )

    @staticmethod
    def _cancel(book, now, user_id, reservation_id):
        reservation = Reservation.objects.filter(
            pk=reservation_id, book=book, user_id=user_id, status__in=Reservation.ACTIVE_STATUSES,
        ).first()
        if reservation is None:
            raise ValidationError("这条预约已结束，请查看最新状态。")
        release_hold(book, reservation, Reservation.Status.CANCELLED)
        reconcile_queue(book, now)
