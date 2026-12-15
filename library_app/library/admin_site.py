from django.contrib import admin
from django.contrib.admin.apps import AdminConfig


class LibraryAdminConfig(AdminConfig):
    default_site = "library.admin_site.LibraryAdminSite"


# Keep display labels local to the admin, without changing model metadata.
class LibraryAdminSite(admin.AdminSite):
    app_labels = {"books": "馆藏管理", "users": "用户管理", "circulation": "借阅管理",
                  "auth": "权限管理", "seats": "座位预约", "community": "读者社区"}
    model_labels = {
        "Author": "作者", "Book": "图书", "BookCopy": "馆藏副本", "BookReview": "书评",
        "Category": "图书分类", "DigitalResource": "数字资源", "Publisher": "出版社",
        "Fine": "费用", "Loan": "借阅记录", "Reservation": "图书预约",
        "Role": "角色", "CustomUser": "用户", "Group": "用户组", "Seat": "座位",
        "SeatCreditAccount": "信用账户", "SeatCreditEvent": "信用记录", "SeatReservation": "座位预约记录",
    }

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        for app in apps:
            app["name"] = self.app_labels.get(app["app_label"], app["name"])
            for model in app["models"]:
                model["name"] = self.model_labels.get(model["object_name"], model["name"])
        return apps
