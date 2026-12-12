import json
import secrets
import urllib.error
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from payments.gateways import sign_payload
from payments.models import Payment


class Command(BaseCommand):
    help = "Dev tool: send a signed gateway webhook for a payment (runserver must be running)."

    def add_arguments(self, parser):
        parser.add_argument('reference', help="provider_reference, e.g. mock_pay_ab12...")
        parser.add_argument('--outcome', choices=['success', 'failure'], default='success')
        parser.add_argument('--url', default='http://127.0.0.1:8000/api/payments/webhook/')
        parser.add_argument('--event-id', default=None, help="reuse an id to test duplicates")
        parser.add_argument('--amount', default=None, help="override amount to test tampering")

    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.PAYMENT_GATEWAY == 'mock'):
            raise CommandError("Refusing to run: only for DEBUG or the mock gateway.")

        payment = Payment.objects.filter(provider_reference=options['reference']).first()
        if payment is None:
            raise CommandError("No payment with that reference.")

        success = options['outcome'] == 'success'
        event = {
            'event_id': options['event_id'] or f"evt_{secrets.token_hex(8)}",
            'type': 'payment.succeeded' if success else 'payment.failed',
            'reference': payment.provider_reference,
            'amount': options['amount'] or str(payment.amount),
            'currency': payment.currency,
        }
        if not success:
            event['failure_reason'] = 'Card declined by issuer (simulated)'

        body = json.dumps(event).encode()
        request = urllib.request.Request(
            options['url'], data=body, method='POST',
            headers={'Content-Type': 'application/json',
                     'X-NeoStore-Signature': sign_payload(body)},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                self.stdout.write(self.style.SUCCESS(f"{response.status} {response.read().decode()}"))
        except urllib.error.HTTPError as exc:
            self.stdout.write(self.style.ERROR(f"{exc.code} {exc.read().decode()}"))
        except urllib.error.URLError as exc:
            raise CommandError(f"Could not reach {options['url']}: {exc.reason}")