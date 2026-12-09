import json

from django.core.cache import cache
from django.db import transaction
from django.db.models import Prefetch
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.renderers import JSONRenderer

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from catalog.models import Product

from .exceptions import InsufficientStock
from .models import Cart, CartItem, CheckoutDraft
from .serializers import CartSerializer

CART_CACHE_TTL = 60 * 10      # 10 minutes
MAX_QTY_PER_ITEM = 10


# ---------- cache helpers ----------
def _cache_key(user_id):
    return f"cart:v1:{user_id}"


def invalidate_cart_cache(user_id):
    cache.delete(_cache_key(user_id))


# ---------- reads ----------
def get_or_create_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


def _fetch_cart(user):
    """Cart + items + products in 2 queries (no N+1)."""
    queryset = Cart.objects.prefetch_related(
        Prefetch('items', queryset=CartItem.objects.select_related('product').order_by('added_at'))
    )
    cart = queryset.filter(user=user).first()
    if cart is None:
        Cart.objects.get_or_create(user=user)
        cart = queryset.get(user=user)
    return cart


def _build_cart_payload(user):
    cart = _fetch_cart(user)
    # Round-trip through JSON so we cache plain dicts/lists/strings only
    return json.loads(JSONRenderer().render(CartSerializer(cart).data))


def get_cart_payload(user, use_cache=True):
    """Cache-aside read: try Redis first, fall back to the DB and repopulate."""
    if use_cache:
        cached = cache.get(_cache_key(user.pk))
        if cached is not None:
            return cached

    payload = _build_cart_payload(user)
    if use_cache:
        cache.set(_cache_key(user.pk), payload, CART_CACHE_TTL)
    return payload


# ---------- validation helpers ----------
def _get_purchasable_product(product_id):
    try:
        return Product.objects.get(pk=product_id, is_active=True)
    except Product.DoesNotExist:
        raise NotFound("Product not found or no longer available.")


def _ensure_quantity_allowed(product, quantity):
    if quantity > MAX_QTY_PER_ITEM:
        raise ValidationError(
            {'quantity': f"You can buy at most {MAX_QTY_PER_ITEM} units of one product."}
        )
    if quantity > product.stock:
        raise InsufficientStock(f"Only {product.stock} unit(s) of '{product.name}' in stock.")


# ---------- writes ----------
# Pattern: do the DB work inside atomic(), invalidate the cache AFTER it commits.
def add_item(user, product_id, quantity):
    with transaction.atomic():
        product = _get_purchasable_product(product_id)
        cart = get_or_create_cart(user)

        item = CartItem.objects.select_for_update().filter(cart=cart, product=product).first()
        new_quantity = (item.quantity if item else 0) + quantity
        _ensure_quantity_allowed(product, new_quantity)

        if item:
            item.quantity = new_quantity
            item.save(update_fields=['quantity'])
        else:
            CartItem.objects.create(cart=cart, product=product, quantity=new_quantity)
        cart.save(update_fields=['updated_at'])

    invalidate_cart_cache(user.pk)
    return get_cart_payload(user)


def update_item(user, product_id, quantity):
    with transaction.atomic():
        item = CartItem.objects.select_for_update().filter(
            cart__user=user, product_id=product_id,
        ).first()
        if item is None:
            raise NotFound("That product is not in your cart.")

        _ensure_quantity_allowed(item.product, quantity)
        item.quantity = quantity
        item.save(update_fields=['quantity'])
        item.cart.save(update_fields=['updated_at'])

    invalidate_cart_cache(user.pk)
    return get_cart_payload(user)


def remove_item(user, product_id):
    with transaction.atomic():
        deleted, _ = CartItem.objects.filter(cart__user=user, product_id=product_id).delete()
        if not deleted:
            raise NotFound("That product is not in your cart.")

    invalidate_cart_cache(user.pk)
    return get_cart_payload(user)


def clear_cart(user):
    with transaction.atomic():
        CartItem.objects.filter(cart__user=user).delete()

    invalidate_cart_cache(user.pk)

# ---------- checkout ----------
CHECKOUT_TTL_MINUTES = 30


def create_checkout_draft(user, shipping):
    """
    Validate the cart against *fresh* DB data (never the cache), snapshot the
    prices, and expire any earlier draft. Stock is NOT deducted here.
    """
    with transaction.atomic():
        cart = get_or_create_cart(user)
        items = list(
            CartItem.objects.filter(cart=cart).select_related('product').order_by('added_at')
        )
        if not items:
            raise ValidationError({'cart': 'Your cart is empty.'})

        snapshot, total = [], Decimal('0.00')
        for item in items:
            product = item.product
            if not product.is_active:
                raise ValidationError(
                    {'cart': f"'{product.name}' is no longer available. Remove it to continue."}
                )
            if item.quantity > product.stock:
                raise InsufficientStock(
                    f"Only {product.stock} unit(s) of '{product.name}' in stock."
                )
            line_total = product.price * item.quantity
            total += line_total
            snapshot.append({
                'product_id': product.pk,
                'name': product.name,
                'unit_price': str(product.price),
                'quantity': item.quantity,
                'line_total': str(line_total),
            })

        CheckoutDraft.objects.filter(
            user=user, status=CheckoutDraft.Status.DRAFT,
        ).update(status=CheckoutDraft.Status.EXPIRED)

        return CheckoutDraft.objects.create(
            user=user,
            items_snapshot=snapshot,
            total_amount=total,
            expires_at=timezone.now() + timedelta(minutes=CHECKOUT_TTL_MINUTES),
            **shipping,
        )