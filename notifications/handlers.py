from .services import create_notifications
from .tasks import deliver_notification


def handle_event(event):
    """Create the notification rows for an event and queue their delivery."""
    ids = create_notifications(event)
    for notification_id in ids:
        deliver_notification.delay(notification_id)
    return ids