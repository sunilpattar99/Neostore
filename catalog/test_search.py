from decimal import Decimal
from unittest import skipUnless

from django.db import connection
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Category, Product


@skipUnless(connection.vendor == 'postgresql', 'Full-text search needs PostgreSQL')
class PostgresSearchTests(APITestCase):
    def setUp(self):
        category = Category.objects.create(name='Audio')

        def make(name, description):
            return Product.objects.create(
                name=name, description=description, price=Decimal('999.00'),
                stock=5, category=category)

        self.earbuds = make('Wireless Earbuds', 'Compact buds with long battery life')
        self.case = make('Charging Case', 'Spare case that charges your wireless earbuds')
        self.bottle = make('Steel Bottle', 'Keeps drinks cold for hours')
        self.url = reverse('product-list')

    def names(self, **params):
        return [p['name'] for p in self.client.get(self.url, params).data['results']]

    def test_name_matches_outrank_description_matches(self):
        self.assertEqual(self.names(search='wireless'), ['Wireless Earbuds', 'Charging Case'])

    def test_stemming_matches_word_variants(self):
        self.assertCountEqual(self.names(search='earbud'), ['Wireless Earbuds', 'Charging Case'])

    def test_websearch_syntax_supports_exclusion(self):
        self.assertEqual(self.names(search='earbuds -charging'), ['Wireless Earbuds'])

    def test_partial_words_do_not_match(self):
        # Documented trade-off versus icontains: prefix/typo matching is Elasticsearch territory
        self.assertEqual(self.names(search='wire'), [])

    def test_editing_a_product_refreshes_its_search_vector(self):
        self.bottle.name = 'Copper Flask'
        self.bottle.save()
        self.assertEqual(self.names(search='copper'), ['Copper Flask'])
        self.assertEqual(self.names(search='steel'), [])

    def test_stock_only_update_leaves_search_working(self):
        self.earbuds.stock = 1
        self.earbuds.save(update_fields=['stock', 'updated_at'])
        self.assertIn('Wireless Earbuds', self.names(search='wireless'))