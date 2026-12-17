from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, connections
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from books.catalog_stock import adjust_copies
from books.models import Author, Book, BookCopy, Category
from users.models import CustomUser, Notification, Role
from .models import LibraryPolicy, Loan, Reservation
from .services import CirculationService


class CirculationServiceTests(TestCase):
    def setUp(self):
        reader_role = Role.objects.get(role_name="Reader")
        self.reader = CustomUser.objects.create_user(
            username="reader",
            email="reader@example.test",
            password="safe-test-password",
            first_name="读者",
            role=reader_role,
        )
        author = Author.objects.create(author_name="测试作者")
        category = Category.objects.create(category_name="文学")
        self.book = Book.objects.create(
            title="测试图书",
            author=author,
            category=category,
            total_copies=1,
            available_copies=1,
        )
        self.copy = BookCopy.objects.create(
            book=self.book,
            barcode="TEST-001",
            status="Available",
        )

    def test_borrow_updates_copy_and_catalog_count(self):
        loan = CirculationService.borrow_book(self.reader, self.copy)

        self.copy.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(loan.status, "Active")
        self.assertEqual(loan.due_date, timezone.localdate() + timedelta(days=14))
        self.assertEqual(self.copy.status, "Issued")
        self.assertEqual(self.book.available_copies, 0)


    def test_return_restores_copy_and_rejects_second_return(self):
        loan = CirculationService.borrow_book(self.reader, self.copy)

        loan, fine = CirculationService.return_book(loan)

        self.copy.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(loan.return_date, timezone.localdate())
        self.assertEqual(fine, 0)
        self.assertEqual(self.copy.status, "Available")
        self.assertEqual(self.book.available_copies, 1)
        with self.assertRaises(ValidationError):
            CirculationService.return_book(loan)

    def test_reader_can_reserve_when_no_copy_is_available(self):
        CirculationService.borrow_book(self.reader, self.copy)

        reservation = CirculationService.reserve_book(self.reader, self.book)

        self.assertEqual(reservation.status, "Pending")
        with self.assertRaises(ValidationError):
            CirculationService.reserve_book(self.reader, self.book)

    def test_reservation_post_shows_success_on_book_page(self):
        CirculationService.borrow_book(self.reader, self.copy)
        self.client.force_login(self.reader)

        response = self.client.post(
            reverse("circulation:reserve_book", args=[self.book.id])
        )

        self.assertRedirects(
            response,
            reverse("books:book_detail", args=[self.book.id]),
        )
        page = self.client.get(response.url)
        self.assertContains(page, "已预约")
        self.assertEqual(Reservation.objects.filter(user=self.reader).count(), 1)

    def test_return_success_alert_has_a_working_dismiss_action(self):
        self.client.force_login(self.reader)

        page = self.client.get(reverse("circulation:my_books"))

        self.assertContains(page, "data-dismiss-alert")
        self.assertContains(page, "button.closest('.alert')?.remove()")


class LibraryPolicyTests(TestCase):
    def setUp(self):
        self.admin = CustomUser.objects.create_superuser(
            username="loan-policy-admin",
            email="loan-policy-admin@example.test",
            password="safe-test-password",
        )
        self.reader = CustomUser.objects.create_user(
            username="loan-policy-reader",
            email="loan-policy-reader@example.test",
            password="safe-test-password",
        )
        self.book = Book.objects.create(title="借期规则测试", total_copies=2, available_copies=2)
        self.copies = [
            BookCopy.objects.create(book=self.book, barcode=f"POLICY-{index}")
            for index in (1, 2)
        ]

    def test_admin_can_change_default_loan_days_for_future_loans(self):
        old_loan = CirculationService.borrow_book(self.reader, self.copies[0])
        old_due_date = old_loan.due_date

        self.client.force_login(self.admin)
        page = self.client.get(reverse("loan_policy"))
        self.assertContains(page, "css/loan-policy.css")
        self.assertContains(page, "loan-policy-heading")
        self.assertContains(page, "返回管理主页")
        response = self.client.post(reverse("loan_policy"), {"default_loan_days": "30"})

        self.assertRedirects(response, reverse("loan_policy"))
        self.assertEqual(LibraryPolicy.get_solo().default_loan_days, 30)
        old_loan.refresh_from_db()
        self.assertEqual(old_loan.due_date, old_due_date)
        self.assertEqual(
            self.client.get(reverse("books:book_detail", args=[self.book.pk])).context["borrow_days"],
            30,
        )
        new_loan = CirculationService.borrow_book(self.reader, self.copies[1])
        self.assertEqual(new_loan.due_date, timezone.localdate() + timedelta(days=30))

    def test_only_admin_can_change_default_loan_days(self):
        self.client.force_login(self.reader)
        response = self.client.post(reverse("loan_policy"), {"default_loan_days": "30"})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(LibraryPolicy.get_solo().default_loan_days, 14)

    def test_librarian_cannot_change_default_loan_days(self):
        librarian = CustomUser.objects.create_user(
            username="loan-policy-librarian",
            email="loan-policy-librarian@example.test",
            password="safe-test-password",
            role=Role.objects.get(role_name="Librarian"),
        )
        self.client.force_login(librarian)
        response = self.client.get(reverse("loan_policy"))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(LibraryPolicy.get_solo().default_loan_days, 14)

    def test_invalid_loan_days_are_rejected(self):
        self.client.force_login(self.admin)
        for value in ("0", "-3", "not-a-number"):
            with self.subTest(value=value):
                response = self.client.post(reverse("loan_policy"), {"default_loan_days": value})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(LibraryPolicy.get_solo().default_loan_days, 14)


class ReservationQueueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        role = Role.objects.get(role_name="Reader")
        cls.borrower, cls.first, cls.second = [
            CustomUser.objects.create_user(username=name, email=f"{name}@example.test", role=role)
            for name in ("queue-borrower", "queue-first", "queue-second")
        ]
        cls.book = Book.objects.create(
            title="预约测试图书", total_copies=1, available_copies=1,
        )
        cls.copy = BookCopy.objects.create(book=cls.book, barcode="QUEUE-1")

    def setUp(self):
        self.book_url = reverse("books:book_detail", args=[self.book.pk])
        self.loan = CirculationService.borrow_book(self.borrower, self.copy)
        self.first_request = CirculationService.reserve_book(self.first, self.book)
        self.second_request = CirculationService.reserve_book(self.second, self.book)

    def assert_copy(self, status, available, open_loans):
        self.copy.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(self.copy.status, status)
        self.assertEqual(self.book.available_copies, available)
        self.assertEqual(Loan.objects.filter(copy=self.copy, status__in=["Active", "Overdue"]).count(), open_loans)

    def return_and_offer(self):
        now = timezone.now()
        with patch("circulation.services.timezone.now", return_value=now):
            CirculationService.return_book(self.loan)
        self.first_request.refresh_from_db()
        self.second_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)
        self.assertEqual(self.first_request.held_copy_id, self.copy.pk)
        self.assertEqual(self.first_request.pickup_deadline, now + timedelta(hours=24))
        self.assertEqual(self.second_request.status, Reservation.Status.PENDING)
        self.assertEqual(self.first_request.expiry_date, timezone.localdate(now) + timedelta(days=7))
        self.assert_copy("Reserved", 0, 0)
        return now

    def test_fifo_return_and_pickup_through_authenticated_pages(self):
        borrower_client = Client()
        borrower_client.force_login(self.borrower)
        response = borrower_client.post(reverse("circulation:return_book", args=[self.loan.pk]))
        self.assertRedirects(response, reverse("circulation:my_books"))
        self.first_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)
        self.assertEqual(self.first_request.held_copy_id, self.copy.pk)
        self.second_request.refresh_from_db()
        self.assertEqual(self.second_request.status, Reservation.Status.PENDING)
        self.assert_copy("Reserved", 0, 0)
        notices = Notification.objects.filter(title="预约图书待领取")
        self.assertEqual(list(notices.values_list("user_id", flat=True)), [self.first.pk])

        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.first)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "待领取")
        self.assertContains(dashboard, "领取截止")
        self.assertContains(dashboard, "借阅期限 14 天")
        detail = self.client.get(self.book_url)
        self.assertContains(detail, "借阅已保留副本")
        path = reverse("circulation:claim_reservation", args=[self.first_request.pk])
        self.assertEqual(self.client.post(path).status_code, 403)
        csrf = self.client.cookies["csrftoken"].value
        response = self.client.post(path, {"csrfmiddlewaretoken": csrf})
        self.assertRedirects(response, self.book_url)
        self.assertContains(self.client.get(self.book_url), "已完成")
        self.assertContains(self.client.get(reverse("dashboard")), "已完成")
        self.first_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.FULFILLED)
        claim_loan = Loan.objects.get(copy=self.copy, status="Active")
        self.assertEqual(claim_loan.user_id, self.first.pk)
        self.assertEqual(claim_loan.due_date, timezone.localdate() + timedelta(days=14))
        loan_page = self.client.get(reverse("circulation:my_books"))
        self.assertContains(loan_page, "默认借阅期限 14 天")
        self.assertContains(loan_page, "应还日期")
        self.assert_copy("Issued", 0, 1)

    def test_non_owner_cannot_claim_cancel_or_directly_borrow(self):
        self.return_and_offer()
        self.client.force_login(self.second)
        for action in ("claim_reservation", "cancel_reservation"):
            self.assertEqual(self.client.post(reverse(f"circulation:{action}", args=[self.first_request.pk])).status_code, 404)
        response = self.client.post(
            reverse("circulation:borrow_book", args=[self.copy.pk]), headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 400)
        self.assert_copy("Reserved", 0, 0)
        self.first_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)

    def test_cancel_reassigns_and_last_cancel_releases_to_inventory(self):
        arrived = self.return_and_offer()
        with patch("circulation.services.timezone.now", return_value=arrived + timedelta(hours=1)):
            CirculationService.cancel_reservation(self.first, self.first_request)
        self.first_request.refresh_from_db()
        self.second_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.CANCELLED)
        self.assertIsNone(self.first_request.held_copy_id)
        self.assertEqual(self.second_request.status, Reservation.Status.READY)
        self.assertEqual(self.second_request.pickup_deadline, arrived + timedelta(hours=25))
        self.assert_copy("Reserved", 0, 0)
        CirculationService.cancel_reservation(self.second, self.second_request)
        self.assert_copy("Available", 1, 0)
        with self.assertRaises(ValidationError):
            CirculationService.cancel_reservation(self.second, self.second_request)
        self.assert_copy("Available", 1, 0)

    def test_overdue_claim_rejected_and_reassigned_without_scheduler(self):
        self.return_and_offer()
        deadline = self.first_request.pickup_deadline
        with patch("circulation.services.timezone.now", return_value=deadline):
            with self.assertRaises(ValidationError):
                CirculationService.claim_reservation(self.first, self.first_request)
        self.first_request.refresh_from_db()
        self.second_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.EXPIRED)
        self.assertEqual(self.second_request.status, Reservation.Status.READY)
        self.assertEqual(self.second_request.pickup_deadline, deadline + timedelta(hours=24))
        self.assert_copy("Reserved", 0, 0)

    def test_expiry_command_ignores_expired_waiter_and_releases_last_hold(self):
        self.return_and_offer()
        today = timezone.localdate()
        Reservation.objects.filter(pk=self.second_request.pk).update(expiry_date=today - timedelta(days=1))
        with patch("circulation.reservations.timezone.now", return_value=self.first_request.pickup_deadline):
            call_command("expire_reservations", stdout=StringIO())
            call_command("expire_reservations", stdout=StringIO())
        self.assert_copy("Available", 1, 0)
        self.assertEqual(Reservation.objects.filter(status=Reservation.Status.EXPIRED).count(), 2)
        self.assertEqual(Notification.objects.filter(title="图书预约已过期").count(), 2)

    def test_denied_pickup_keeps_the_hold_and_retry_completes_only_once(self):
        self.return_and_offer()
        self.first.borrowing_limit = 0
        self.first.save(update_fields=["borrowing_limit"])
        with self.assertRaises(ValidationError):
            CirculationService.claim_reservation(self.first, self.first_request)
        self.first_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)
        self.assert_copy("Reserved", 0, 0)

        self.first.borrowing_limit = 1
        self.first.save(update_fields=["borrowing_limit"])
        CirculationService.claim_reservation(self.first, self.first_request)
        with self.assertRaises(ValidationError):
            CirculationService.claim_reservation(self.first, self.first_request)
        with self.assertRaises(ValidationError):
            CirculationService.return_book(self.loan)
        self.assert_copy("Issued", 0, 1)

    def test_added_copies_fill_queue_and_held_copy_cannot_be_removed(self):
        adjust_copies(self.book, "add", 2)
        self.first_request.refresh_from_db()
        self.second_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)
        self.assertEqual(self.second_request.status, Reservation.Status.READY)
        self.assertLess(self.first_request.held_copy_id, self.second_request.held_copy_id)
        self.assert_copy("Issued", 0, 1)
        with self.assertRaises(ValidationError):
            adjust_copies(self.book, "remove", 1)
        self.assertEqual(self.book.copies.filter(status="Reserved").count(), 2)

    def test_pickup_rolls_back_loan_and_copy_when_reservation_update_fails(self):
        self.return_and_offer()
        with patch.object(Reservation, "save", side_effect=RuntimeError("test pickup failure")):
            with self.assertRaises(RuntimeError):
                CirculationService.claim_reservation(self.first, self.first_request)
        self.first_request.refresh_from_db()
        self.assertEqual(self.first_request.status, Reservation.Status.READY)
        self.assert_copy("Reserved", 0, 0)


