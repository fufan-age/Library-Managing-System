from django.core.mail import send_mail
from django.conf import settings
from django.db import transaction
from .models import Notification

def create_notification(user, title, message, notification_type='general', link=None, send_email=False):
    """Create in-app notification and optionally send email"""
    notification = Notification.objects.create(
        user=user,
        title=title,
        message=message,
        notification_type=notification_type,
        link=link
    )

    if send_email and user.email:
        full_message = f"""
Hello {user.get_full_name() or user.username},

{message}

---
Online Library Management System
Please do not reply to this email.
"""

        def deliver_email():
            send_mail(
                subject=f'[Library] {title}',
                message=full_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )

        transaction.on_commit(deliver_email, robust=True)

    return notification
