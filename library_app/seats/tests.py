from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import CustomUser, Role

from .models import Seat, SeatCreditAccount, SeatCreditEvent, SeatReservation
from .services import (
    check_in,
    finish_reservation,
    process_expired_reservations,
    reserve_seat,
    return_from_temporary_leave,
    start_temporary_leave,
)


class SeatReservationTests(TestCase):
    def setUp(self):
        self.reader_role = Role.objects.get(role_name="Reader")
        self.staff_role = Role.objects.get(role_name="Librarian")
        self.reader = CustomUser.objects.create_user(
            username="seat-reader",
            email="seat-reader@example.test",
            password="safe-test-password",
            first_name="座位读者",
            role=self.reader_role,
        )
        self.staff = CustomUser.objects.create_user(
            username="seat-staff",
            email="seat-staff@example.test",
            password="safe-test-password",
            first_name="馆员",
            role=self.staff_role,
        )
        self.seat = Seat.objects.create(
            floor="1F",
            code="A01",
            zone="演示样例",
            near_window=True,
            has_power=True,
        )

    def test_reservation_blocks_seat_until_cancelled_or_finished(self):
        now = timezone.now()
        reservation = reserve_seat(self.reader, self.seat.id, now)

        self.assertEqual(reservation.status, SeatReservation.Status.PENDING)
        self.assertEqual(reservation.checkin_deadline, now + timedelta(minutes=15))
        with self.assertRaises(ValidationError):
            reserve_seat(self.reader, self.seat.id, now)

    def test_second_reader_cannot_take_an_active_seat(self):
        second_reader = CustomUser.objects.create_user(
            username="seat-reader-2",
            email="seat-reader-2@example.test",
            password="safe-test-password",
            role=self.reader_role,
        )
        reserve_seat(self.reader, self.seat.id)

        with self.assertRaises(ValidationError):
            reserve_seat(second_reader, self.seat.id)

    def test_checkin_and_finish_update_credit(self):
        now = timezone.now()
        reservation = reserve_seat(self.reader, self.seat.id, now)

        reservation = check_in(reservation, reservation.checkin_token, now + timedelta(minutes=3))
        self.assertEqual(reservation.status, SeatReservation.Status.ACTIVE)
        finish_reservation(reservation, now + timedelta(hours=2))

        account = SeatCreditAccount.objects.get(user=self.reader)
        self.assertEqual(account.score, 101)
        self.assertEqual(SeatCreditEvent.objects.filter(account=account).count(), 1)

    def test_missed_checkin_releases_seat_and_deducts_credit(self):
        now = timezone.now()
        reservation = reserve_seat(self.reader, self.seat.id, now)

        process_expired_reservations(now + timedelta(minutes=16))

        reservation.refresh_from_db()
        self.assertEqual(reservation.status, SeatReservation.Status.VIOLATED)
        self.assertEqual(SeatCreditAccount.objects.get(user=self.reader).score, 95)
        next_reader = CustomUser.objects.create_user(
            username="seat-reader-2",
            email="seat-reader-2@example.test",
            password="safe-test-password",
            role=self.reader_role,
        )
        self.assertEqual(reserve_seat(next_reader, self.seat.id, now + timedelta(minutes=17)).seat, self.seat)

    def test_temporary_leave_timeout_records_violation(self):
        now = timezone.now()
        reservation = reserve_seat(self.reader, self.seat.id, now)
        reservation = check_in(reservation, reservation.checkin_token, now + timedelta(minutes=2))
        reservation = start_temporary_leave(reservation, now + timedelta(minutes=10))

        result = return_from_temporary_leave(reservation, now + timedelta(minutes=41))

        self.assertEqual(result.status, SeatReservation.Status.VIOLATED)
        self.assertEqual(SeatCreditAccount.objects.get(user=self.reader).score, 95)

    def test_credit_below_eighty_pauses_reservations(self):
        SeatCreditAccount.objects.create(user=self.reader, score=79, suspended_until=timezone.now())

        with self.assertRaises(ValidationError):
            reserve_seat(self.reader, self.seat.id)

    def test_timed_suspension_ends_at_its_exact_deadline(self):
        now = timezone.now()
        SeatCreditAccount.objects.create(user=self.reader, score=80, suspended_until=now + timedelta(hours=1))

        with self.assertRaises(ValidationError):
            reserve_seat(self.reader, self.seat.id, now)
        self.assertEqual(reserve_seat(self.reader, self.seat.id, now + timedelta(hours=1)).seat, self.seat)

    def test_reader_cannot_open_staff_dashboard(self):
        self.client.force_login(self.reader)

        response = self.client.get(reverse("seats:dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_guest_seat_page_redirects_to_login_with_return_target(self):
        response = self.client.get(reverse("seats:seat_map"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertIn("next=", response["Location"])

    def test_staff_can_open_dashboard(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("seats:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "图书馆座位数据")

    def test_seat_map_refresh_endpoint_returns_live_state(self):
        self.client.force_login(self.reader)

        response = self.client.get(reverse("seats:state"), {"floor": "1F"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["seats"][0]["state"], "available")

    def test_reader_pages_render(self):
        self.client.force_login(self.reader)

        for name in ("seats:seat_map", "seats:check_in", "seats:activity"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
