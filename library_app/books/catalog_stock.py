from django.core.exceptions import ValidationError
from django.utils import timezone

from circulation.reservations import reconcile_queue

from .models import BookCopy

MAX_COPIES_PER_BOOK = 500


def sync_copy_counts(book):
    book.total_copies = book.copies.count()
    book.available_copies = book.copies.filter(status="Available").count()
    book.save(update_fields=("total_copies", "available_copies"))


def add_missing_copies(book, desired_count):
    missing = max(desired_count - book.copies.count(), 0)
    copies = []
    if missing:
        prefix = f"{book.pk}-"
        existing = set(BookCopy.objects.filter(barcode__startswith=prefix).values_list("barcode", flat=True))
        suffix = 1
        while len(copies) < missing:
            barcode = f"{prefix}{suffix:03d}"
            if barcode not in existing:
                copies.append(BookCopy(book=book, barcode=barcode, status="Available"))
            suffix += 1
        BookCopy.objects.bulk_create(copies)
    if copies:
        reconcile_queue(book, timezone.now())
    sync_copy_counts(book)
    return missing


def adjust_copies(book, action, quantity):
    if action == "add":
        target = book.copies.count() + quantity
        if target > MAX_COPIES_PER_BOOK:
            raise ValidationError(f"单本图书最多管理 {MAX_COPIES_PER_BOOK} 册馆藏副本。")
        return add_missing_copies(book, target)

    reconcile_queue(book, timezone.now())
    eligible = book.copies.filter(status="Available", loan__isnull=True, reservations__isnull=True)
    copy_ids = list(eligible.order_by("-pk").values_list("pk", flat=True)[:quantity])
    if len(copy_ids) < quantity:
        raise ValidationError(f"只有 {len(copy_ids)} 册在馆且没有借阅历史的副本可以下架。")
    eligible.filter(pk__in=copy_ids).delete()
    sync_copy_counts(book)
    return quantity
