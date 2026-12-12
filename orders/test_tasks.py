from datetime import timedelta

from django.conf import settings
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .factories import LOCMEM, StoreFixtureMixin
from .models import Order
from .tasks import expire_unpaid_orders_task


@override_settings(CACHES=LOCMEM)
class ExpiryTaskTests(StoreFixtureMixin, APITestCase):
    def test_scheduled_task_expires_stale_orders(self):
        number = self.place_order()
        Order.objects.filter(order_number=number).update(
            payment_deadline=timezone.now() - timedelta(minutes=1))
        self.assertEqual(expire_unpaid_orders_task(), 1)
        self.assertEqual(Order.objects.get(order_number=number).status, 'CANCELLED')

    def test_beat_schedule_points_at_the_registered_task(self):
        entry = settings.CELERY_BEAT_SCHEDULE['expire-unpaid-orders']
        self.assertEqual(entry['task'], expire_unpaid_orders_task.name)