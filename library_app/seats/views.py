import base64
from collections import Counter
from io import BytesIO
from uuid import UUID

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from users.decorators import role_required

from .models import ACTIVE_RESERVATION_STATUSES, Seat, SeatCreditAccount, SeatCreditEvent, SeatReservation
from .services import (
    cancel_reservation,
    check_in,
    finish_reservation,
    process_expired_reservations,
    recommend_seats,
    reserve_seat,
    return_from_temporary_leave,
    start_temporary_leave,
)


def _active_reservation(user):
    return (
        SeatReservation.objects.filter(user=user, status__in=ACTIVE_RESERVATION_STATUSES)
        .select_related("seat")
        .first()
    )


def _qr_data(request, reservation):
    if not reservation or reservation.status != SeatReservation.Status.PENDING:
        return ""
    url = request.build_absolute_uri(
        reverse("seats:check_in_token", kwargs={"token": reservation.checkin_token})
    )
    image = qrcode.make(url)
    output = BytesIO()
    image.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


@login_required
@role_required("Reader")
def seat_map(request):
    process_expired_reservations()
    if request.method == "POST":
        try:
            reservation = reserve_seat(request.user, request.POST.get("seat_id"))
            messages.success(request, f"已预约 {reservation.seat}，请在 15 分钟内扫码签到。")
            return redirect("seats:check_in")
        except (ValidationError, TypeError, ValueError) as exc:
            messages.error(request, "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc))

    floors = Seat.objects.filter(is_active=True).values_list("floor", flat=True).distinct().order_by("floor")
    selected_floor = request.GET.get("floor") or (floors.first() if floors else "")
    seats = list(Seat.objects.filter(is_active=True, floor=selected_floor).order_by("code"))
    active = SeatReservation.objects.filter(
        seat__in=seats,
        status__in=ACTIVE_RESERVATION_STATUSES,
    ).select_related("user")
    reservations_by_seat = {reservation.seat_id: reservation for reservation in active}
    for seat in seats:
        seat.reservation = reservations_by_seat.get(seat.id)

    return render(
        request,
        "seats/seat_map.html",
        {
            "floors": floors,
            "selected_floor": selected_floor,
            "seats": seats,
            "my_reservation": _active_reservation(request.user),
        },
    )


@login_required
@role_required("Reader")
def seat_state(request):
    process_expired_reservations()
    floor = request.GET.get("floor", "")
    seats = list(Seat.objects.filter(is_active=True, floor=floor).order_by("code"))
    active = SeatReservation.objects.filter(
        seat__in=seats,
        status__in=ACTIVE_RESERVATION_STATUSES,
    ).values("seat_id", "user_id")
    states = {item["seat_id"]: item["user_id"] for item in active}
    return JsonResponse(
        {
            "seats": [
                {
                    "id": seat.id,
                    "state": "mine" if states.get(seat.id) == request.user.id else "occupied" if seat.id in states else "available",
                }
                for seat in seats
            ],
            "updated_at": timezone.localtime().strftime("%H:%M:%S"),
        }
    )


@login_required
@role_required("Reader")
def check_in_page(request, token=None):
    process_expired_reservations()
    if request.method == "POST":
        try:
            token_value = UUID(request.POST.get("token", ""))
        except (AttributeError, TypeError, ValueError):
            messages.error(request, "签到码无效。")
            return redirect("seats:check_in")
        reservation = get_object_or_404(
            SeatReservation,
            user=request.user,
            checkin_token=token_value,
        )
        try:
            reservation = check_in(reservation, request.POST.get("token"))
            if reservation.status == SeatReservation.Status.VIOLATED:
                messages.error(request, "签到已超时，座位已释放并记录违约。")
            else:
                messages.success(request, "签到成功。")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        return redirect("seats:check_in")

    reservation = _active_reservation(request.user)
    if token:
        reservation = get_object_or_404(
            SeatReservation,
            user=request.user,
            checkin_token=token,
        )
        if reservation.status != SeatReservation.Status.PENDING:
            messages.info(request, "该预约当前无需签到。")
    account = SeatCreditAccount.objects.filter(user=request.user).first()
    return render(
        request,
        "seats/check_in.html",
        {"reservation": reservation, "qr_data": _qr_data(request, reservation), "account": account},
    )


@login_required
@role_required("Reader")
def activity(request):
    process_expired_reservations()
    reservation = _active_reservation(request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if not reservation:
                raise ValidationError("当前没有进行中的座位预约。")
            if action == "cancel":
                cancel_reservation(reservation)
                messages.success(request, "预约已取消。")
            elif action == "leave":
                start_temporary_leave(reservation)
                messages.success(request, "已登记暂离，请在 30 分钟内返回。")
            elif action == "return":
                result = return_from_temporary_leave(reservation)
                if result.status == SeatReservation.Status.VIOLATED:
                    messages.error(request, "暂离超时，座位已释放并记录违约。")
                else:
                    messages.success(request, "已返回座位。")
            elif action == "finish":
                result = finish_reservation(reservation)
                if result.status == SeatReservation.Status.VIOLATED:
                    messages.error(request, "暂离超时，座位已释放并记录违约。")
                else:
                    messages.success(request, "已结束使用，信用分增加 1 分。")
            else:
                raise ValidationError("未知操作。")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        return redirect("seats:activity")

    account = SeatCreditAccount.objects.filter(user=request.user).first()
    events = SeatCreditEvent.objects.filter(account__user=request.user).select_related("reservation__seat")[:20]
    return render(
        request,
        "seats/activity.html",
        {"reservation": reservation, "account": account, "events": events},
    )


@login_required
@role_required("Reader")
def ai_recommend(request):
    process_expired_reservations()
    preference = ""
    recommendations = None
    error = ""
    if not request.session.get("ai_data_sharing_accepted"):
        error = "AI 找座会将座位偏好发送到已配置的 AI 服务。请退出后登录并单独同意 AI 数据共享。"
    elif request.method == "POST":
        preference = request.POST.get("preference", "").strip()
        if not preference or len(preference) > 200:
            error = "请填写 1 至 200 字的座位偏好。"
        else:
            recommendations = recommend_seats(request.user, preference)
            if not recommendations:
                error = "暂无符合条件的空座，请调整偏好或稍后再试。"
    return render(
        request,
        "seats/ai_recommend.html",
        {"preference": preference, "recommendations": recommendations, "error": error},
    )


@login_required
@role_required("Admin", "Librarian")
def dashboard(request):
    process_expired_reservations()
    today = timezone.localdate()
    active = SeatReservation.objects.filter(status__in=("active", "away"))
    total_seats = Seat.objects.filter(is_active=True).count()
    occupied_seats = active.values("seat_id").distinct().count()
    checked_in_today = SeatReservation.objects.filter(checked_in_at__date=today).count()
    violations_today = SeatReservation.objects.filter(
        status=SeatReservation.Status.VIOLATED,
        finished_at__date=today,
    ).count()
    today_reservations = SeatReservation.objects.filter(reserved_at__date=today).count()
    violation_rate = round(violations_today * 100 / today_reservations, 1) if today_reservations else 0
    completed_today = list(
        SeatReservation.objects.filter(
            status=SeatReservation.Status.COMPLETED,
            finished_at__date=today,
            checked_in_at__isnull=False,
        ).values_list("checked_in_at", "finished_at")
    )
    average_hours = (
        round(sum((finished - checked_in).total_seconds() for checked_in, finished in completed_today) / len(completed_today) / 3600, 1)
        if completed_today
        else 0
    )
    floor_usage = []
    for floor in Seat.objects.filter(is_active=True).values_list("floor", flat=True).distinct().order_by("floor"):
        total = Seat.objects.filter(is_active=True, floor=floor).count()
        used = active.filter(seat__floor=floor).values("seat_id").distinct().count()
        floor_usage.append({"floor": floor, "used": used, "total": total, "percent": round(used * 100 / total) if total else 0})
    peak_hours = Counter(
        value.hour
        for value in SeatReservation.objects.filter(checked_in_at__date=today)
        .values_list("checked_in_at", flat=True)
        if value
    )
    return render(
        request,
        "seats/dashboard.html",
        {
            "total_seats": total_seats,
            "occupied_seats": occupied_seats,
            "occupancy_percent": round(occupied_seats * 100 / total_seats) if total_seats else 0,
            "checked_in_today": checked_in_today,
            "violations_today": violations_today,
            "violation_rate": violation_rate,
            "average_hours": average_hours,
            "now": timezone.localtime(),
            "floor_usage": floor_usage,
            "peak_hours": sorted(peak_hours.items()),
            "top_violators": SeatCreditAccount.objects.filter(events__change__lt=0)
            .values("user__username", "score")
            .annotate(violations=Count("events", filter=Q(events__change=-5)))
            .filter(violations__gt=0)
            .order_by("score")[:5],
        },
    )
