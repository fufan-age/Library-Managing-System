import secrets

from django.core.cache import caches
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from users.decorators import role_required
from .assistant import (
    MAX_HISTORY_MESSAGE_LENGTH,
    MAX_HISTORY_MESSAGES,
    MAX_QUERY_LENGTH,
    LibraryAssistantUnavailable,
    answer_library_question,
)
from .services import RecommendationUnavailable, recommend_books


@login_required
@role_required("Reader")
@require_http_methods(["GET", "POST"])
def index(request):
    result = None
    error = None
    preference = ""

    if not request.session.get("ai_data_sharing_accepted"):
        error = "AI 推荐会将阅读偏好和借阅类别发送到已配置的 AI 服务。请退出后登录并单独同意 AI 数据共享。"
    elif request.method == "POST":
        preference = request.POST.get("preference", "").strip()
        if len(preference) > 200:
            error = "偏好描述请控制在 200 字以内。"
        else:
            try:
                result = recommend_books(request.user, preference)
            except RecommendationUnavailable as exc:
                error = str(exc)

    return render(
        request,
        "recommendations/index.html",
        {"result": result, "error": error, "preference": preference},
    )


@login_required
@role_required("Reader")
@require_http_methods(["GET", "POST"])
def assistant(request):
    context_cache = caches["assistant_context"]
    history = []
    context_token = request.session.get("library_assistant_context_token")
    if request.session.get("library_assistant_user_id") == request.user.pk and context_token:
        stored_history = context_cache.get(f"reader:{request.user.pk}:{context_token}", [])
        if isinstance(stored_history, list):
            for item in stored_history[-MAX_HISTORY_MESSAGES:]:
                if (
                    not isinstance(item, dict)
                    or item.get("role") not in {"user", "assistant"}
                    or not isinstance(item.get("content"), str)
                ):
                    continue
                message = {
                    "role": item["role"],
                    "content": item["content"][:MAX_HISTORY_MESSAGE_LENGTH],
                }
                if message["role"] == "assistant" and isinstance(item.get("book_titles"), list):
                    message["book_titles"] = [
                        title[:255] for title in item["book_titles"]
                        if isinstance(title, str)
                    ][:5]
                history.append(message)

    question = ""
    answer = None
    error = None
    if not request.session.get("ai_data_sharing_accepted"):
        error = "AI 问答会将你的问题发送到已配置的 AI 服务。请退出后登录并单独同意 AI 数据共享。"
    elif request.method == "POST":
        question = request.POST.get("question", "").strip()
        if not question:
            error = "请输入你想了解的图书问题。"
        elif len(question) > MAX_QUERY_LENGTH:
            error = "问题请控制在 500 字以内。"
        else:
            try:
                answer = answer_library_question(request.user, question, history)
                history.extend([
                    {"role": "user", "content": question[:MAX_HISTORY_MESSAGE_LENGTH]},
                    {
                        "role": "assistant",
                        "content": answer["explanation"][:MAX_HISTORY_MESSAGE_LENGTH],
                        "book_titles": [book["title"] for book in answer["books"][:5]],
                    },
                ])
                history = history[-MAX_HISTORY_MESSAGES:]
                context_token = context_token or secrets.token_urlsafe(32)
                request.session["library_assistant_user_id"] = request.user.pk
                request.session["library_assistant_context_token"] = context_token
                request.session.set_expiry(1800)
                context_cache.set(f"reader:{request.user.pk}:{context_token}", history, timeout=1800)
            except LibraryAssistantUnavailable as exc:
                error = str(exc)

    return render(
        request,
        "recommendations/assistant.html",
        {"question": question, "answer": answer, "error": error, "history": history},
    )
