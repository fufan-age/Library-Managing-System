from django.test import TestCase
from django.urls import reverse

from .models import CustomUser, Role


class PrivacyConsentTests(TestCase):
    def setUp(self):
        self.reader_role = Role.objects.get(role_name="Reader")
        self.reader = CustomUser.objects.create_user(
            username="privacy-reader",
            email="privacy-reader@example.test",
            password="safe-test-password",
            first_name="隐私测试",
            role=self.reader_role,
        )

    def test_login_requires_privacy_consent(self):
        response = self.client.post(reverse("login"), {
            "username": self.reader.username,
            "password": "safe-test-password",
        })

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "请先阅读并同意隐私政策")

    def test_privacy_consent_allows_login_and_ai_consent_is_separate(self):
        response = self.client.post(reverse("login"), {
            "username": self.reader.username,
            "password": "safe-test-password",
            "privacy_consent": "on",
        })

        self.assertRedirects(response, reverse("dashboard"))
        self.assertIn("_auth_user_id", self.client.session)
        self.assertTrue(self.client.session["privacy_consent_accepted"])
        self.assertFalse(self.client.session["ai_data_sharing_accepted"])

    def test_login_returns_reader_to_safe_requested_feature(self):
        target = reverse("seats:seat_map")
        response = self.client.post(reverse("login"), {
            "username": self.reader.username,
            "password": "safe-test-password",
            "privacy_consent": "on",
            "next": target,
        })

        self.assertRedirects(response, target)

    def test_login_explains_protected_feature_from_next_target(self):
        response = self.client.get(reverse("login"), {"next": reverse("seats:seat_map")})

        self.assertContains(response, "座位预约、签到和暂离管理仅对已登录读者开放")
        self.assertContains(response, 'name="next"')

    def test_login_rejects_external_next_url(self):
        response = self.client.post(reverse("login"), {
            "username": self.reader.username,
            "password": "safe-test-password",
            "privacy_consent": "on",
            "next": "https://example.invalid/steal-session",
        })

        self.assertRedirects(response, reverse("dashboard"))

    def test_ai_consent_is_recorded_only_when_separately_checked(self):
        self.client.post(reverse("login"), {
            "username": self.reader.username,
            "password": "safe-test-password",
            "privacy_consent": "on",
            "ai_data_sharing_consent": "on",
        })

        self.assertTrue(self.client.session["ai_data_sharing_accepted"])

    def test_registration_requires_privacy_consent(self):
        response = self.client.post(reverse("register"), {
            "username": "new-privacy-reader",
            "first_name": "新读者",
            "last_name": "",
            "email": "new-privacy-reader@example.test",
            "phone": "",
            "password1": "safe-test-password",
            "password2": "safe-test-password",
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(CustomUser.objects.filter(username="new-privacy-reader").exists())

    def test_privacy_policy_page_is_available_before_login(self):
        response = self.client.get(reverse("privacy_policy"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AI 功能的数据使用")

    def test_django_admin_has_a_link_back_to_the_staff_dashboard(self):
        admin_role = Role.objects.get(role_name="Admin")
        admin = CustomUser.objects.create_superuser(
            username="privacy-admin",
            email="privacy-admin@example.test",
            password="safe-test-password",
            first_name="管理员",
            role=admin_role,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "返回管理主页")
        self.assertContains(response, "window.history.back()")

    def test_reader_management_page_has_distinct_back_and_staff_home_actions(self):
        admin_role = Role.objects.get(role_name="Admin")
        admin = CustomUser.objects.create_superuser(
            username="reader-list-admin",
            email="reader-list-admin@example.test",
            password="safe-test-password",
            first_name="管理员",
            role=admin_role,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("reader_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="staff-page-navigation__back" type="button"')
        self.assertContains(response, 'class="staff-page-navigation__home" href="/staff-dashboard/"')
        self.assertContains(response, "window.history.back()")

    def test_catalog_management_page_has_both_navigation_actions(self):
        admin_role = Role.objects.get(role_name="Admin")
        admin = CustomUser.objects.create_superuser(
            username="catalog-navigation-admin",
            email="catalog-navigation-admin@example.test",
            password="safe-test-password",
            first_name="管理员",
            role=admin_role,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("books:manage_books"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "staff-page-navigation__back")
        self.assertContains(response, "返回管理主页")
