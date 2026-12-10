import hashlib
import hmac
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class GatewaySession:
    reference: str
    redirect_url: str = ''


class PaymentGateway(ABC):
    """Anything that can start a payment. Add a new provider by subclassing this."""
    name = ''

    @abstractmethod
    def create_payment(self, *, amount, currency, order_number, method) -> GatewaySession:
        ...


class MockGateway(PaymentGateway):
    """Offline stand-in for a real provider; confirmation arrives as a signed webhook."""
    name = 'mock'

    def create_payment(self, *, amount, currency, order_number, method):
        return GatewaySession(reference=f"mock_pay_{secrets.token_hex(8)}")


GATEWAYS = {'mock': MockGateway}


def get_gateway():
    key = getattr(settings, 'PAYMENT_GATEWAY', 'mock')
    try:
        return GATEWAYS[key]()
    except KeyError:
        raise ImproperlyConfigured(f"Unknown PAYMENT_GATEWAY '{key}'.")


# ---------- webhook signatures (HMAC-SHA256 over the raw request body) ----------
def sign_payload(body: bytes, secret=None) -> str:
    secret = secret or settings.PAYMENT_WEBHOOK_SECRET
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature, secret=None) -> bool:
    expected = sign_payload(body, secret)
    # compare_digest runs in constant time, so response timing can't leak the signature
    return hmac.compare_digest(expected.encode(), (signature or '').encode())