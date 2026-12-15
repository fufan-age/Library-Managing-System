from django.contrib import admin

from .models import CommunityPost, PostComment, PostLike


class PostCommentInline(admin.TabularInline):
    model = PostComment
    extra = 0
    readonly_fields = ("author", "body", "created_at")


@admin.register(CommunityPost)
class CommunityPostAdmin(admin.ModelAdmin):
    list_display = ("book", "title", "author", "created_at")
    list_filter = ("created_at",)
    search_fields = ("book__title", "title", "body", "author__username")
    readonly_fields = ("created_at", "updated_at")
    inlines = (PostCommentInline,)


@admin.register(PostLike)
class PostLikeAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")
    search_fields = ("post__book__title", "user__username")
    readonly_fields = ("post", "user", "created_at")
