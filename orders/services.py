import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from cart.exceptions import InsufficientStock
from cart.models import CartItem, CheckoutDraft
from cart.services import invalidate_cart_cache
from catalog.models import Product

from .exceptions import CheckoutExpired, InvalidOrderState
from .models import Order, OrderItem, OrderStatusHistory

from notifications.events import publish_on_commit

# ---------- state machine ----------
ALLOWED_TRANSITIONS = {
    'PENDING_PAYMENT': {'PAID', 'CANCELLED'},
    'PAID': {'PROCESSING'},
    'PROCESSING': {'SHIPPED'},
    'SHIPPED': {'DELIVERED'},
    'DELIVERED': set(),
    'CANCELLED': set(),
}
STATUS_TIMESTAMPS = {
    'PAID': 'paid_at',
    'SHIPPED': 'shipped_at',
    'DELIVERED': 'delivered_at',
    'CANCELLED': 'cancelled_at',
}


def transition(order, new_status, *, changed_by=None, note=''):
    """
    Move an order to a new status and log it. The caller must already hold a
    row lock on the order (select_for_update inside transaction.atomic).
    """
    new_status = getattr(new_status, 'value', new_status)
    if new_status not in ALLOWED_TRANSITIONS.get(order.status, set()):
        raise InvalidOrderState(f"Cannot move an order from {order.status} to {new_status}.")

    previous = order.status
    order.status = new_status
    fields = ['status', 'updated_at']
    timestamp_field = STATUS_TIMESTAMPS.get(new_status)
    if timestamp_field:
        setattr(order, timestamp_field, timezone.now())
        fields.append(timestamp_field)
    order.save(update_fields=fields)

    OrderStatusHistory.objects.create(
        order=order, from_status=previous, to_status=new_status,
        note=note, changed_by=changed_by,
    )
    publish_on_commit(f"order.{new_status.lower()}", order_id=order.pk)


# ---------- helpers ----------
def _payment_window_minutes():
    return getattr(settings, 'ORDER_PAYMENT_WINDOW_MINUTES', 30)


def _new_order_number():
    while True:
        candidate = f"NS-{timezone.now():%y%m%d}-{secrets.token_hex(3).upper()}"
        if not Order.objects.filter(order_number=candidate).exists():
            return candidate


def _restock(order):
    # F() makes the increment atomic in the database, so no lock is needed
    for item in order.items.all():
        if item.product_id:
            Product.objects.filter(pk=item.product_id).update(stock=F('stock') + item.quantity)


# ---------- create ----------
def create_order_from_checkout(user, checkout_id):
    """
    Turn a checkout draft into an order and reserve stock.
    Returns (order, created). Calling it again for the same draft is safe:
    it returns the existing order and does not deduct stock twice.
    """
    with transaction.atomic():
        draft = (
            CheckoutDraft.objects.select_for_update()
            .filter(pk=checkout_id, user=user).first()
        )
        if draft is None:
            raise NotFound('Checkout not found.')

        existing = Order.objects.filter(checkout=draft).first()
        if existing:
            return existing, False
        if draft.is_expired:
            raise CheckoutExpired()

        lines = draft.items_snapshot
        product_ids = sorted(line['product_id'] for line in lines)

        # Lock product rows in primary-key order so concurrent orders can't deadlock
        locked = {
            p.pk: p for p in
            Product.objects.select_for_update().filter(pk__in=product_ids).order_by('pk')
        }

        # Validate EVERYTHING before deducting anything
        for line in lines:
            product = locked.get(line['product_id'])
            if product is None or not product.is_active:
                raise ValidationError({'checkout': f"'{line['name']}' is no longer available."})
            if product.stock < line['quantity']:
                raise InsufficientStock(
                    f"Only {product.stock} unit(s) of '{product.name}' in stock."
                )

        for line in lines:
            product = locked[line['product_id']]
            product.stock -= line['quantity']
            product.save(update_fields=['stock', 'updated_at'])

        order = Order.objects.create(
            order_number=_new_order_number(),
            user=user,
            checkout=draft,
            shipping_name=draft.shipping_name,
            shipping_phone=draft.shipping_phone,
            shipping_address=draft.shipping_address,
            city=draft.city,
            postal_code=draft.postal_code,
            # The customer pays the price they were shown at checkout
            total_amount=draft.total_amount,
            payment_deadline=timezone.now() + timedelta(minutes=_payment_window_minutes()),
        )
        OrderItem.objects.bulk_create([
            OrderItem(
                order=order,
                product_id=line['product_id'],
                product_name=line['name'],
                unit_price=Decimal(line['unit_price']),
                quantity=line['quantity'],
                line_total=Decimal(line['line_total']),
            )
            for line in lines
        ])
        OrderStatusHistory.objects.create(
            order=order, from_status='', to_status=Order.Status.PENDING_PAYMENT,
            note='Order placed', changed_by=user,
        )

        draft.status = CheckoutDraft.Status.CONVERTED
        draft.save(update_fields=['status'])
        
        publish_on_commit('order.placed', order_id=order.pk)

        # Remove only what was ordered; anything added after checkout stays in the cart
        CartItem.objects.filter(cart__user=user, product_id__in=product_ids).delete()

    invalidate_cart_cache(user.pk)
    return order, True


# ---------- cancel / expire ----------
def cancel_order(user, order_number):
    with transaction.atomic():
        order = (
            Order.objects.select_for_update()
            .filter(order_number=order_number, user=user).first()
        )
        if order is None:
            raise NotFound('Order not found.')
        if order.status != Order.Status.PENDING_PAYMENT:
            raise InvalidOrderState('Only orders that are awaiting payment can be cancelled.')

        transition(order, Order.Status.CANCELLED, changed_by=user, note='Cancelled by customer')
        _restock(order)
    return order


def expire_unpaid_orders(now=None):
    """Cancel unpaid orders past their deadline and return their stock."""
    now = now or timezone.now()
    stale_ids = list(
        Order.objects.filter(
            status=Order.Status.PENDING_PAYMENT, payment_deadline__lt=now,
        ).values_list('pk', flat=True)
    )

    expired = 0
    for pk in stale_ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=pk)
            if order.status != Order.Status.PENDING_PAYMENT:
                continue    # it was paid while we were looping
            transition(order, Order.Status.CANCELLED, note='Payment window expired')
            _restock(order)
            expired += 1
    return expired


# ---------- admin fulfilment ----------
def update_fulfilment_status(order_number, new_status, *, changed_by,
                             note='', carrier='', tracking_number=''):
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(order_number=order_number).first()
        if order is None:
            raise NotFound('Order not found.')

        transition(order, new_status, changed_by=changed_by, note=note)

        extra = []
        if carrier:
            order.carrier = carrier
            extra.append('carrier')
        if tracking_number:
            order.tracking_number = tracking_number
            extra.append('tracking_number')
        if extra:
            order.save(update_fields=extra + ['updated_at'])
    return order