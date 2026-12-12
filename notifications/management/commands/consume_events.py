import json
import logging
import signal
import time
from collections import defaultdict

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from notifications.handlers import handle_event

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class Command(BaseCommand):
    help = "Consume domain events from Kafka and turn them into notifications."

    def add_arguments(self, parser):
        parser.add_argument('--group', default='neostore-notifications',
                            help="consumer group id; a new id replays the topic from the start")

    def handle(self, *args, **options):
        try:
            from confluent_kafka import Consumer, KafkaError, TopicPartition
        except ImportError:
            raise CommandError("confluent-kafka is not installed. Run: pip install confluent-kafka")

        consumer = Consumer({
            'bootstrap.servers': settings.KAFKA_BOOTSTRAP_SERVERS,
            'group.id': options['group'],
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False,        # we commit only after a message is handled
        })
        consumer.subscribe([settings.KAFKA_EVENTS_TOPIC])

        running = {'on': True}

        def stop(*_):
            running['on'] = False

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)

        attempts = defaultdict(int)
        self.stdout.write(self.style.SUCCESS(
            f"Consuming '{settings.KAFKA_EVENTS_TOPIC}' as group '{options['group']}'. Ctrl+C to stop."))

        try:
            while running['on']:
                close_old_connections()
                message = consumer.poll(1.0)
                if message is None:
                    continue
                if message.error():
                    if message.error().code() != KafkaError._PARTITION_EOF:
                        logger.error("Kafka error: %s", message.error())
                    continue

                position = (message.topic(), message.partition(), message.offset())
                try:
                    event = json.loads(message.value())
                except (ValueError, TypeError):
                    logger.error("Skipping malformed message at %s", position)
                    consumer.commit(message=message, asynchronous=False)
                    continue

                try:
                    ids = handle_event(event)
                except Exception:
                    attempts[position] += 1
                    if attempts[position] < MAX_ATTEMPTS:
                        logger.exception("Failed at %s (attempt %s), retrying",
                                         position, attempts[position])
                        consumer.seek(TopicPartition(*position))   # read the same message again
                        time.sleep(2)
                        continue
                    logger.exception("Giving up on %s; skipping it "
                                     "(production would use a dead-letter topic)", position)
                    ids = []

                attempts.pop(position, None)
                consumer.commit(message=message, asynchronous=False)
                self.stdout.write(
                    f"{event.get('type')} partition={message.partition()} "
                    f"offset={message.offset()} -> {len(ids)} notification(s)")
        finally:
            consumer.close()