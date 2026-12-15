from django.db.models import Count, Prefetch

from .models import CommunityPost, PostComment, PostLike


def posts_for_book(book, user):
    comments = PostComment.objects.select_related("author")
    if user.is_authenticated:
        user_likes = PostLike.objects.filter(user=user)
    else:
        user_likes = PostLike.objects.none()

    return (
        CommunityPost.objects.filter(book=book)
        .select_related("author")
        .annotate(like_count=Count("likes", distinct=True))
        .prefetch_related(
            Prefetch("comments", queryset=comments),
            Prefetch("likes", queryset=user_likes, to_attr="viewer_likes"),
        )
    )
