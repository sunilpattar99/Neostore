from django.test import TestCase

# Create your tests here.
from django.urls import reverse
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status

User = get_user_model()


class AuthTests(APITestCase):
    def setUp(self):
        self.register_url = reverse('register')
        self.login_url = reverse('login')
        self.profile_url = reverse('profile')
        self.user_data = {
            "username": "priya",
            "email": "priya@example.com",
            "password": "StrongPass123!",
            "phone_number": "9876543210",
        }

    def test_user_registration(self):
        response = self.client.post(self.register_url, self.user_data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.count(), 1)

    def test_user_login(self):
        User.objects.create_user(
            username="priya", email="priya@example.com", password="StrongPass123!"
        )
        response = self.client.post(self.login_url, {
            "email": "priya@example.com", "password": "StrongPass123!"
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_profile_requires_auth(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_profile_access(self):
        User.objects.create_user(
            username="priya", email="priya@example.com", password="StrongPass123!"
        )
        login_response = self.client.post(self.login_url, {
            "email": "priya@example.com", "password": "StrongPass123!"
        })
        token = login_response.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "priya@example.com")
