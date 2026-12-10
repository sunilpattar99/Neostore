from django.test import TestCase

# Create your tests here.
from datetime import timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from cart.models import CheckoutDraft
from catalog.models import Product

from .factories import LOCMEM, StoreFixtureMixin
from .models import Order
from .services import expire_unpaid_orders


@override_settings(CACHES=LOCMEM)
class OrderAPITests(StoreFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.orders_url = reverse('order-list')

    def create_order(self, draft_id):
        return self.client.post(self.orders_url, {'checkout_id': draft_id}, format='json')

    # ---------- creation ----------
    def test_create_order_deducts_stock_and_empties_cart(self):
        draft_id = self.make_checkout({self.phone: 2, self.cable: 1})
        response = self.create_order(draft_id)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['status'], 'PENDING_PAYMENT')
        self.assertEqual(response.data['total_amount'], '2250.50')
        self.assertTrue(response.data['order_number'].startswith('NS-'))

        self.phone.refresh_from_db()
        self.cable.refresh_from_db()
        self.assertEqual(self.phone.stock, 3)
        self.assertEqual(self.cable.stock, 99)
        self.assertEqual(self.client.get(reverse('cart-detail')).data['items'], [])

    def test_creating_order_twice_returns_same_order(self):
        draft_id = self.make_checkout({self.phone: 2})
        first = self.create_order(draft_id)
        second = self.create_order(draft_id)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data['order_number'], second.data['order_number'])
        self.assertEqual(Order.objects.count(), 1)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 3)          # deducted once, not twice

    def test_cannot_order_from_another_users_checkout(self):
        draft_id = self.make_checkout({self.phone: 1})
        self.client.force_authenticate(self.other)
        self.assertEqual(self.create_order(draft_id).status_code, status.HTTP_404_NOT_FOUND)

    def test_expired_checkout_is_rejected(self):
        draft_id = self.make_checkout({self.phone: 1})
        CheckoutDraft.objects.filter(pk=draft_id).update(
            expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.create_order(draft_id).status_code, status.HTTP_410_GONE)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 5)

    def test_insufficient_stock_rolls_back_everything(self):
        draft_id = self.make_checkout({self.phone: 1, self.cable: 1})
        Product.objects.filter(pk=self.cable.pk).update(stock=0)

        self.assertEqual(self.create_order(draft_id).status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Order.objects.count(), 0)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 5)          # untouched even though it was in stock
        self.assertEqual(CheckoutDraft.objects.get(pk=draft_id).status, 'DRAFT')

    def test_order_keeps_the_price_shown_at_checkout(self):
        draft_id = self.make_checkout({self.phone: 1})
        Product.objects.filter(pk=self.phone.pk).update(price=Decimal('1500.00'))
        response = self.create_order(draft_id)
        self.assertEqual(response.data['total_amount'], '1000.00')
        self.assertEqual(response.data['items'][0]['unit_price'], '1000.00')

    # ---------- visibility ----------
    def test_users_only_see_their_own_orders(self):
        number = self.place_order()
        self.assertEqual(self.client.get(self.orders_url).data['count'], 1)

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.orders_url).data['count'], 0)
        detail = reverse('order-detail', kwargs={'order_number': number})
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_404_NOT_FOUND)

    def test_staff_can_open_any_order(self):
        number = self.place_order()
        self.client.force_authenticate(self.admin)
        detail = reverse('order-detail', kwargs={'order_number': number})
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_200_OK)

    # ---------- cancel / expire ----------
    def test_customer_can_cancel_unpaid_order_and_stock_returns(self):
        number = self.place_order({self.phone: 2})
        url = reverse('order-cancel', kwargs={'order_number': number})

        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'CANCELLED')
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 5)

        self.assertEqual(self.client.post(url).status_code, status.HTTP_409_CONFLICT)

    def test_expiry_cancels_stale_orders_only(self):
        stale = self.place_order({self.phone: 2})
        fresh = self.place_order({self.cable: 1})
        Order.objects.filter(order_number=stale).update(
            payment_deadline=timezone.now() - timedelta(minutes=1))

        self.assertEqual(expire_unpaid_orders(), 1)
        self.assertEqual(Order.objects.get(order_number=stale).status, 'CANCELLED')
        self.assertEqual(Order.objects.get(order_number=fresh).status, 'PENDING_PAYMENT')
        self.phone.refresh_from_db()
        self.cable.refresh_from_db()
        self.assertEqual(self.phone.stock, 5)          # returned
        self.assertEqual(self.cable.stock, 99)         # still reserved
        self.assertEqual(expire_unpaid_orders(), 0)    # running again is harmless

    # ---------- tracking and fulfilment ----------
    def test_tracking_shows_timeline(self):
        number = self.place_order()
        url = reverse('order-tracking', kwargs={'order_number': number})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'PENDING_PAYMENT')
        self.assertEqual(len(response.data['timeline']), 1)

    def test_admin_fulfilment_flow(self):
        number = self.place_order()
        Order.objects.filter(order_number=number).update(status='PAID')
        url = reverse('order-status', kwargs={'order_number': number})

        self.client.force_authenticate(self.admin)
        self.assertEqual(
            self.client.post(url, {'status': 'PROCESSING'}, format='json').status_code, 200)
        # shipping requires a tracking number
        self.assertEqual(
            self.client.post(url, {'status': 'SHIPPED'}, format='json').status_code, 400)
        shipped = self.client.post(
            url, {'status': 'SHIPPED', 'carrier': 'BlueDart', 'tracking_number': 'BD123'},
            format='json')
        self.assertEqual(shipped.status_code, 200)
        self.assertEqual(shipped.data['tracking_number'], 'BD123')
        self.assertEqual(
            self.client.post(url, {'status': 'DELIVERED'}, format='json').status_code, 200)

        self.client.force_authenticate(self.user)
        tracking = self.client.get(reverse('order-tracking', kwargs={'order_number': number}))
        self.assertEqual(
            [step['to_status'] for step in tracking.data['timeline']],
            ['PENDING_PAYMENT', 'PROCESSING', 'SHIPPED', 'DELIVERED'])

    def test_status_endpoint_is_admin_only_and_enforces_transitions(self):
        number = self.place_order()
        url = reverse('order-status', kwargs={'order_number': number})

        self.assertEqual(
            self.client.post(url, {'status': 'PROCESSING'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        jump = self.client.post(
            url, {'status': 'SHIPPED', 'tracking_number': 'X1'}, format='json')
        self.assertEqual(jump.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Order.objects.get(order_number=number).status, 'PENDING_PAYMENT')