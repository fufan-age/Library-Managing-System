from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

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

    @staticmethod
    def image_upload(filename):
        stream = BytesIO()
        Image.new("RGB", (1, 1), "white").save(stream, format="PNG")
        return SimpleUploadedFile(filename, stream.getvalue(), content_type="image/png")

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
        self.assertEqual(self.client.get(reverse("books:import_covers")).status_code, 403)
        book = Book.objects.create(title="权限测试书目", isbn="COVER-STATUS-001")
        self.assertEqual(self.client.get(reverse("books:cover_status", args=[book.pk])).status_code, 403)

    def test_cover_status_page_explains_when_book_has_no_cover(self):
        book = Book.objects.create(title="暂无封面的书", isbn="NO-COVER-001")
        self.client.force_login(self.admin)

        response = self.client.get(reverse("books:cover_status", args=[book.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "当前没有封面")
        self.assertContains(response, "尚未录入可用的封面图片")

    def test_cover_status_page_displays_existing_cover(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            book = Book.objects.create(title="已有封面的书", isbn="HAS-COVER-001")
            upload = self.image_upload("HAS-COVER-001.png")
            book.cover_image.save(upload.name, upload)
            self.client.force_login(self.admin)

            response = self.client.get(reverse("books:cover_status", args=[book.pk]))

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "已录入封面")
            self.assertContains(response, book.cover_image.url)

    def test_admin_can_import_local_cover_by_isbn(self):
        book = Book.objects.create(title="待导入封面", isbn="COVER-001", author=self.author)
        image = self.image_upload("COVER-001.png")
        self.client.force_login(self.admin)
        response = self.client.post(reverse("books:import_covers"), {"files": [image]})

        self.assertEqual(response.status_code, 200)
        book.refresh_from_db()
        self.assertEqual(book.cover_image.name, "book_covers/COVER-001.png")
        self.assertContains(response, "已保存 1 张")

    def test_cover_import_reports_unknown_filename_without_writing(self):
        image = self.image_upload("UNKNOWN.png")
        self.client.force_login(self.admin)
        response = self.client.post(reverse("books:import_covers"), {"files": [image]})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "找不到 ISBN 或馆藏编号")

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

    def test_bulk_stock_changes_protect_returned_copy_history(self):
        first = Book.objects.create(title="第一种")
        second = Book.objects.create(title="第二种")
        original = first.copies.create(barcode="orig", status="Available")
        loan = CirculationService.borrow_book(self.reader, original)
        CirculationService.return_book(loan)
        self.client.force_login(self.admin)
        url = reverse("books:bulk_books")
        selection = {"selected_ids": [first.pk, second.pk], "quantity": 2}
        response = self.client.post(url, {**selection, "action": "add"}, follow=True)
        self.assertContains(response, "共调整 4 册副本")
        self.assertEqual((first.copies.count(), second.copies.count()), (3, 2))
        response = self.client.post(url, {**selection, "action": "retire"}, follow=True)
        self.assertContains(response, "共调整 4 册副本")
        first.refresh_from_db()
        self.assertEqual((first.total_copies, first.available_copies), (1, 1))
        catalog = self.client.get(reverse("books:manage_books"))
        self.assertContains(catalog, 'name="action" value="delete" formnovalidate')
        self.assertNotContains(catalog, "执行批量操作")
        response = self.client.post(url, {
            "selected_ids": [first.pk, second.pk], "action": "delete",
        }, follow=True)
        self.assertContains(response, "已将 1 种书目移入回收站")
        self.assertContains(response, "1 项未处理")
        self.assertTrue(Loan.objects.filter(pk=loan.pk, copy=original).exists())
        self.assertFalse(Book.objects.filter(pk=second.pk).exists())
        self.assertTrue(Book.all_objects.filter(pk=second.pk, deleted_at__isnull=False).exists())

    def test_one_click_undo_restores_only_that_batch(self):
        first = Book.objects.create(title="上一次删除")
        second = Book.objects.create(title="这一次删除")
        third = Book.objects.create(title="这一次也删除")
        copy = second.copies.create(barcode="UNDO-COPY")
        self.client.force_login(self.admin)
        self.client.post(reverse("books:delete_book", args=[first.pk]))
        response = self.client.post(reverse("books:bulk_books"), {
            "action": "delete", "selected_ids": [second.pk, third.pk],
        }, follow=True)

        self.assertContains(response, "撤销本次删除")
        second.refresh_from_db()
        undo = reverse("books:undo_book_deletion", args=[second.deletion_batch])
        self.assertEqual(self.client.get(undo).status_code, 405)
        self.assertEqual(self.client.get(reverse("books:book_detail", args=[second.pk])).status_code, 404)
        self.assertTrue(BookCopy.objects.filter(pk=copy.pk).exists())

        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(undo).status_code, 403)
        self.assertEqual(self.client.get(reverse("books:book_trash")).status_code, 403)
        self.assertEqual(self.client.post(reverse("circulation:borrow_book", args=[copy.pk])).status_code, 404)
        self.client.force_login(self.admin)
        response = self.client.post(undo, follow=True)
        self.assertContains(response, "已恢复 2 种书目")
        self.assertEqual(Book.objects.filter(pk__in=[second.pk, third.pk]).count(), 2)
        self.assertFalse(Book.objects.filter(pk=first.pk).exists())
        self.assertEqual(second.copies.get().pk, copy.pk)

        trash = reverse("books:book_trash")
        self.assertContains(self.client.get(trash), first.title)
        response = self.client.post(trash, {"selected_ids": first.pk}, follow=True)
        self.assertContains(response, "已恢复 1 种书目")
        self.assertTrue(Book.objects.filter(pk=first.pk).exists())

    def test_purge_removes_confirmed_recycle_bin_books_and_copies(self):
        first = Book.objects.create(title="待彻底删除")
        second = Book.objects.create(title="一并彻底删除")
        active = Book.objects.create(title="仍在目录")
        copy = first.copies.create(barcode="PURGE-COPY")
        trash = reverse("books:book_trash")
        purge = reverse("books:purge_books")
        data = {"selected_ids": [first.pk, second.pk]}
        self.client.force_login(self.admin)
        self.client.post(reverse("books:bulk_books"), {**data, "action": "delete"})
        first.refresh_from_db()
        undo = reverse("books:undo_book_deletion", args=[first.deletion_batch])

        self.assertContains(self.client.get(trash), purge)
        self.assertEqual(self.client.get(purge).status_code, 405)
        self.assertContains(self.client.post(purge, data), "确认彻底删除")
        self.assertTrue(Book.all_objects.filter(pk=first.pk).exists())
        self.assertTrue(BookCopy.objects.filter(pk=copy.pk).exists())

        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(purge, {**data, "confirm": "purge"}).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(purge, {
            "selected_ids": [*data["selected_ids"], active.pk], "confirm": "purge",
        }, follow=True)
        self.assertContains(response, "已彻底删除 2 种书目及其馆藏副本")
        self.assertContains(response, "1 项未删除")
        self.assertFalse(Book.all_objects.filter(pk__in=data["selected_ids"]).exists())
        self.assertFalse(BookCopy.objects.filter(pk=copy.pk).exists())
        self.assertTrue(Book.objects.filter(pk=active.pk).exists())

        self.assertContains(self.client.post(undo, follow=True), "回收站中没有这些书目")
        self.assertFalse(Book.all_objects.filter(pk=first.pk).exists())

    def test_purge_rechecks_protected_records(self):
        book = Book.objects.create(title="回收站中有历史的书目")
        copy = book.copies.create(barcode="PROTECTED-PURGE")
        self.client.force_login(self.admin)
        self.client.post(reverse("books:delete_book", args=[book.pk]))
        loan = Loan.objects.create(user=self.reader, copy=copy, status="Returned")

        response = self.client.post(reverse("books:purge_books"), {
            "selected_ids": book.pk, "confirm": "purge",
        }, follow=True)
        self.assertContains(response, "1 项未删除")
        self.assertTrue(Book.all_objects.filter(pk=book.pk).exists())
        self.assertTrue(Loan.objects.filter(pk=loan.pk).exists())

    def test_import_does_not_replace_book_in_recycle_bin(self):
        book = Book.objects.create(title="原书名", isbn="TRASH-001")
        self.client.force_login(self.admin)
        self.client.post(reverse("books:delete_book", args=[book.pk]))
        uploaded = SimpleUploadedFile("catalog.csv", "isbn,title\nTRASH-001,替换书目\n".encode("utf-8"))
        report = import_catalog_csv(uploaded)

        self.assertEqual((report.skipped, report.created, report.updated), (1, 0, 0))
        self.assertIn("在回收站", report.errors[0])
        self.assertEqual(Book.all_objects.get(pk=book.pk).title, "原书名")

    def test_bulk_permissions(self):
        self.client.force_login(self.reader)
        for route in ("bulk_books", "bulk_add_categories", "bulk_delete_categories"):
            self.assertEqual(self.client.post(reverse(f"books:{route}"), {}).status_code, 403)

    def test_category_name_limit_across_creation_paths(self):
        self.client.force_login(self.admin)
        name = "分类" * 15
        too_long = name + "A"
        add = reverse("books:add_category")
        self.assertContains(self.client.get(add), "分类名称最多 30 个字符")
        response = self.client.post(add, {"category_name": name})
        self.assertRedirects(response, reverse("books:manage_categories"))
        category = Category.objects.get(category_name=name)
        for url in (add, reverse("books:edit_category", args=[category.pk])):
            response = self.client.post(url, {"category_name": too_long})
            self.assertContains(response, "分类名称最多 30 个字符")

        bulk_add = reverse("books:bulk_add_categories")
        response = self.client.post(bulk_add, {"names": f"新分类\n{too_long}"})
        self.assertContains(response, "第 2 行的分类名称最多 30 个字符")
        self.assertFalse(Category.objects.filter(category_name="新分类").exists())
        csv = f"isbn,title,category\nCAT-BAD,超长分类书,{too_long}\nCAT-GOOD,有效分类书,{name}\n"
        report = import_catalog_csv(SimpleUploadedFile("names.csv", csv.encode()))
        self.assertEqual((report.created, report.skipped), (1, 1))
        self.assertIn("第 2 行的分类名称最多 30 个字符", report.errors[0])
        self.assertEqual(Book.objects.get(isbn="CAT-GOOD").category_id, category.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Category.objects.create(category_name=too_long)

    def test_bulk_category_management_and_description_limits(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("books:bulk_add_categories"), {"names": "奇幻\n纪实\n奇幻"}, follow=True,
        )
        self.assertContains(response, "新增 2 个分类")
        fantasy = Category.objects.get(category_name="奇幻")
        documentary = Category.objects.get(category_name="纪实")
        self.assertEqual(fantasy.description_limit, 500)
        edit = reverse("books:edit_category", args=[fantasy.pk])
        response = self.client.post(edit, {
            "category_name": "奇幻", "description_limit": 350, "description": "文" * 350,
        })
        self.assertContains(response, "分类说明必须少于 350 字")
        response = self.client.post(edit, {
            "category_name": "奇幻", "description_limit": 800, "description": "文" * 799,
        })
        self.assertRedirects(response, reverse("books:manage_categories"))
        fantasy.refresh_from_db()
        self.assertEqual(fantasy.description_limit, 800)
        book = Book.objects.create(title="测试书", category=fantasy)
        response = self.client.post(reverse("books:bulk_delete_categories"), {
            "selected_ids": [fantasy.pk, documentary.pk],
        }, follow=True)
        self.assertContains(response, "已将 2 个分类移入回收站")
        self.assertContains(response, "撤销本次删除")
        self.assertFalse(Category.objects.filter(pk=fantasy.pk).exists())
        book.refresh_from_db()
        self.assertEqual(book.category_id, fantasy.pk)
        self.assertIsNone(book.active_category)
        self.assertContains(self.client.get(reverse("books:book_detail", args=[book.pk])), "未分类")
        self.assertEqual(self.client.get(reverse("books:live_search"), {"q": "测试书"}).json()["books"][0]["category"], "未分类")
        fantasy.refresh_from_db()
        undo = reverse("books:undo_category_deletion", args=[fantasy.deletion_batch])
        self.assertContains(self.client.post(undo, follow=True), "已恢复 2 个分类")
        book.refresh_from_db()
        self.assertEqual(book.active_category, fantasy)

    def test_category_recycle_bin_restore_and_permanent_deletion(self):
        self.client.force_login(self.admin)
        category = Category.objects.create(category_name="待彻底删除")
        book = Book.objects.create(title="保留书目", category=category)
        copy = book.copies.create(barcode="CATEGORY-KEEP")
        Loan.objects.create(user=self.reader, copy=copy, status="Returned")
        trash = reverse("books:category_trash")
        purge = reverse("books:purge_categories")
        soft_delete = reverse("books:delete_category", args=[category.pk])
        self.client.post(soft_delete)
        self.assertContains(self.client.get(trash), "恢复所选分类")
        self.assertContains(self.client.post(purge, {"selected_ids": category.pk}), category.category_name)
        self.assertTrue(Category.all_objects.filter(pk=category.pk).exists())

        response = self.client.post(trash, {"selected_ids": category.pk}, follow=True)
        self.assertContains(response, "已恢复 1 个分类")
        self.client.post(purge, {"selected_ids": category.pk, "confirm": "purge"})
        self.assertTrue(Category.objects.filter(pk=category.pk).exists())

        self.client.post(soft_delete)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(purge, {"selected_ids": category.pk, "confirm": "purge"}).status_code, 403)
        self.assertEqual(self.client.post(trash, {"selected_ids": category.pk}).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(purge, {"selected_ids": category.pk, "confirm": "purge"}, follow=True)
        self.assertContains(response, "已彻底删除 1 个分类")
        self.assertFalse(Category.all_objects.filter(pk=category.pk).exists())
        book.refresh_from_db()
        self.assertIsNone(book.category_id)
        self.assertTrue(Loan.objects.filter(copy=copy).exists())

    def test_trashed_category_is_not_recreated_by_catalog_forms(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("books:delete_category", args=[self.category.pk]))
        response = self.client.post(reverse("books:add_category"), {
            "category_name": self.category.category_name, "description": "",
        })
        self.assertContains(response, "同名分类在回收站")
        response = self.client.post(reverse("books:bulk_add_categories"), {
            "names": self.category.category_name,
        }, follow=True)
        self.assertContains(response, "1 个同名分类在回收站")
        csv_content = f"isbn,title,category\nTRASH-CAT,未导入,{self.category.category_name}\n"
        report = import_catalog_csv(SimpleUploadedFile("catalog.csv", csv_content.encode()))
        self.assertEqual((report.created, report.skipped), (0, 1))
        self.assertIn("分类在回收站", report.errors[0])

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
            import_catalog_csv(self.upload("author,publisher\n作者,出版社\n"))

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

    def test_publisher_is_imported_only_when_present(self):
        content = (
            "ISBN,书名,作者,出版社名称\n"
            "WITH-PUBLISHER,有出版社,作者甲,出版社甲\n"
            "WITHOUT-PUBLISHER,无出版社,作者乙,\n"
        )

        report = import_catalog_csv(self.upload(content))

        with_publisher = Book.objects.get(isbn="WITH-PUBLISHER")
        without_publisher = Book.objects.get(isbn="WITHOUT-PUBLISHER")
        self.assertEqual(report.created, 2)
        self.assertEqual(report.skipped, 0)
        self.assertEqual(with_publisher.publisher.publisher_name, "出版社甲")
        self.assertIsNone(without_publisher.publisher)
        self.assertEqual(Publisher.objects.count(), 1)

    def test_uploading_chinese_csv_imports_through_admin_page(self):
        self.client.force_login(self.admin)
        uploaded = self.upload(
            "书名,作者,出版年份,ISBN,出版社,页数,评分,类型,简介\n"
            "三体,刘慈欣,2008,9787536692930,重庆出版社,302,9.3,硬科幻,文明接触\n"
        )

        response = self.client.post(reverse("books:import_books"), {"file": uploaded})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "新增书目 1 本")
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

    def test_import_accepts_series_spreadsheet_without_isbn(self):
        data = (
            "序号;作品名称;作品类型;册数;出版年份\n"
            "1;测试作品;续作;系列;2012-2013\n"
            "2;;;;\n"
        ).encode("gb18030")
        for expected_created in (1, 0):
            report = import_catalog_csv(SimpleUploadedFile("series.csv", data))
            self.assertEqual(report.created, expected_created)
            self.assertEqual(report.copies_added, expected_created)
            self.assertEqual(report.skipped, 0)
            self.assertIn("取起始年 2012", report.warnings[0])
        book = Book.objects.get(title="测试作品")
        self.assertTrue(book.isbn.startswith("CAT-"))
        self.assertEqual(book.publication_year, 2012)
        self.assertEqual(book.copies.count(), 1)
        self.assertIsNone(book.author)
        self.assertIsNone(book.publisher)
