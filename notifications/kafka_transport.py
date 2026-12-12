import json
import logging

from django.conf import settings

logger = logging.getLogger(__name__)
_producer = None


def partition_key(event):
    """Same key -> same partition -> events for one order are consumed in order."""
    data = event['data']
    if 'order_id' in data:
        return f"order:{data['order_id']}"
    if 'user_id' in data:
        return f"user:{data['user_id']}"
    return event['event_id']


def _get_producer():
    global _producer
    if _producer is None:
        from confluent_kafka import Producer       # imported lazily: Kafka stays optional
        _producer = Producer({
            'bootstrap.servers': settings.KAFKA_BOOTSTRAP_SERVERS,
            'client.id': 'neostore-web',
            'acks': 'all',
            'enable.idempotence': True,
            'message.timeout.ms': 5000,
        })
    return _producer


def publish_to_kafka(event):
    errors = []

    def on_delivery(err, _message):
        if err is not None:
            errors.append(err)

    producer = _get_producer()
    producer.produce(
        topic=settings.KAFKA_EVENTS_TOPIC,
        key=partition_key(event),
        value=json.dumps(event).encode(),
        on_delivery=on_delivery,
    )
    still_queued = producer.flush(5)     # wait up to 5s so a failure can be reported
    if still_queued or errors:
        raise RuntimeError(f"Kafka delivery failed: {errors or 'timed out'}")