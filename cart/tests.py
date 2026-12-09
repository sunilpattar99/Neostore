from django.test import TestCase

# Create your tests here.
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import Category, Product
from .models import CheckoutDraft

User = get_user_model()

# Tests must never touch a real Redis instance
LOCMEM = {'default': {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'cart-tests',
}}

SHIPPING = {
    'shipping_name': 'Asha Rao',
    'shipping_phone': '9876543210',
    'shipping_address': '12 MG Road',
    'city': 'Pune',
    'postal_code': '411017',
}


class BaseCartTest(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username='asha', email='asha@example.com', password='Pass12345!')
        self.other = User.objects.create_user(
            username='ravi', email='ravi@example.com', password='Pass12345!')

        category = Category.objects.create(name='Electronics')
        self.phone = Product.objects.create(
            name='Nova Phone', description='5G phone',
            price=Decimal('1000.00'), stock=5, category=category)
        self.cable = Product.objects.create(
            name='USB Cable', description='1m cable',
            price=Decimal('250.50'), stock=100, category=category)
        self.hidden = Product.objects.create(
            name='Hidden Item', description='x', price=Decimal('10.00'),
            stock=5, category=category, is_active=False)

        self.client.force_authenticate(self.user)
        self.cart_url = reverse('cart-detail')
        self.items_url = reverse('cart-items')

    def add(self, product, quantity=1):
        return self.client.post(
            self.items_url, {'product_id': product.pk, 'quantity': quantity}, format='json')


@override_settings(CACHES=LOCMEM)
class CartAPITests(BaseCartTest):
    def test_cart_requires_authentication(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.cart_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_new_user_has_empty_cart(self):
        response = self.client.get(self.cart_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['items'], [])
        self.assertEqual(response.data['subtotal'], '0.00')

    def test_add_item(self):
        response = self.add(self.phone, 2)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['total_items'], 2)
        self.assertEqual(response.data['subtotal'], '2000.00')

    def test_adding_same_product_increments_quantity(self):
        self.add(self.phone, 1)
        response = self.add(self.phone, 2)
        self.assertEqual(len(response.data['items']), 1)
        self.assertEqual(response.data['items'][0]['quantity'], 3)

    def test_cannot_exceed_stock(self):
        self.assertEqual(self.add(self.phone, 6).status_code, status.HTTP_409_CONFLICT)

    def test_stock_check_is_cumulative(self):
        self.add(self.phone, 3)
        self.assertEqual(self.add(self.phone, 3).status_code, status.HTTP_409_CONFLICT)

    def test_cannot_exceed_per_item_limit(self):
        self.assertEqual(self.add(self.cable, 11).status_code, status.HTTP_400_BAD_REQUEST)

    def test_inactive_product_cannot_be_added(self):
        self.assertEqual(self.add(self.hidden).status_code, status.HTTP_404_NOT_FOUND)

    def test_update_quantity(self):
        self.add(self.phone, 1)
        url = reverse('cart-item-detail', kwargs={'product_id': self.phone.pk})
        response = self.client.patch(url, {'quantity': 4}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['subtotal'], '4000.00')

    def test_remove_item(self):
        self.add(self.phone, 1)
        url = reverse('cart-item-detail', kwargs={'product_id': self.phone.pk})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['items'], [])

    def test_remove_missing_item_returns_404(self):
        url = reverse('cart-item-detail', kwargs={'product_id': self.phone.pk})
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_clear_cart(self):
        self.add(self.phone, 1)
        self.add(self.cable, 2)
        self.assertEqual(self.client.delete(self.cart_url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.client.get(self.cart_url).data['items'], [])

    def test_carts_are_isolated_between_users(self):
        self.add(self.phone, 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.cart_url).data['items'], [])

    # ---------- caching ----------
    def test_cart_read_is_served_from_cache(self):
        self.add(self.phone, 1)               # warms the cache
        with self.assertNumQueries(0):
            response = self.client.get(self.cart_url)
        self.assertEqual(response.data['total_items'], 1)

    def test_cache_is_invalidated_after_a_change(self):
        self.add(self.phone, 1)
        self.client.get(self.cart_url)        # cached with 1 item
        self.add(self.cable, 1)
        self.assertEqual(len(self.client.get(self.cart_url).data['items']), 2)

@override_settings(CACHES=LOCMEM)
class CheckoutAPITests(BaseCartTest):
    def setUp(self):
        super().setUp()
        self.checkout_url = reverse('checkout-create')

    def checkout(self, payload=None):
        return self.client.post(self.checkout_url, payload or SHIPPING, format='json')

    def test_checkout_creates_draft_with_snapshot(self):
        self.add(self.phone, 2)
        self.add(self.cable, 1)
        response = self.checkout()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['total_amount'], '2250.50')
        self.assertEqual(response.data['status'], 'DRAFT')
        self.assertEqual(len(response.data['items_snapshot']), 2)

    def test_empty_cart_cannot_checkout(self):
        self.assertEqual(self.checkout().status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_address_fields_rejected(self):
        self.add(self.phone, 1)
        bad = {**SHIPPING, 'postal_code': '12'}
        self.assertEqual(self.checkout(bad).status_code, status.HTTP_400_BAD_REQUEST)

    def test_checkout_blocked_when_stock_dropped(self):
        self.add(self.phone, 3)
        Product.objects.filter(pk=self.phone.pk).update(stock=1)
        self.assertEqual(self.checkout().status_code, status.HTTP_409_CONFLICT)

    def test_checkout_uses_fresh_price_not_cached_price(self):
        self.add(self.phone, 1)                              # cache now holds 1000.00
        Product.objects.filter(pk=self.phone.pk).update(price=Decimal('1200.00'))
        self.assertEqual(self.checkout().data['total_amount'], '1200.00')

    def test_new_checkout_expires_the_previous_draft(self):
        self.add(self.phone, 1)
        first = self.checkout().data['id']
        self.checkout()
        self.assertEqual(CheckoutDraft.objects.get(pk=first).status, CheckoutDraft.Status.EXPIRED)

    def test_user_can_view_own_draft_only(self):
        self.add(self.phone, 1)
        draft_id = self.checkout().data['id']
        url = reverse('checkout-detail', kwargs={'pk': draft_id})
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)