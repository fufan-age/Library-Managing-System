from django.urls import path

from . import views

app_name = "community"

urlpatterns = [
    path("books/<int:book_id>/posts/", views.book_posts, name="book_posts"),
    path("books/<int:book_id>/posts/create/", views.create_post, name="create_post"),
    path("posts/<int:post_id>/delete/", views.delete_post, name="delete_post"),
    path("posts/<int:post_id>/comments/", views.add_comment, name="add_comment"),
    path("comments/<int:comment_id>/delete/", views.delete_comment, name="delete_comment"),
    path("posts/<int:post_id>/like/", views.toggle_like, name="toggle_like"),
]
