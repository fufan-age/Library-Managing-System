import csv
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction

from .catalog_stock import MAX_COPIES_PER_BOOK, add_missing_copies
from .models import CATEGORY_NAME_MAX_LENGTH, Author, Book, Category, Publisher


MAX_ROWS = 500
HEADER_ALIASES = {
    "书名": "title",
    "图书名称": "title",
    "作品名称": "title",
    "作者": "author",
    "作者姓名": "author",
    "出版年份": "publication_year",
    "出版年": "publication_year",
    "isbn号": "isbn",
    "国际标准书号": "isbn",
    "馆藏编号": "isbn",
    "书号": "isbn",
    "出版社": "publisher",
    "出版社名称": "publisher",
    "类别": "category",
    "类型": "category",
    "分类": "category",
    "作品类型": "category",
    "图书分类": "category",
    "简介": "summary",
    "内容简介": "summary",
    "摘要": "summary",
    "册数": "copies",
    "馆藏册数": "copies",
    "复本数": "copies",
    "副本数": "copies",
    "库存": "copies",
}
CATALOG_COLUMNS = {
    "isbn", "title", "author", "category", "publisher", "publication_year",
    "language", "edition", "shelf_location", "summary", "copies",
}


def _normalize_header(value):
    normalized = unicodedata.normalize("NFKC", value or "").strip().lower().lstrip("\ufeff")
    return HEADER_ALIASES.get(normalized, normalized)


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    copies_added: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def _generated_catalog_number(title, author):
    def normalize(value):
        return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

    identity = f"{normalize(title)}\0{normalize(author)}".encode("utf-8")
    return "CAT-" + hashlib.sha256(identity).hexdigest()[:24]


def _decode_csv(data):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法读取文件编码。请在 Excel 或 WPS 中另存为 UTF-8 CSV 后重试。")


def _positive_integer(value, column, row_number, maximum):
    if not value:
        return None
    if not re.fullmatch(r"\d+", value):
        raise ValueError(f"第 {row_number} 行的 {column} 必须是整数。")
    parsed = int(value)
    if parsed < 1:
        raise ValueError(f"第 {row_number} 行的 {column} 必须大于 0。")
    if parsed > maximum:
        raise ValueError(f"第 {row_number} 行的 {column} 不能超过 {maximum}。")
    return parsed


def import_catalog_csv(uploaded_file):
    text = _decode_csv(uploaded_file.read())
    source = io.StringIO(text, newline="")
    first_line = source.readline()
    source.seek(0)
    try:
        dialect = csv.Sniffer().sniff(first_line, delimiters=",;\t")
    except csv.Error:
        dialect = "excel"
    reader = csv.reader(source, dialect=dialect, strict=True)
    try:
        columns = [_normalize_header(column) for column in next(reader, [])]
    except csv.Error as exc:
        raise ValueError("无法读取 CSV 表头，请检查引号或使用下载模板。") from exc
    if "title" not in columns:
        raise ValueError("CSV 缺少必需列：书名（书名、作品名称或 title）。")
    recognized = [column for column in columns if column in CATALOG_COLUMNS]
    if len(recognized) != len(set(recognized)):
        raise ValueError("CSV 表头存在重复的图书字段，请保留每种字段的一列。")

    report = ImportReport()
    seen_isbns = set()
    for index in range(MAX_ROWS + 1):
        row_number = reader.line_num + 1
        try:
            values = next(reader, None)
        except csv.Error:
            report.errors.append(f"第 {row_number} 行 CSV 格式错误，未处理后续行。请检查引号和分隔符。")
            report.skipped += 1
            break
        if values is None:
            break
        if index == MAX_ROWS:
            report.errors.append(f"超过 {MAX_ROWS} 条数据，后续行未处理。")
            break
        if len(values) > len(columns) and any(value.strip() for value in values[len(columns):]):
            report.errors.append(f"第 {row_number} 行的列数超过表头，请将含逗号的内容用双引号括起。")
            report.skipped += 1
            continue
        row = {
            column: value.strip()
            for column, value in zip(columns, values)
            if column in CATALOG_COLUMNS
        }
        if not any(row.values()):
            continue
        title = row.get("title", "")
        author_name = row.get("author", "")
        category_name = row.get("category", "")
        publisher_name = row.get("publisher", "")
        isbn = row.get("isbn") or _generated_catalog_number(title, author_name)
        notes = []
        if not row.get("isbn"):
            notes.append(f"馆藏编号 {isbn} 由系统生成")

        try:
            if not title:
                raise ValueError(f"第 {row_number} 行缺少书名。")
            if len(category_name) > CATEGORY_NAME_MAX_LENGTH:
                raise ValueError(f"第 {row_number} 行的分类名称最多 {CATEGORY_NAME_MAX_LENGTH} 个字符。")
            field_limits = {
                "isbn": 30,
                "title": 255,
                "author": 150,
                "publisher": 150,
                "language": 50,
                "edition": 50,
                "shelf_location": 50,
            }
            for column, limit in field_limits.items():
                if len(row.get(column, "")) > limit:
                    raise ValueError(f"第 {row_number} 行的 {column} 不能超过 {limit} 个字符。")
            if isbn in seen_isbns:
                raise ValueError(f"第 {row_number} 行的编号在当前文件中重复。")

            copies_text = row.get("copies", "")
            if copies_text == "系列":
                notes.append("册数为“系列”，按 1 册处理")
                copies_text = "1"
            elif not copies_text:
                notes.append("未填写册数，按 1 册处理")
            copies_count = _positive_integer(copies_text or "1", "册数", row_number, maximum=MAX_COPIES_PER_BOOK)
            year = row.get("publication_year", "")
            year_range = re.fullmatch(r"([0-9]{4})\s*[-–—至]\s*([0-9]{4})?", year)
            if year_range:
                first, last = year_range.groups()
                if last and not int(first) <= int(last) <= 2200:
                    raise ValueError(f"第 {row_number} 行的出版年份区间无效。")
                notes.append(f"出版年份 {year} 取起始年 {first}")
                year = first
            publication_year = _positive_integer(year, "出版年份", row_number, maximum=2200)
            seen_isbns.add(isbn)

            with transaction.atomic():
                author = Author.objects.get_or_create(author_name=author_name)[0] if author_name else None
                category = None
                if category_name:
                    category, _ = Category.all_objects.get_or_create(category_name=category_name)
                    if category.deleted_at:
                        raise ValueError(f"第 {row_number} 行的分类在回收站，请先恢复后再导入。")
                publisher = Publisher.objects.get_or_create(publisher_name=publisher_name)[0] if publisher_name else None
                book = Book.all_objects.select_for_update().filter(isbn=isbn).first()
                if book and book.deleted_at:
                    raise ValueError(f"第 {row_number} 行的书目在回收站，请先恢复后再导入。")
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
                    book.author = author or book.author
                    book.category = category or book.category
                    book.publisher = publisher or book.publisher
                    if publication_year is not None:
                        book.publication_year = publication_year
                    book.language = row.get("language") or book.language
                    book.edition = row.get("edition", book.edition)
                    book.shelf_location = row.get("shelf_location", book.shelf_location)
                    book.summary = row.get("summary", book.summary)
                    book.save()
                added_copies = add_missing_copies(book, copies_count)
            report.created += int(was_created)
            report.updated += int(not was_created)
            report.copies_added += added_copies
            if notes:
                report.warnings.append(f"第 {row_number} 行《{title}》：" + "；".join(notes) + "。")
        except (ValueError, ValidationError, IntegrityError, DataError) as exc:
            report.errors.append(str(exc))
            report.skipped += 1

    return report
