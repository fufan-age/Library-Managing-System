from django.db import models

# Create your models here.
from django.db import models
from django.utils import timezone
from datetime import timedelta
from django.core.validators import MinValueValidator


class LibraryPolicy(models.Model):
    default_loan_days = models.PositiveIntegerField(
        "默认借阅期限（天）",
        default=14,
        validators=[MinValueValidator(1)],
        help_text="管理员可修改的期限，适用于之后新办理的借阅。",
    )

    class Meta:
        verbose_name = "图书馆借阅规则"
        verbose_name_plural = "图书馆借阅规则"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(default_loan_days__gte=1),
                name="library_loan_days_at_least_one",
            ),
        ]

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("图书馆借阅规则不能删除。")

    @classmethod
    def get_solo(cls):
        policy, _ = cls.objects.get_or_create(pk=1, defaults={"default_loan_days": 14})
        return policy

    def __str__(self):
        return f"默认借阅期限 {self.default_loan_days} 天"

class Loan(models.Model):
    user = models.ForeignKey('users.CustomUser', on_delete=models.CASCADE, related_name='loans')
    copy = models.ForeignKey('books.BookCopy', on_delete=models.CASCADE)
    loan_date = models.DateField(auto_now_add=True)
    due_date = models.DateField()
    return_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=[
            ('Active', 'Active'),
            ('Returned', 'Returned'),
            ('Overdue', 'Overdue'),
            ('Lost', 'Lost')
        ],
        default='Active'
    )
    fine_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["copy"], condition=models.Q(status__in=["Active", "Overdue"]),
                name="one_open_loan_per_copy",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.copy}"

    def save(self, *args, **kwargs):
        if not self.due_date:
            # NOTE: self.loan_date is only populated by auto_now_add once
            # super().save() actually runs, so it's still None here on a
            # brand-new loan. Use "today" directly instead.
            loan_days = LibraryPolicy.get_solo().default_loan_days
            self.due_date = timezone.now().date() + timedelta(days=loan_days)
        super().save(*args, **kwargs)

class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "Pending", "等待中"
        READY = "Ready", "待领取"
        FULFILLED = "Fulfilled", "已完成"
        CANCELLED = "Cancelled", "已取消"
        EXPIRED = "Expired", "已过期"

    ACTIVE_STATUSES = (Status.PENDING, Status.READY)

    user = models.ForeignKey('users.CustomUser', on_delete=models.PROTECT, related_name='reservations')
    book = models.ForeignKey('books.Book', on_delete=models.CASCADE)
    reservation_date = models.DateField(auto_now_add=True)
    expiry_date = models.DateField()
    held_copy = models.ForeignKey(
        'books.BookCopy', on_delete=models.PROTECT, null=True, blank=True,
        related_name='reservations',
    )
    pickup_deadline = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "book"], condition=models.Q(status__in=["Pending", "Ready"]),
                name="one_active_reservation_per_reader_book",
            ),
            models.UniqueConstraint(
                fields=["held_copy"], condition=models.Q(status="Ready"),
                name="one_ready_reservation_per_copy",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="Ready", held_copy__isnull=False, pickup_deadline__isnull=False)
                    | ~models.Q(status="Ready")
                ),
                name="ready_reservation_has_copy_deadline",
            ),
        ]
        indexes = [models.Index(fields=["book", "status", "reservation_date", "id"], name="reservation_book_queue_idx")]

    def __str__(self):
        return f"{self.user} reserved {self.book}"

class Fine(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.SET_NULL, null=True, blank=True)
    user = models.ForeignKey('users.CustomUser', on_delete=models.CASCADE, related_name='fines')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    fine_date = models.DateField(auto_now_add=True)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    status = models.CharField(
        max_length=20,
        choices=[
            ('Unpaid', 'Unpaid'),
            ('Partially Paid', 'Partially Paid'),
            ('Paid', 'Paid')
        ],
        default='Unpaid'
    )
    payment_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Fine for {self.user} - {self.amount}"
