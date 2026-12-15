from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from circulation.services import CirculationService
from circulation.models import Loan
from users.models import CustomUser, Role
from .import_service import import_catalog_csv
from .models import Author, Book, BookCopy, Category, Publisher


class BookCatalogTests(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.get(role_name="Admin")
        self.reader_role = Role.objects.get(role_name="Reader")
        self.admin = CustomUser.objects.create_superuser(
            username="catalog-admin",
            email="catalog-admin@example.test",
            password="safe-test-password",
            first_name="管理員",
            role=self.admin_role,
        )
        self.reader = CustomUser.objects.create_user(
            username="catalog-reader",
            email="catalog-reader@example.test",
            password="safe-test-password",
            first_name="讀者",
            role=self.reader_role,
        )
        self.author = Author.objects.create(author_name="測試作者")
        self.category = Category.objects.create(category_name="測試分類")
        self.publisher = Publisher.objects.create(publisher_name="測試出版社")

    def catalog_post(self, **overrides):
        data = {
            "title": "可持久化圖書",
            "isbn": "TEST-BOOK-001",
            "author": self.author.id,
            "category": self.category.id,
            "publisher": self.publisher.id,
            "publication_year": "2024",
            "language": "中文",
            "edition": "第一版",
            "shelf_location": "A-01",
            "summary": "用於測試實際資料保存。",
            "total_copies": "2",
        }
        data.update(overrides)
        return data

    def test_admin_add_book_creates_persisted_copies(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("books:add_book"), self.catalog_post())

        self.assertRedirects(response, reverse("books:manage_books"))
        book = Book.objects.get(isbn="TEST-BOOK-001")
        self.assertEqual(book.total_copies, 2)
        self.assertEqual(book.available_copies, 2)
        self.assertEqual(book.copies.count(), 2)
        self.assertEqual(book.copies.filter(status="Available").count(), 2)

    def test_invalid_and_duplicate_book_input_does_not_create_rows(self):
        self.client.force_login(self.admin)
        invalid = self.client.post(reverse("books:add_book"), self.catalog_post(total_copies="many"))
        self.assertEqual(invalid.status_code, 200)
        self.assertEqual(Book.objects.count(), 0)

        self.client.post(reverse("books:add_book"), self.catalog_post())
        duplicate = self.client.post(reverse("books:add_book"), self.catalog_post(title="重複書目"))
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(Book.objects.count(), 1)
        self.assertEqual(BookCopy.objects.count(), 2)

    def test_reader_cannot_open_catalog_management_or_import(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("books:manage_books")).status_code, 403)
        self.assertEqual(self.client.get(reverse("books:import_books")).status_code, 403)

    def test_admin_workflow_pages_expose_real_catalog_actions(self):
        self.client.force_login(self.admin)
        manage = self.client.get(reverse("books:manage_books"))
        add = self.client.get(reverse("books:add_book"))
        import_page = self.client.get(reverse("books:import_books"))

        self.assertContains(manage, "批量导入 CSV")
        self.assertContains(manage, "新增图书")
        self.assertContains(manage, "管理工作台")
        self.assertContains(add, "保存图书并生成副本")
        self.assertContains(import_page, "下载空白 CSV 模板")

    def test_catalog_is_available_for_anonymous_browsing(self):
        response = self.client.get(reverse("books:book_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "登录")

    def test_catalog_pagination_renders_unique_pages_and_keeps_filters(self):
        Book.objects.bulk_create([
            Book(title=f"A&B {index:02d}", category=self.category)
            for index in range(17)
        ])
        self.client.force_login(self.reader)
        response = self.client.get(reverse("books:book_list"), {
            "q": "A&B", "category": self.category.pk, "page": 2,
        })

        self.assertNotContains(response, "{%")
        self.assertContains(response, '<span class="page-link">2</span>', count=1, html=True)
        for page, label in [(1, "上一页"), (1, "1"), (3, "3"), (3, "下一页")]:
            href = f"?q=A%26B&amp;category={self.category.pk}&amp;page={page}"
            self.assertContains(response, f'<a class="page-link" href="{href}">{label}</a>',
                                count=1, html=True)

    def test_book_detail_is_available_for_anonymous_browsing(self):
        book = Book.objects.create(
            title="公开浏览书目", isbn="PUBLIC-001", author=self.author,
            category=self.category, publisher=self.publisher,
        )

        response = self.client.get(reverse("books:book_detail", args=[book.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "公开浏览书目")

    def test_guest_book_detail_explains_borrow_and_review_require_login(self):
        book = Book.objects.create(
            title="访客可读书目", isbn="GUEST-BOOK-001", author=self.author,
            category=self.category, publisher=self.publisher, total_copies=1, available_copies=1,
        )
        BookCopy.objects.create(book=book, barcode="GUEST-BOOK-001-COPY", status="Available")

        response = self.client.get(reverse("books:book_detail", args=[book.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "借阅此书 · 需登录")
        self.assertContains(response, "登录后借阅")
        self.assertContains(response, "登录后写书评")

    def test_guest_reservation_state_is_explained_and_links_to_login(self):
        book = Book.objects.create(
            title="访客预约书目", isbn="GUEST-RESERVE-001", author=self.author,
            category=self.category, publisher=self.publisher, total_copies=1, available_copies=0,
        )
        BookCopy.objects.create(book=book, barcode="GUEST-RESERVE-001-COPY", status="Issued")

        response = self.client.get(reverse("books:book_detail", args=[book.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "预约此书 · 需登录")
        self.assertContains(response, "登录后预约")

    def test_guest_review_post_is_redirected_to_login(self):
        book = Book.objects.create(
            title="访客书评书目", isbn="GUEST-REVIEW-001", author=self.author,
            category=self.category, publisher=self.publisher,
        )

        response = self.client.post(reverse("books:add_review", args=[book.id]), {"rating": "5"})

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_guest_live_search_endpoint_returns_json(self):
        response = self.client.get(reverse("books:live_search"), {"q": "测试"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

    def test_guest_catalog_page_names_restricted_features(self):
        response = self.client.get(reverse("books:book_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "游客浏览模式")
        self.assertContains(response, "借阅、预约、书评及数字资源下载需要登录")

    def test_non_reader_cannot_post_a_review(self):
        book = Book.objects.create(
            title="书评权限测试", isbn="REVIEW-ROLE-001", author=self.author,
            category=self.category, publisher=self.publisher,
        )
        self.client.force_login(self.admin)

        response = self.client.post(reverse("books:add_review", args=[book.id]), {"rating": "5"})

        self.assertEqual(response.status_code, 403)

    def test_copy_adjustment_only_retires_available_copies(self):
        book = Book.objects.create(
            title="副本狀態圖書", isbn="COPY-001", author=self.author,
            category=self.category, publisher=self.publisher,
            total_copies=2, available_copies=2,
        )
        copies = [
            BookCopy.objects.create(book=book, barcode=f"COPY-{index}", status="Available")
            for index in range(1, 3)
        ]
        CirculationService.borrow_book(self.reader, copies[0])
        self.client.force_login(self.admin)

        response = self.client.post(reverse("books:manage_copies", args=[book.id]), {
            "action": "retire", "quantity": 1,
        })
        self.assertRedirects(response, reverse("books:manage_copies", args=[book.id]))
        book.refresh_from_db()
        self.assertEqual(book.copies.count(), 1)
        self.assertEqual(book.copies.filter(status="Issued").count(), 1)
        self.assertEqual(book.available_copies, 0)
        self.assertEqual(Loan.objects.filter(copy__book=book).count(), 1)

    def test_book_with_circulation_history_cannot_be_deleted(self):
        book = Book.objects.create(
            title="有借閱歷史", isbn="DELETE-001", author=self.author,
            category=self.category, publisher=self.publisher,
            total_copies=1, available_copies=1,
        )
        copy = BookCopy.objects.create(book=book, barcode="DELETE-001-1", status="Available")
        CirculationService.borrow_book(self.reader, copy)
        self.client.force_login(self.admin)

        self.client.post(reverse("books:delete_book", args=[book.id]))

        self.assertTrue(Book.objects.filter(id=book.id).exists())
        self.assertTrue(Loan.objects.filter(copy__book=book).exists())


class CatalogImportTests(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.get(role_name="Admin")
        self.admin = CustomUser.objects.create_superuser(
            username="import-admin",
            email="import-admin@example.test",
            password="safe-test-password",
            first_name="管理員",
            role=self.admin_role,
        )

    def upload(self, content, filename="catalog.csv"):
        return SimpleUploadedFile(filename, content.encode("utf-8-sig"), content_type="text/csv")

    def create_references(self, author, category, publisher):
        Author.objects.get_or_create(author_name=author)
        Category.objects.get_or_create(category_name=category)
        Publisher.objects.get_or_create(publisher_name=publisher)

    def test_import_is_idempotent_for_books_and_copies(self):
        self.create_references("作者甲", "分類甲", "出版社甲")
        content = (
            "isbn,title,author,category,publisher,publication_year,language,copies\n"
            "IMPORT-001,導入測試書,作者甲,分類甲,出版社甲,2020,中文,2\n"
        )
        first = import_catalog_csv(self.upload(content))
        second = import_catalog_csv(self.upload(content))

        book = Book.objects.get(isbn="IMPORT-001")
        self.assertEqual(first.created, 1)
        self.assertEqual(first.copies_added, 2)
        self.assertEqual(second.created, 0)
        self.assertEqual(second.updated, 1)
        self.assertEqual(second.copies_added, 0)
        self.assertEqual(book.copies.count(), 2)
        self.assertEqual(Author.objects.filter(author_name="作者甲").count(), 1)

    def test_import_reports_bad_rows_and_continues_with_valid_rows(self):
        self.create_references("作者丙", "分類丙", "出版社丙")
        content = (
            "isbn,title,author,category,publisher,publication_year,language,copies\n"
            "BAD-001,冊數錯誤,作者乙,分類乙,出版社乙,2020,中文,0\n"
            "GOOD-001,可導入圖書,作者丙,分類丙,出版社丙,2021,中文,1\n"
        )
        report = import_catalog_csv(self.upload(content))

        self.assertEqual(report.created, 1)
        self.assertEqual(report.skipped, 1)
        self.assertTrue(any("第 2 行" in error for error in report.errors))
        self.assertTrue(Book.objects.filter(isbn="GOOD-001").exists())
        self.assertFalse(Book.objects.filter(isbn="BAD-001").exists())

    def test_import_rejects_duplicate_isbn_within_file(self):
        self.create_references("作者丁", "分類丁", "出版社丁")
        content = (
            "isbn,title,author,category,publisher,publication_year,language,copies\n"
            "DUP-001,第一行,作者丁,分類丁,出版社丁,2020,中文,1\n"
            "DUP-001,第二行,作者丁,分類丁,出版社丁,2020,中文,3\n"
        )
        report = import_catalog_csv(self.upload(content))

        self.assertEqual(Book.objects.filter(isbn="DUP-001").count(), 1)
        self.assertEqual(Book.objects.get(isbn="DUP-001").copies.count(), 1)
        self.assertEqual(report.skipped, 1)

    def test_import_rejects_overlong_fields_by_row(self):
        self.create_references("作者己", "分類己", "出版社己")
        self.create_references("作者庚", "分類庚", "出版社庚")
        content = (
            "isbn,title,author,category,publisher,publication_year,language,copies\n"
            f"LONG-001,{'書' * 256},作者己,分類己,出版社己,2020,中文,1\n"
            "VALID-002,有效圖書,作者庚,分類庚,出版社庚,2021,中文,1\n"
        )
        report = import_catalog_csv(self.upload(content))

        self.assertEqual(report.created, 1)
        self.assertEqual(report.skipped, 1)
        self.assertFalse(Book.objects.filter(isbn="LONG-001").exists())
        self.assertTrue(Book.objects.filter(isbn="VALID-002").exists())

    def test_import_requires_columns_and_template_is_downloadable(self):
        with self.assertRaisesMessage(ValueError, "CSV 缺少必需列"):
            import_catalog_csv(self.upload("title,author\n書,作者\n"))

        self.client.force_login(self.admin)
        response = self.client.get(reverse("books:download_import_csv"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn(b"isbn,title,author", response.content)

    def test_import_accepts_chinese_headers_and_defaults_copies_to_one(self):
        content = (
            "书名,作者,出版年份,ISBN,出版社,页数,评分,类型,简介\n"
            "三体,刘慈欣,2008,9787536692930,重庆出版社,302,9.3,硬科幻,文明接触\n"
        )

        report = import_catalog_csv(self.upload(content))

        book = Book.objects.get(isbn="9787536692930")
        self.assertEqual(report.created, 1)
        self.assertEqual(report.copies_added, 1)
        self.assertEqual(book.title, "三体")
        self.assertEqual(book.category.category_name, "硬科幻")
        self.assertEqual(book.copies.count(), 1)
        self.assertTrue(Author.objects.filter(author_name="刘慈欣").exists())
        self.assertTrue(Publisher.objects.filter(publisher_name="重庆出版社").exists())

    def test_uploading_chinese_csv_imports_through_admin_page(self):
        self.client.force_login(self.admin)
        uploaded = self.upload(
            "书名,作者,出版年份,ISBN,出版社,页数,评分,类型,简介\n"
            "三体,刘慈欣,2008,9787536692930,重庆出版社,302,9.3,硬科幻,文明接触\n"
        )

        response = self.client.post(reverse("books:import_books"), {"file": uploaded})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "新增 1 本")
        self.assertTrue(Book.objects.filter(isbn="9787536692930", title="三体").exists())

    def test_import_page_shows_per_row_report(self):
        self.create_references("作者戊", "分類戊", "出版社戊")
        self.client.force_login(self.admin)
        content = (
            "isbn,title,author,category,publisher,publication_year,language,copies\n"
            "ROW-001,導入結果書,作者戊,分類戊,出版社戊,2020,中文,1\n"
        )
        response = self.client.post(reverse("books:import_books"), {
            "file": self.upload(content),
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "新增书目 1 本")
