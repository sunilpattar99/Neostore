from django.test import TestCase

# Create your tests here.
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Category, Product

User = get_user_model()


class CatalogAPITests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@neostore.com', password='AdminPass123!')
        self.customer = User.objects.create_user(
            username='cust', email='cust@neostore.com', password='CustPass123!')

        self.electronics = Category.objects.create(name='Electronics')
        self.books = Category.objects.create(name='Books')

        self.phone = Product.objects.create(
            name='Nova Phone', description='5G smartphone',
            price=Decimal('19999.00'), stock=10, category=self.electronics)
        self.novel = Product.objects.create(
            name='Midnight Novel', description='A gripping mystery',
            price=Decimal('299.00'), stock=0, category=self.books)
        self.hidden = Product.objects.create(
            name='Hidden Gadget', description='Not for sale',
            price=Decimal('999.00'), stock=5, category=self.electronics,
            is_active=False)

        self.list_url = reverse('product-list')

    # ---------- read access ----------
    def test_list_is_public_and_hides_inactive_products(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 2)

    def test_detail_by_slug(self):
        url = reverse('product-detail', kwargs={'slug': self.phone.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['name'], 'Nova Phone')
        self.assertTrue(response.data['in_stock'])

    # ---------- write access ----------
    def test_anonymous_cannot_create_product(self):
        response = self.client.post(self.list_url, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_cannot_create_product(self):
        self.client.force_authenticate(self.customer)
        response = self.client.post(self.list_url, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_product(self):
        self.client.force_authenticate(self.admin)
        payload = {
            'name': 'Orbit Speaker', 'description': 'Portable speaker',
            'price': '2499.00', 'stock': 20, 'category': self.electronics.pk,
            'specifications': {'battery_hours': 12},
        }
        response = self.client.post(self.list_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['slug'], 'orbit-speaker')

    def test_negative_price_rejected(self):
        self.client.force_authenticate(self.admin)
        payload = {
            'name': 'Bad Item', 'description': 'x', 'price': '-5.00',
            'stock': 1, 'category': self.books.pk,
        }
        response = self.client.post(self.list_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_names_get_unique_slugs(self):
        a = Product.objects.create(name='Twin', description='a', price=10,
                                   category=self.books)
        b = Product.objects.create(name='Twin', description='b', price=10,
                                   category=self.books)
        self.assertNotEqual(a.slug, b.slug)

    # ---------- search / filter / order ----------
    def test_search_by_keyword(self):
        response = self.client.get(self.list_url, {'search': 'phone'})
        self.assertEqual(response.data['count'], 1)

    def test_filter_by_category(self):
        response = self.client.get(self.list_url, {'category': 'books'})
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['name'], 'Midnight Novel')

    def test_filter_by_price_range(self):
        response = self.client.get(self.list_url, {'min_price': 1000})
        self.assertEqual(response.data['count'], 1)

    def test_filter_in_stock(self):
        response = self.client.get(self.list_url, {'in_stock': 'true'})
        self.assertEqual(response.data['count'], 1)

    def test_ordering_by_price_ascending(self):
        response = self.client.get(self.list_url, {'ordering': 'price'})
        self.assertEqual(response.data['results'][0]['name'], 'Midnight Novel')

    def test_browse_by_category_endpoint(self):
        url = reverse('category-products', kwargs={'slug': 'electronics'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)  # hidden product excluded