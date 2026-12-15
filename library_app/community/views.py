from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from books.models import Book
from users.decorators import role_required

from .forms import CommunityPostForm, PostCommentForm
from .models import CommunityPost, PostComment, PostLike
from .selectors import posts_for_book


def _book_posts_url(book_id):
    return reverse("community:book_posts", args=[book_id])


def book_posts(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    return render(
        request,
        "community/book_posts.html",
        {
            "book": book,
            "posts": posts_for_book(book, request.user),
            "post_form": CommunityPostForm(),
        },
    )


@login_required
@role_required("Reader")
@require_POST
def create_post(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    form = CommunityPostForm(request.POST, request.FILES)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect(_book_posts_url(book.id))

    post = form.save(commit=False)
    post.book = book
    post.author = request.user
    post.save()
    messages.success(request, "帖子已发布。")
    return redirect(_book_posts_url(book.id))


@login_required
@role_required("Reader")
@require_POST
def delete_post(request, post_id):
    post = get_object_or_404(CommunityPost.objects.select_related("book"), id=post_id)
    book_id = post.book_id
    image = post.image
    post.delete()
    if image:
        image.delete(save=False)
    messages.success(request, "帖子已删除。")
    return redirect(_book_posts_url(book_id))


@login_required
@role_required("Reader")
@require_POST
def add_comment(request, post_id):
    post = get_object_or_404(CommunityPost.objects.select_related("book"), id=post_id)
    form = PostCommentForm(request.POST)
    if form.is_valid():
        PostComment.objects.create(post=post, author=request.user, body=form.cleaned_data["body"])
        messages.success(request, "回复已发布。")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect(_book_posts_url(post.book_id))


@login_required
@role_required("Reader")
@require_POST
def delete_comment(request, comment_id):
    comment = get_object_or_404(PostComment.objects.select_related("post__book"), id=comment_id)
    book_id = comment.post.book_id
    comment.delete()
    messages.success(request, "回复已删除。")
    return redirect(_book_posts_url(book_id))


@login_required
@role_required("Reader")
@require_POST
def toggle_like(request, post_id):
    post = get_object_or_404(CommunityPost, id=post_id)
    try:
        with transaction.atomic():
            like = PostLike.objects.filter(post=post, user=request.user).first()
            if like:
                like.delete()
            else:
                PostLike.objects.create(post=post, user=request.user)
    except IntegrityError:
        # A concurrent duplicate request can only leave one like because of the unique constraint.
        pass
    return redirect(_book_posts_url(post.book_id))
