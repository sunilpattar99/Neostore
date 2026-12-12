import threading
from datetime import timedelta
from decimal import Decimal
from unittest import skipIf

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from cart.exceptions import InsufficientStock
from cart.models import CheckoutDraft
from catalog.models import Category, Product

from . import services
from .models import Order


@skipIf(connection.vendor == 'sqlite', 'Row locking needs PostgreSQL or MySQL')
class OversellRaceTest(TransactionTestCase):
    def setUp(self):
        User = get_user_model()
        category = Category.objects.create(name='Race')
        self.product = Product.objects.create(
            name='Last Unit', description='x', price=Decimal('100.00'),
            stock=1, category=category)

        self.buyers = []
        for n in range(2):
            user = User.objects.create_user(
                username=f'buyer{n}', email=f'buyer{n}@example.com', password='Pass12345!')
            draft = CheckoutDraft.objects.create(
                user=user, shipping_name='A', shipping_phone='9876543210',
                shipping_address='x', city='Pune', postal_code='411017',
                items_snapshot=[{
                    'product_id': self.product.pk, 'name': self.product.name,
                    'unit_price': '100.00', 'quantity': 1, 'line_total': '100.00'}],
                total_amount=Decimal('100.00'),
                expires_at=timezone.now() + timedelta(minutes=30))
            self.buyers.append((user, draft.pk))

    def test_only_one_buyer_gets_the_last_unit(self):
        barrier = threading.Barrier(2)       # release both threads at the same instant
        results = []

        def attempt(user, draft_id):
            try:
                barrier.wait()
                services.create_order_from_checkout(user, draft_id)
                results.append('ok')
            except InsufficientStock:
                results.append('sold_out')
            finally:
                connection.close()

        threads = [threading.Thread(target=attempt, args=buyer) for buyer in self.buyers]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sorted(results), ['ok', 'sold_out'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)
        self.assertEqual(Order.objects.count(), 1)