from django.test import TestCase

# Create your tests here.
import json
import uuid

from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from orders.factories import LOCMEM, StoreFixtureMixin
from orders.models import Order, OrderStatusHistory

from .gateways import sign_payload
from .models import Payment, WebhookEvent


@override_settings(
    CACHES=LOCMEM,
    PAYMENT_WEBHOOK_SECRET='test-secret',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class PaymentAPITests(StoreFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.order_number = self.place_order({self.phone: 2})     # total 2000.00
        self.provider = APIClient()          # unauthenticated, like a real payment provider

    # ---------- helpers ----------
    def initiate(self, method='CARD'):
        return self.client.post(
            reverse('payment-create'),
            {'order_number': self.order_number, 'method': method}, format='json')

    def webhook(self, reference, *, kind='payment.succeeded', amount='2000.00',
                event_id=None, secret=None):
        event = {
            'event_id': event_id or f"evt_{uuid.uuid4().hex}",
            'type': kind, 'reference': reference, 'amount': amount, 'currency': 'INR',
        }
        if kind == 'payment.failed':
            event['failure_reason'] = 'Card declined'
        return self.send_raw(json.dumps(event).encode(), secret)

    def send_raw(self, body, secret=None):
        return self.provider.post(
            reverse('payment-webhook'), data=body, content_type='application/json',
            HTTP_X_NEOSTORE_SIGNATURE=sign_payload(body, secret))

    def reference(self):
        return self.initiate().data['provider_reference']

    # ---------- starting a payment ----------
    def test_initiate_payment(self):
        response = self.initiate()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['status'], 'CREATED')
        self.assertEqual(response.data['amount'], '2000.00')
        self.assertEqual(response.data['order_number'], self.order_number)
        self.assertTrue(response.data['provider_reference'].startswith('mock_pay_'))

    def test_initiating_twice_reuses_the_open_payment(self):
        first = self.initiate()
        second = self.initiate(method='UPI')
        self.assertEqual(first.data['id'], second.data['id'])
        self.assertEqual(Payment.objects.count(), 1)

    def test_cannot_pay_for_someone_elses_order(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.initiate().status_code, status.HTTP_404_NOT_FOUND)

    def test_unknown_payment_method_rejected(self):
        self.assertEqual(self.initiate('BITCOIN').status_code, status.HTTP_400_BAD_REQUEST)

    # ---------- webhook: success ----------
    def test_successful_payment_marks_order_paid_and_sends_email(self):
        reference = self.reference()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.webhook(reference)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {'status': 'processed'})

        order = Order.objects.get(order_number=self.order_number)
        self.assertEqual(order.status, 'PAID')
        self.assertIsNotNone(order.paid_at)

        payment = Payment.objects.get()
        self.assertEqual(payment.status, 'SUCCESS')
        self.assertTrue(payment.receipt_number.startswith('NSR-'))

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn(self.order_number, mail.outbox[0].subject)

    def test_duplicate_event_is_processed_only_once(self):
        reference = self.reference()
        with self.captureOnCommitCallbacks(execute=True):
            self.webhook(reference, event_id='evt_dup')
            second = self.webhook(reference, event_id='evt_dup')

        self.assertEqual(second.data, {'status': 'duplicate'})
        self.assertEqual(WebhookEvent.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            OrderStatusHistory.objects.filter(
                order__order_number=self.order_number, to_status='PAID').count(), 1)

    # ---------- webhook: rejected input ----------
    def test_bad_signature_is_rejected(self):
        reference = self.reference()
        response = self.webhook(reference, secret='wrong-secret')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Payment.objects.get().status, 'CREATED')
        self.assertEqual(Order.objects.get().status, 'PENDING_PAYMENT')

    def test_amount_mismatch_is_rejected_and_not_recorded(self):
        reference = self.reference()
        response = self.webhook(reference, amount='1.00')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(WebhookEvent.objects.count(), 0)     # rolled back, retry possible
        self.assertEqual(Payment.objects.get().status, 'CREATED')

    def test_malformed_body_is_rejected(self):
        response = self.send_raw(b'this is not json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unknown_reference_is_ignored(self):
        response = self.webhook('mock_pay_doesnotexist')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {'status': 'ignored'})

    # ---------- failures and edge cases ----------
    def test_failed_payment_leaves_order_open_for_retry(self):
        first = self.initiate().data
        self.webhook(first['provider_reference'], kind='payment.failed')

        payment = Payment.objects.get(pk=first['id'])
        self.assertEqual(payment.status, 'FAILED')
        self.assertEqual(payment.failure_reason, 'Card declined')
        self.assertEqual(Order.objects.get().status, 'PENDING_PAYMENT')

        retry = self.initiate(method='UPI').data
        self.assertNotEqual(retry['id'], first['id'])
        self.assertNotEqual(retry['provider_reference'], first['provider_reference'])

    def test_payment_after_cancellation_is_flagged_for_refund(self):
        reference = self.reference()
        self.client.post(reverse('order-cancel', kwargs={'order_number': self.order_number}))

        response = self.webhook(reference)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Order.objects.get().status, 'CANCELLED')
        self.assertEqual(Payment.objects.get().status, 'REFUND_REQUIRED')
        self.assertEqual(len(mail.outbox), 0)

    def test_paid_order_cannot_be_paid_again(self):
        self.webhook(self.reference())
        self.assertEqual(self.initiate().status_code, status.HTTP_409_CONFLICT)

    # ---------- receipt ----------
    def test_receipt_available_only_after_success(self):
        payment = self.initiate().data
        url = reverse('payment-receipt', kwargs={'pk': payment['id']})
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

        self.webhook(payment['provider_reference'])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['receipt_number'].startswith('NSR-'))
        self.assertEqual(response.data['order_number'], self.order_number)
        self.assertEqual(response.data['items'][0]['name'], 'Nova Phone')