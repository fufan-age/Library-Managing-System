from django.urls import path

from . import views

app_name = "seats"

urlpatterns = [
    path("", views.seat_map, name="seat_map"),
    path("state/", views.seat_state, name="state"),
    path("check-in/", views.check_in_page, name="check_in"),
    path("check-in/<uuid:token>/", views.check_in_page, name="check_in_token"),
    path("activity/", views.activity, name="activity"),
    path("recommend/", views.ai_recommend, name="ai_recommend"),
    path("dashboard/", views.dashboard, name="dashboard"),
]