class ReservationMigrationTests(TransactionTestCase):
    def test_existing_rows_keep_history_and_duplicate_pending_rows_are_closed(self):
        previous = ("circulation", "0002_initial")
        current = ("circulation", "0003_reservation_pickup_queue")
        executor = MigrationExecutor(connection)
        executor.migrate([previous])
        try:
            legacy = executor.loader.project_state([previous, ("books", "0006_category_name_limit")]).apps
            user_model = legacy.get_model("users", "CustomUser")
            role, _ = legacy.get_model("users", "Role").objects.get_or_create(role_name="Reader")
            reader = user_model.objects.create(username="legacy-reader", email="legacy@example.test", role=role)
            book = legacy.get_model("books", "Book").objects.create(title="旧预约馆藏")
            table = legacy.get_model("circulation", "Reservation")
            expiry = timezone.localdate() + timedelta(days=1)
            oldest = table.objects.create(book=book, user=reader, expiry_date=expiry, status="Pending")
            duplicate = table.objects.create(book=book, user=reader, expiry_date=expiry, status="Pending")
            history = table.objects.create(book=book, user=reader, expiry_date=expiry, status="Fulfilled")
            stale = table.objects.create(book=book, user=reader, expiry_date=expiry - timedelta(days=2), status="Pending")
        finally:
            MigrationExecutor(connection).migrate([current])
        self.assertEqual(
            dict(Reservation.objects.filter(book_id=book.pk).values_list("pk", "status")),
            {oldest.pk: "Pending", duplicate.pk: "Cancelled", history.pk: "Fulfilled", stale.pk: "Expired"},
        )
        self.assertFalse(Reservation.objects.exclude(held_copy__isnull=True).exists())


