from django.test import TestCase

# Create your tests here.
from io import StringIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle

User = get_user_model()


class HealthEndpointTests(APITestCase):
    def test_healthy(self):
        response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'status': 'ok', 'checks': {'database': 'ok', 'cache': 'ok'}})

    def test_database_down_returns_503(self):
        with patch('core.views.connection') as connection:
            connection.cursor.side_effect = OperationalError('db down')
            response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['status'], 'unhealthy')
        self.assertEqual(response.json()['checks']['database'], 'down')

    def test_cache_down_is_degraded_but_still_200(self):
        with patch('core.views.cache') as fake_cache:
            fake_cache.get.return_value = None
            response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'degraded')
        self.assertEqual(response.json()['checks']['cache'], 'down')

    def test_only_safe_methods_allowed(self):
        self.assertEqual(self.client.post(reverse('health')).status_code, 405)


class WaitForDbTests(TestCase):
    def test_returns_when_database_is_up(self):
        out = StringIO()
        call_command('wait_for_db', '--timeout', '5', stdout=out)
        self.assertIn('ready', out.getvalue())

    def test_gives_up_after_timeout(self):
        broken = MagicMock()
        broken.ensure_connection.side_effect = OperationalError('refused')
        with patch('core.management.commands.wait_for_db.connections', {'default': broken}):
            with self.assertRaises(CommandError):
                call_command('wait_for_db', '--timeout', '0')


class AuthThrottleTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_login_is_rate_limited(self):
        url = reverse('login')
        payload = {'email': 'nobody@example.com', 'password': 'wrong-password'}
        with patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'auth': '3/min'}):
            codes = [self.client.post(url, payload, format='json').status_code
                     for _ in range(5)]
        self.assertEqual(codes, [401, 401, 401, 429, 429])

    def test_other_endpoints_are_not_affected_by_the_auth_limit(self):
        with patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'auth': '1/min'}):
            codes = {self.client.get(reverse('product-list')).status_code for _ in range(4)}
        self.assertEqual(codes, {200})


class PasswordResetLinkTests(APITestCase):
    @override_settings(SITE_URL='https://shop.example.com')
    def test_reset_link_points_at_the_configured_site(self):
        User.objects.create_user(
            username='asha', email='asha@example.com', password='Pass12345!')
        response = self.client.post(
            reverse('reset-password'), {'email': 'asha@example.com'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(
            'https://shop.example.com/api/users/reset-password-confirm/?uid=',
            mail.outbox[0].body)