import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .builders import BUILDERS
from .models import Notification

logger = logging.getLogger(__name__)


def create_notifications(event):
    """
    Turn an event into Notification rows. Replaying the same event is harmless.
    Returns the ids that still need delivering.
    """
    builder = BUILDERS.get(event['type'])
    if builder is None:
        return []

    draft = builder(event['data'])
    if draft is None:
        logger.warning("No data to build %s from %s", event['type'], event['data'])
        return []

    notification, _ = Notification.objects.get_or_create(
        dedupe_key=f"{event['type']}:{draft.entity_id}:email",
        defaults={
            'user': draft.user,
            'event_type': event['type'],
            'recipient': draft.user.email,
            'subject': draft.subject,
            'body': draft.body,
        },
    )
    if notification.status == Notification.Status.SENT:
        return []
    return [notification.pk]


def deliver(notification_id):
    """
    Send one notification. Safe to call repeatedly: a SENT row is never sent again.
    On failure the attempt is recorded and the exception is re-raised so the caller can retry.
    """
    error = None
    with transaction.atomic():
        notification = (
            Notification.objects.select_for_update().filter(pk=notification_id).first()
        )
        if notification is None or notification.status == Notification.Status.SENT:
            return False

        notification.attempts += 1
        try:
            send_mail(
                subject=notification.subject,
                message=notification.body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[notification.recipient],
            )
        except Exception as exc:
            error = exc
            notification.last_error = f"{type(exc).__name__}: {exc}"[:255]
            notification.save(update_fields=['attempts', 'last_error'])
        else:
            notification.status = Notification.Status.SENT
            notification.sent_at = timezone.now()
            notification.last_error = ''
            notification.save(update_fields=['attempts', 'status', 'sent_at', 'last_error'])

    # Raised AFTER the block, otherwise the rollback would erase the failure we just recorded
    if error is not None:
        raise error
    return True


def mark_failed(notification_id, error=''):
    return (
        Notification.objects.filter(pk=notification_id)
        .exclude(status=Notification.Status.SENT)
        .update(status=Notification.Status.FAILED, last_error=str(error)[:255])
    )