class SQLiteLastCopyTests(TransactionTestCase):
    def setUp(self):
        if connection.vendor != "sqlite" or "memory" in str(connection.settings_dict["NAME"]):
            self.skipTest("Run on file-backed SQLite to exercise its production lock behavior.")
        role, _ = Role.objects.get_or_create(role_name="Reader")
        self.readers = [
            CustomUser.objects.create_user(username=name, email=f"{name}@example.test", role=role)
            for name in ("race-borrower", "race-first", "race-second")
        ]
        self.book = Book.objects.create(title="最后一册", total_copies=1, available_copies=1)
        self.copy = BookCopy.objects.create(book=self.book, barcode="RACE-1")

    @staticmethod
    def run_concurrently(operation, inputs):
        start = Barrier(2, timeout=5)

        def attempt(value):
            try:
                start.wait()
                operation(value)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            return list(workers.map(attempt, inputs))

    def assert_inventory(self, status, open_loans):
        self.book.refresh_from_db()
        self.copy.refresh_from_db()
        self.assertEqual(self.book.available_copies, 0)
        self.assertEqual(self.copy.status, status)
        self.assertEqual(Loan.objects.filter(copy=self.copy, status="Active").count(), open_loans)

    def test_concurrent_borrow_only_creates_one_open_loan(self):
        result = self.run_concurrently(lambda reader: CirculationService.borrow_book(reader, self.copy), self.readers[:2])
        self.assertCountEqual(result, [True, False])
        self.assert_inventory("Issued", 1)

    def test_concurrent_claim_and_cancel_only_allow_one_transition(self):
        borrower, first, second = self.readers
        loan = CirculationService.borrow_book(borrower, self.copy)
        hold = CirculationService.reserve_book(first, self.book)
        waiting = CirculationService.reserve_book(second, self.book)
        CirculationService.return_book(loan)
        claim_won, cancel_won = self.run_concurrently(
            lambda operation: operation(first, hold),
            [CirculationService.claim_reservation, CirculationService.cancel_reservation],
        )
        self.assertCountEqual([claim_won, cancel_won], [True, False])
        hold.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual(hold.status, Reservation.Status.FULFILLED if claim_won else Reservation.Status.CANCELLED)
        self.assertEqual(waiting.status, Reservation.Status.PENDING if claim_won else Reservation.Status.READY)
        self.assert_inventory("Issued" if claim_won else "Reserved", int(claim_won))
