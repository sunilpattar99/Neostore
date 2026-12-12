import logging

from celery import shared_task
from django.db import OperationalError

from .services import deliver, mark_failed

logger = logging.getLogger(__name__)

MAX_DELIVERY_RETRIES = 5


@shared_task(
    name='notifications.process_event',
    autoretry_for=(OperationalError,), retry_backoff=True, max_retries=3,
)
def process_event(event):
    from .handlers import handle_event      # imported here to avoid a circular import
    return handle_event(event)


@shared_task(name='notifications.deliver', bind=True)
def deliver_notification(self, notification_id):
    try:
        deliver(notification_id)
    except Exception as exc:
        if self.request.retries >= MAX_DELIVERY_RETRIES:
            mark_failed(notification_id, exc)
            logger.error("Giving up on notification %s after %s retries: %s",
                         notification_id, self.request.retries, exc)
            return
        countdown = min(30 * 2 ** self.request.retries, 900)    # 30s, 60s, 120s ... max 15 min
        raise self.retry(exc=exc, countdown=countdown)