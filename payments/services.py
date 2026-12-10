import logging
import secrets
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from orders.exceptions import InvalidOrderState
from orders.models import Order
from orders.notifications import send_order_confirmation
from orders.services import transition

from .gateways import get_gateway
from .models import Payment, WebhookEvent

logger = logging.getLogger(__name__)


class WebhookRejected(Exception):
    """The event must be refused (HTTP 400) and NOT recorded, so a corrected retry works."""


def _new_receipt_number():
    return f"NSR-{timezone.now():%y%m%d}-{secrets.token_hex(3).upper()}"


# ---------- start a payment ----------
def initiate_payment(user, order_number, method):
    with transaction.atomic():
        # Lock the order so two simultaneous clicks can't create two open payments
        order = (
            Order.objects.select_for_update()
            .filter(order_number=order_number, user=user).first()
        )
        if order is None:
            raise NotFound('Order not found.')
        if order.status != Order.Status.PENDING_PAYMENT:
            raise InvalidOrderState('This order is not awaiting payment.')
        if order.payment_deadline < timezone.now():
            raise InvalidOrderState('The payment window for this order has expired.')

        open_payment = order.payments.filter(status=Payment.Status.CREATED).first()
        if open_payment:
            return open_payment

        gateway = get_gateway()
        session = gateway.create_payment(
            amount=order.total_amount, currency='INR',
            order_number=order.order_number, method=method,
        )
        return Payment.objects.create(
            order=order, method=method, provider=gateway.name,
            provider_reference=session.reference, amount=order.total_amount,
        )


# ---------- gateway webhook ----------
def process_gateway_event(event):
    """
    Returns 'processed', 'duplicate' or 'ignored'. Raises WebhookRejected for bad data.
    Recording the event and changing the order happen in ONE transaction, so if
    anything fails the event is not marked as seen and the gateway's retry works.
    """
    with transaction.atomic():
        _, created = WebhookEvent.objects.get_or_create(
            event_id=event['event_id'],
            defaults={'event_type': event['type'], 'payload': event},
        )
        if not created:
            return 'duplicate'

        payment = (
            Payment.objects.select_for_update()
            .filter(provider_reference=event['reference']).first()
        )
        if payment is None:
            return 'ignored'

        if event['type'] == 'payment.succeeded':
            return _handle_success(payment, event)
        if event['type'] == 'payment.failed':
            return _handle_failure(payment, event)
        return 'ignored'


def _handle_success(payment, event):
    if payment.status != Payment.Status.CREATED:
        return 'ignored'

    try:
        reported_amount = Decimal(str(event.get('amount')))
    except InvalidOperation:
        raise WebhookRejected('Invalid amount.')
    if (reported_amount != payment.amount
            or event.get('currency', payment.currency) != payment.currency):
        logger.error("Payment %s: webhook amount/currency mismatch", payment.provider_reference)
        raise WebhookRejected('Amount or currency mismatch.')

    order = Order.objects.select_for_update().get(pk=payment.order_id)
    payment.completed_at = timezone.now()

    if order.status == Order.Status.PENDING_PAYMENT:
        payment.status = Payment.Status.SUCCESS
        payment.receipt_number = _new_receipt_number()
        payment.save(update_fields=['status', 'receipt_number', 'completed_at'])
        transition(order, Order.Status.PAID, note=f"Payment {payment.provider_reference} received")

        order_id = order.pk
        transaction.on_commit(lambda: send_order_confirmation(order_id))
        return 'processed'

    # The order expired or was cancelled while the customer was paying
    payment.status = Payment.Status.REFUND_REQUIRED
    payment.failure_reason = f"Payment arrived while the order was {order.status}; refund needed."
    payment.save(update_fields=['status', 'failure_reason', 'completed_at'])
    logger.warning("Payment %s needs a refund (order %s is %s)",
                   payment.provider_reference, order.order_number, order.status)
    return 'processed'


def _handle_failure(payment, event):
    if payment.status != Payment.Status.CREATED:
        return 'ignored'
    payment.status = Payment.Status.FAILED
    payment.failure_reason = str(event.get('failure_reason', 'Payment failed'))[:255]
    payment.completed_at = timezone.now()
    payment.save(update_fields=['status', 'failure_reason', 'completed_at'])
    return 'processed'    # the order stays open so the customer can retry