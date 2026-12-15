from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from books.models import Author, Book, BookCopy, Category
from users.models import CustomUser, Role
from .models import Loan, Reservation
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
        self.assertEqual(self.copy.status, "Issued")
        self.assertEqual(self.book.available_copies, 0)

    def test_return_restores_copy_and_rejects_second_return(self):
        loan = CirculationService.borrow_book(self.reader, self.copy)

        loan, fine = CirculationService.return_book(loan)

        self.copy.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(loan.return_date, date.today())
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
