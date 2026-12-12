import logging
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def build_event(event_type, data):
    return {
        'event_id': uuid.uuid4().hex,
        'type': event_type,                       # e.g. "order.paid"
        'occurred_at': timezone.now().isoformat(),
        'data': data,                             # IDs only, never personal data
    }


def _dispatch(event):
    """Hand the event to whichever transport is configured."""
    if getattr(settings, 'EVENT_BACKEND', 'celery') == 'kafka':
        from .kafka_transport import publish_to_kafka
        publish_to_kafka(event)
    else:
        from .tasks import process_event
        process_event.delay(event)


def publish(event_type, **data):
    event = build_event(event_type, data)
    try:
        _dispatch(event)
    except Exception:
        # The business transaction has already committed. A dead broker must not turn a
        # successful payment into a 500, so we log it and carry on (see the report's limitations).
        logger.exception("Could not publish event %s", event_type)
    return event


def publish_on_commit(event_type, **data):
    """Publish only once the surrounding DB transaction has really committed."""
    transaction.on_commit(lambda: publish(event_type, **data))