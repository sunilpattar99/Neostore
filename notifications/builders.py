from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.utils import timezone

from orders.models import Order

User = get_user_model()


@dataclass(frozen=True)
class Draft:
    user: object
    entity_id: int
    subject: str
    body: str


def _load_order(data):
    return (
        Order.objects.select_related('user').prefetch_related('items')
        .filter(pk=data.get('order_id')).first()
    )


def _item_lines(order):
    return "\n".join(
        f"  {item.quantity} x {item.product_name} @ {item.unit_price} = {item.line_total}"
        for item in order.items.all()
    )


def welcome(data):
    user = User.objects.filter(pk=data.get('user_id')).first()
    if user is None:
        return None
    return Draft(
        user, user.pk, "Welcome to NeoStore",
        f"Hi {user.username},\n\nYour NeoStore account is ready. "
        f"Browse the catalog and place your first order whenever you like.\n",
    )


def order_placed(data):
    order = _load_order(data)
    if order is None:
        return None
    deadline = timezone.localtime(order.payment_deadline)
    return Draft(
        order.user, order.pk, f"NeoStore order {order.order_number} received",
        f"Hi {order.shipping_name},\n\nWe have reserved your items:\n{_item_lines(order)}\n\n"
        f"Total: INR {order.total_amount}\n"
        f"Please complete payment before {deadline:%d %b %Y, %H:%M %Z}, "
        f"or the order will be cancelled and the items released.\n",
    )


def order_paid(data):
    order = _load_order(data)
    if order is None:
        return None
    return Draft(
        order.user, order.pk, f"NeoStore order {order.order_number} confirmed",
        f"Hi {order.shipping_name},\n\nThanks for your order. We received your payment.\n\n"
        f"Order number: {order.order_number}\n{_item_lines(order)}\n\n"
        f"Total: INR {order.total_amount}\n"
        f"Delivering to: {order.shipping_address}, {order.city} {order.postal_code}\n",
    )


def order_shipped(data):
    order = _load_order(data)
    if order is None:
        return None
    return Draft(
        order.user, order.pk, f"Your NeoStore order {order.order_number} has shipped",
        f"Hi {order.shipping_name},\n\nYour order is on its way.\n"
        f"Carrier: {order.carrier or 'n/a'}\nTracking number: {order.tracking_number}\n",
    )


def order_delivered(data):
    order = _load_order(data)
    if order is None:
        return None
    return Draft(
        order.user, order.pk, f"Your NeoStore order {order.order_number} was delivered",
        f"Hi {order.shipping_name},\n\nYour order has been delivered. Thank you for shopping with NeoStore.\n",
    )


def order_cancelled(data):
    order = _load_order(data)
    if order is None:
        return None
    entry = order.history.filter(to_status=Order.Status.CANCELLED).last()
    reason = entry.note if entry and entry.note else 'No reason recorded'
    return Draft(
        order.user, order.pk, f"NeoStore order {order.order_number} was cancelled",
        f"Hi {order.shipping_name},\n\nYour order {order.order_number} was cancelled.\n"
        f"Reason: {reason}\nThe reserved items have been returned to stock.\n",
    )


# order.processing is published too (Kafka consumers may want it) but sends no email.
BUILDERS = {
    'user.registered': welcome,
    'order.placed': order_placed,
    'order.paid': order_paid,
    'order.shipped': order_shipped,
    'order.delivered': order_delivered,
    'order.cancelled': order_cancelled,
}