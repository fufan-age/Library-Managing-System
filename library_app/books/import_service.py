import csv
import io
import re
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction

from .models import Author, Book, BookCopy, Category, Publisher


REQUIRED_COLUMNS = ("isbn", "title", "author", "category", "publisher", "copies")
MAX_ROWS = 500
MAX_COPIES_PER_BOOK = 500
HEADER_ALIASES = {
    "书名": "title",
    "图书名称": "title",
    "作品名称": "title",
    "作者": "author",
    "出版年份": "publication_year",
    "出版年": "publication_year",
    "isbn号": "isbn",
    "国际标准书号": "isbn",
    "出版社": "publisher",
    "类别": "category",
    "类型": "category",
    "分类": "category",
    "简介": "summary",
    "内容简介": "summary",
    "摘要": "summary",
    "册数": "copies",
    "馆藏册数": "copies",
    "复本数": "copies",
    "副本数": "copies",
    "库存": "copies",
}


def _normalize_header(value):
    normalized = (value or "").strip().lower().lstrip("\ufeff")
    return HEADER_ALIASES.get(normalized, normalized)


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    copies_added: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)


def _positive_integer(value, column, row_number, required=False, maximum=None):
    value = (value or "").strip()
    if not value and not required:
        return None
    if not re.fullmatch(r"\d+", value):
        raise ValueError(f"第 {row_number} 行的 {column} 必须是整数。")
    parsed = int(value)
    if parsed < 1:
        raise ValueError(f"第 {row_number} 行的 {column} 必须大于 0。")
    if maximum and parsed > maximum:
        raise ValueError(f"第 {row_number} 行的 {column} 不能超过 {maximum}。")
    return parsed


def _add_missing_copies(book, desired_count):
    current_count = book.copies.count()
    missing = max(desired_count - current_count, 0)
    copies = []
    suffix = 1
    for _ in range(missing):
        while BookCopy.objects.filter(barcode=f"{book.id}-{suffix:03d}").exists():
            suffix += 1
        copies.append(BookCopy(book=book, barcode=f"{book.id}-{suffix:03d}", status="Available"))
        suffix += 1
    if copies:
        BookCopy.objects.bulk_create(copies)
    book.total_copies = book.copies.count()
    book.available_copies = book.copies.filter(status="Available").count()
    book.save(update_fields=("total_copies", "available_copies"))
    return missing


def import_catalog_csv(uploaded_file):
    try:
        text = uploaded_file.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("文件编码必须为 UTF-8，Excel 导出时请选择 UTF-8 CSV。") from exc

    reader = csv.DictReader(io.StringIO(text, newline=""))
    columns = [_normalize_header(column) for column in (reader.fieldnames or [])]
    if "copies" not in columns:
        columns.append("copies")
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in columns]
    if missing_columns:
        raise ValueError("CSV 缺少必需列：" + ", ".join(missing_columns))

    report = ImportReport()
    seen_isbns = set()
    for row_number, raw_row in enumerate(reader, start=2):
        if row_number - 1 > MAX_ROWS:
            report.errors.append(f"超过 {MAX_ROWS} 条数据，后续行未处理。")
            break

        row = {
            _normalize_header(key): (value or "").strip()
            for key, value in raw_row.items()
            if key is not None
        }
        if not any(row.values()):
            continue
        isbn = row.get("isbn", "")
        title = row.get("title", "")
        author_name = row.get("author", "")
        category_name = row.get("category", "")
        publisher_name = row.get("publisher", "")

        try:
            if not isbn:
                raise ValueError(f"第 {row_number} 行缺少 ISBN 或馆藏编号。")
            if not title:
                raise ValueError(f"第 {row_number} 行缺少书名。")
            field_limits = {
                "isbn": 30,
                "title": 255,
                "author": 150,
                "category": 100,
                "publisher": 150,
                "language": 50,
                "edition": 50,
                "shelf_location": 50,
            }
            for column, limit in field_limits.items():
                if len(row.get(column, "")) > limit:
                    raise ValueError(f"第 {row_number} 行的 {column} 不能超过 {limit} 个字符。")
            if not author_name or not category_name or not publisher_name:
                raise ValueError(f"第 {row_number} 行的作者、分类和出版社不能为空。")
            if isbn in seen_isbns:
                raise ValueError(f"第 {row_number} 行的编号在当前文件中重复。")

            copies_count = _positive_integer(
                row.get("copies") or "1", "copies", row_number, required=True, maximum=MAX_COPIES_PER_BOOK
            )
            publication_year = _positive_integer(
                row.get("publication_year"), "publication_year", row_number, maximum=2200
            )
            seen_isbns.add(isbn)

            with transaction.atomic():
                author, _ = Author.objects.get_or_create(author_name=author_name)
                category, _ = Category.objects.get_or_create(category_name=category_name)
                publisher, _ = Publisher.objects.get_or_create(publisher_name=publisher_name)
                book = Book.objects.filter(isbn=isbn).first()
                was_created = book is None

                if was_created:
                    book = Book.objects.create(
                        isbn=isbn,
                        title=title,
                        author=author,
                        category=category,
                        publisher=publisher,
                        publication_year=publication_year,
                        language=row.get("language") or "中文",
                        edition=row.get("edition", ""),
                        shelf_location=row.get("shelf_location", ""),
                        summary=row.get("summary", ""),
                        total_copies=0,
                        available_copies=0,
                    )
                else:
                    book.title = title
                    book.author = author
                    book.category = category
                    book.publisher = publisher
                    book.publication_year = publication_year
                    book.language = row.get("language") or book.language
                    book.edition = row.get("edition", book.edition)
                    book.shelf_location = row.get("shelf_location", book.shelf_location)
                    book.summary = row.get("summary", book.summary)
                    book.save()
                added_copies = _add_missing_copies(book, copies_count)
            report.created += int(was_created)
            report.updated += int(not was_created)
            report.copies_added += added_copies
        except (ValueError, ValidationError, IntegrityError, DataError) as exc:
            report.errors.append(str(exc))
            report.skipped += 1

    return report
