from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from books.models import Author, Book, Category, Publisher
from users.models import CustomUser, Role

from .models import CommunityPost, PostComment, PostLike


class CommunityPostTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        media_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.addCleanup(self.media_directory.cleanup)

        reader_role = Role.objects.get(role_name="Reader")
        self.reader = CustomUser.objects.create_user(
            username="community-reader",
            email="community-reader@example.test",
            password="safe-test-password",
            first_name="读者甲",
            role=reader_role,
        )
        self.other_reader = CustomUser.objects.create_user(
            username="community-reader-2",
            email="community-reader-2@example.test",
            password="safe-test-password",
            first_name="读者乙",
            role=reader_role,
        )
        author = Author.objects.create(author_name="帖子测试作者")
        category = Category.objects.create(category_name="帖子测试分类")
        publisher = Publisher.objects.create(publisher_name="帖子测试出版社")
        self.book = Book.objects.create(
            title="帖子展示测试书",
            isbn="COMMUNITY-BOOK-001",
            author=author,
            category=category,
            publisher=publisher,
        )

    def image_upload(self, name="post.png", image_format="PNG"):
        output = BytesIO()
        Image.new("RGB", (16, 16), color="white").save(output, format=image_format)
        return SimpleUploadedFile(name, output.getvalue(), content_type=f"image/{image_format.lower()}")

    def test_guest_sees_own_and_other_readers_reviews_on_book_page(self):
        from books.models import BookReview

        BookReview.objects.create(book=self.book, user=self.reader, rating=4, comment="已发布评价")
        response = self.client.get(reverse("books:book_detail", args=[self.book.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已发布评价")
        self.assertContains(response, "bi-star-fill rating-star-filled")
        self.assertContains(response, "bi-star rating-star-empty")
        self.assertContains(response, reverse("community:book_posts", args=[self.book.id]))

    def test_guest_can_open_the_independent_book_posts_page(self):
        CommunityPost.objects.create(book=self.book, author=self.reader, body="独立页面中的帖子")

        response = self.client.get(reverse("community:book_posts", args=[self.book.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "独立页面中的帖子")
        self.assertContains(response, self.book.title)

    def test_reader_can_publish_text_post_and_guest_can_read_it(self):
        self.client.force_login(self.reader)
        response = self.client.post(reverse("community:create_post", args=[self.book.id]), {
            "title": "读后感",
            "body": "这是公开的读书分享。",
        })

        self.assertRedirects(response, reverse("community:book_posts", args=[self.book.id]))
        self.client.logout()
        page = self.client.get(reverse("community:book_posts", args=[self.book.id]))

        self.assertContains(page, "读后感")
        self.assertContains(page, "这是公开的读书分享。")

    def test_reader_can_publish_validated_image_post(self):
        self.client.force_login(self.reader)

        response = self.client.post(reverse("community:create_post", args=[self.book.id]), {
            "body": "配图分享",
            "image": self.image_upload(),
        })

        self.assertEqual(response.status_code, 302)
        post = CommunityPost.objects.get(book=self.book)
        self.assertTrue(post.image.name.startswith("community/posts/"))
        post.image.delete(save=False)

    def test_reader_can_delete_another_readers_post(self):
        post = CommunityPost.objects.create(book=self.book, author=self.reader, body="任意读者可以删除")
        self.client.force_login(self.other_reader)

        response = self.client.post(reverse("community:delete_post", args=[post.id]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CommunityPost.objects.filter(id=post.id).exists())

    def test_reader_can_delete_another_readers_review(self):
        from books.models import BookReview

        review = BookReview.objects.create(book=self.book, user=self.reader, rating=3, comment="可删除")
        self.client.force_login(self.other_reader)

        response = self.client.post(reverse("books:delete_review", args=[review.id]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(BookReview.objects.filter(id=review.id).exists())
        self.book.refresh_from_db()
        self.assertEqual(float(self.book.average_rating), 0.0)

    def test_deleted_review_can_be_published_again(self):
        from books.models import BookReview

        BookReview.objects.create(book=self.book, user=self.reader, rating=2, comment="旧评价")
        self.client.force_login(self.other_reader)
        self.client.post(reverse("books:delete_review", args=[BookReview.objects.get(book=self.book).id]))
        self.client.force_login(self.reader)

        response = self.client.post(reverse("books:add_review", args=[self.book.id]), {
            "rating": "5",
            "comment": "重新发布的评价",
        })

        self.assertEqual(response.status_code, 302)
        self.assertTrue(BookReview.objects.filter(book=self.book, user=self.reader, comment="重新发布的评价").exists())

    def test_reader_can_delete_another_readers_comment(self):
        post = CommunityPost.objects.create(book=self.book, author=self.reader, body="帖子")
        comment = PostComment.objects.create(post=post, author=self.reader, body="可删除的回复")
        self.client.force_login(self.other_reader)

        response = self.client.post(reverse("community:delete_comment", args=[comment.id]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(PostComment.objects.filter(id=comment.id).exists())

    def test_comment_requires_reader_login(self):
        post = CommunityPost.objects.create(book=self.book, author=self.reader, body="帖子")

        response = self.client.post(reverse("community:add_comment", args=[post.id]), {"body": "访客回复"})

        self.assertEqual(response.status_code, 302)
        self.assertFalse(PostComment.objects.exists())

    def test_like_toggles_and_is_unique_per_reader(self):
        post = CommunityPost.objects.create(book=self.book, author=self.reader, body="帖子")
        self.client.force_login(self.other_reader)

        self.client.post(reverse("community:toggle_like", args=[post.id]))
        self.client.post(reverse("community:toggle_like", args=[post.id]))

        self.assertFalse(PostLike.objects.filter(post=post, user=self.other_reader).exists())

    def test_invalid_image_is_rejected(self):
        self.client.force_login(self.reader)

        response = self.client.post(reverse("community:create_post", args=[self.book.id]), {
            "body": "坏图片",
            "image": SimpleUploadedFile("invalid.png", b"not an image", content_type="image/png"),
        })

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CommunityPost.objects.exists())

    def test_post_body_is_rendered_as_text(self):
        CommunityPost.objects.create(book=self.book, author=self.reader, body="<script>alert(1)</script>")

        response = self.client.get(reverse("community:book_posts", args=[self.book.id]))

        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")
