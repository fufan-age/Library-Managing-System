from django.core.management.base import BaseCommand

from django.db import transaction

from books.catalog_stock import add_missing_copies
from books.models import Author, Book, Category, Publisher


DEMO_BOOKS = (
    {
        "isbn": "DEMO-001",
        "title": "【演示样例】海边的灯塔与纸船",
        "author": "演示样例作者甲",
        "category": "演示样例·文学",
        "copies": 2,
        "summary": "虚构书目，仅用于演示图书录入、检索和借阅流程。",
    },
    {
        "isbn": "DEMO-002",
        "title": "【演示样例】从零认识数据与算法",
        "author": "演示样例作者乙",
        "category": "演示样例·计算机",
        "copies": 1,
        "summary": "虚构书目，仅用于演示图书录入、检索和借阅流程。",
    },
    {
        "isbn": "DEMO-003",
        "title": "【演示样例】城市植物观察手册",
        "author": "演示样例作者丙",
        "category": "演示样例·自然",
        "copies": 1,
        "summary": "虚构书目，仅用于演示图书录入、检索和借阅流程。",
    },
)


class Command(BaseCommand):
    help = "幂等地载入带有演示标记的虚构图书样例，不会覆盖或删除现有记录。"

    @transaction.atomic
    def handle(self, *args, **options):
        publisher, _ = Publisher.objects.get_or_create(publisher_name="演示样例出版社")
        created_count = 0
        copies_added = 0
        for item in DEMO_BOOKS:
            author, _ = Author.objects.get_or_create(author_name=item["author"])
            category, _ = Category.all_objects.get_or_create(category_name=item["category"])
            if category.deleted_at:
                continue
            book, created = Book.all_objects.select_for_update().get_or_create(
                isbn=item["isbn"],
                defaults={
                    "title": item["title"],
                    "author": author,
                    "category": category,
                    "publisher": publisher,
                    "language": "中文",
                    "summary": item["summary"],
                    "total_copies": 0,
                    "available_copies": 0,
                },
            )
            if book.deleted_at:
                continue
            created_count += int(created)
            copies_added += add_missing_copies(book, item["copies"])

        self.stdout.write(self.style.SUCCESS(
            f"演示样例完成：新增书目 {created_count} 本，新增副本 {copies_added} 册。"
        ))
