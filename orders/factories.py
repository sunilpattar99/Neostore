from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from catalog.models import Category, Product

User = get_user_model()

# Tests must never touch a real Redis instance
LOCMEM = {'default': {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'order-tests',
}}

SHIPPING = {
    'shipping_name': 'Asha Rao',
    'shipping_phone': '9876543210',
    'shipping_address': '12 MG Road',
    'city': 'Pune',
    'postal_code': '411017',
}


class StoreFixtureMixin:
    """Mix into an APITestCase: users, products and helpers to place an order."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.user = User.objects.create_user(
            username='asha', email='asha@example.com', password='Pass12345!')
        self.other = User.objects.create_user(
            username='ravi', email='ravi@example.com', password='Pass12345!')
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@neostore.com', password='Admin12345!')

        category = Category.objects.create(name='Electronics')
        self.phone = Product.objects.create(
            name='Nova Phone', description='5G phone',
            price=Decimal('1000.00'), stock=5, category=category)
        self.cable = Product.objects.create(
            name='USB Cable', description='1m cable',
            price=Decimal('250.50'), stock=100, category=category)

        self.client.force_authenticate(self.user)

    def make_checkout(self, items):
        """items: {product: quantity}. Returns the checkout draft id."""
        for product, quantity in items.items():
            self.client.post(
                reverse('cart-items'),
                {'product_id': product.pk, 'quantity': quantity}, format='json')
        response = self.client.post(reverse('checkout-create'), SHIPPING, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['id']

    def place_order(self, items=None):
        """Cart -> checkout -> order. Returns the order number."""
        draft_id = self.make_checkout(items or {self.phone: 1})
        response = self.client.post(
            reverse('order-list'), {'checkout_id': draft_id}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['order_number']