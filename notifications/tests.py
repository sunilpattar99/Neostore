from django.test import TestCase

# Create your tests here.
from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from orders.factories import LOCMEM, StoreFixtureMixin
from orders.models import Order
from orders.services import expire_unpaid_orders

from .events import build_event, publish
from .handlers import handle_event
from .kafka_transport import partition_key
from .models import Notification
from .services import deliver, mark_failed


@override_settings(
    CACHES=LOCMEM,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class NotificationFlowTests(StoreFixtureMixin, APITestCase):
    def make_notification(self, key='t1'):
        return Notification.objects.create(
            user=self.user, event_type='test.event', recipient=self.user.email,
            subject='Hello', body='Body', dedupe_key=key)

    # ---------- end-to-end flows ----------
    def test_registration_sends_welcome_email(self):
        payload = {'username': 'meera', 'email': 'meera@example.com',
                   'password': 'StrongPass123!', 'phone_number': '9876543210'}
        with self.captureOnCommitCallbacks(execute=True):
            response = APIClient().post(reverse('register'), payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['meera@example.com'])
        self.assertIn('Welcome', mail.outbox[0].subject)
        self.assertEqual(Notification.objects.get().status, Notification.Status.SENT)

    def test_order_lifecycle_sends_expected_emails(self):
        with self.captureOnCommitCallbacks(execute=True):
            number = self.place_order({self.phone: 1})
        self.assertEqual([m.subject for m in mail.outbox],
                         [f"NeoStore order {number} received"])

        Order.objects.filter(order_number=number).update(status='PAID')
        url = reverse('order-status', kwargs={'order_number': number})
        self.client.force_authenticate(self.admin)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {'status': 'PROCESSING'}, format='json')
        self.assertEqual(len(mail.outbox), 1)          # published, but no email for PROCESSING

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                url, {'status': 'SHIPPED', 'carrier': 'BlueDart', 'tracking_number': 'BD123'},
                format='json')
        shipped = mail.outbox[-1]
        self.assertIn('shipped', shipped.subject)
        self.assertIn('BD123', shipped.body)           # saved before the event was handled
        self.assertIn('BlueDart', shipped.body)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {'status': 'DELIVERED'}, format='json')
        self.assertIn('delivered', mail.outbox[-1].subject)
        self.assertEqual(Notification.objects.filter(status='SENT').count(), 3)

    def test_customer_cancellation_email_states_the_reason(self):
        with self.captureOnCommitCallbacks(execute=True):
            number = self.place_order()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('order-cancel', kwargs={'order_number': number}))
        self.assertIn('cancelled', mail.outbox[-1].subject)
        self.assertIn('Cancelled by customer', mail.outbox[-1].body)

    def test_expiry_email_states_the_reason(self):
        with self.captureOnCommitCallbacks(execute=True):
            number = self.place_order()
        Order.objects.filter(order_number=number).update(
            payment_deadline=timezone.now() - timedelta(minutes=1))
        with self.captureOnCommitCallbacks(execute=True):
            expire_unpaid_orders()
        self.assertIn('Payment window expired', mail.outbox[-1].body)

    # ---------- idempotency and resilience ----------
    def test_replaying_an_event_does_not_duplicate_the_email(self):
        event = build_event('user.registered', {'user_id': self.user.pk})
        handle_event(event)
        handle_event(event)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_events_without_a_template_or_data_are_ignored(self):
        self.assertEqual(handle_event(build_event('order.processing', {'order_id': 1})), [])
        self.assertEqual(handle_event(build_event('order.paid', {'order_id': 999999})), [])
        self.assertEqual(len(mail.outbox), 0)

    def test_failed_delivery_is_recorded_and_can_be_retried(self):
        notification = self.make_notification()
        with patch('notifications.services.send_mail', side_effect=SMTPException('SMTP down')):
            with self.assertRaises(SMTPException):
                deliver(notification.pk)
        notification.refresh_from_db()
        self.assertEqual((notification.status, notification.attempts), ('PENDING', 1))
        self.assertIn('SMTP down', notification.last_error)

        self.assertTrue(deliver(notification.pk))         # SMTP is back
        notification.refresh_from_db()
        self.assertEqual((notification.status, notification.attempts), ('SENT', 2))
        self.assertEqual(len(mail.outbox), 1)

        self.assertFalse(deliver(notification.pk))        # already sent: no duplicate
        self.assertEqual(len(mail.outbox), 1)

    def test_mark_failed_never_downgrades_a_sent_notification(self):
        pending, sent = self.make_notification('a'), self.make_notification('b')
        Notification.objects.filter(pk=sent.pk).update(status='SENT')
        mark_failed(pending.pk, 'gave up')
        mark_failed(sent.pk, 'gave up')
        pending.refresh_from_db()
        sent.refresh_from_db()
        self.assertEqual((pending.status, sent.status), ('FAILED', 'SENT'))

    def test_broker_outage_does_not_break_the_caller(self):
        with patch('notifications.events._dispatch', side_effect=ConnectionError('broker down')):
            with self.assertLogs('notifications.events', level='ERROR'):
                event = publish('user.registered', user_id=self.user.pk)
        self.assertEqual(event['type'], 'user.registered')

    # ---------- transports ----------
    @override_settings(EVENT_BACKEND='kafka')
    def test_kafka_backend_routes_events_to_kafka_not_celery(self):
        with patch('notifications.kafka_transport.publish_to_kafka') as produce:
            event = publish('order.paid', order_id=7)
        produce.assert_called_once_with(event)
        self.assertEqual(len(mail.outbox), 0)

    def test_partition_key_keeps_one_orders_events_together(self):
        paid = build_event('order.paid', {'order_id': 5})
        shipped = build_event('order.shipped', {'order_id': 5})
        other = build_event('order.paid', {'order_id': 6})
        self.assertEqual(partition_key(paid), partition_key(shipped))
        self.assertNotEqual(partition_key(paid), partition_key(other))

    # ---------- API ----------
    def test_users_see_only_their_own_notifications(self):
        self.make_notification('mine')
        Notification.objects.create(
            user=self.other, event_type='test.event', recipient=self.other.email,
            subject='Not yours', body='x', dedupe_key='theirs')

        response = self.client.get(reverse('notification-list'))
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['subject'], 'Hello')

        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(reverse('notification-list')).status_code,
                         status.HTTP_401_UNAUTHORIZED)