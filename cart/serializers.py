from decimal import Decimal

from rest_framework import serializers

from .models import CartItem, Cart, CheckoutDraft
from django.core.validators import RegexValidator



class CartItemSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(read_only=True)
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_slug = serializers.CharField(source='product.slug', read_only=True)
    unit_price = serializers.DecimalField(
        source='product.price', max_digits=10, decimal_places=2, read_only=True,
    )
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            'product_id', 'product_name', 'product_slug',
            'unit_price', 'quantity', 'line_total', 'in_stock',
        ]

    def get_in_stock(self, obj):
        # False means the stock dropped below what's in the cart
        return obj.product.stock >= obj.quantity


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total_items = serializers.SerializerMethodField()
    subtotal = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ['id', 'items', 'total_items', 'subtotal', 'updated_at']

    def get_total_items(self, obj):
        return sum(item.quantity for item in obj.items.all())

    def get_subtotal(self, obj):
        total = sum((item.line_total for item in obj.items.all()), Decimal('0.00'))
        return f"{total:.2f}"


class AddToCartSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, default=1)


class UpdateQuantitySerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)

class CheckoutInputSerializer(serializers.Serializer):
    shipping_name = serializers.CharField(max_length=100)
    shipping_phone = serializers.CharField(
        max_length=15,
        validators=[RegexValidator(r'^\d{10}$', 'Enter a 10-digit phone number.')],
    )
    shipping_address = serializers.CharField()
    city = serializers.CharField(max_length=60)
    postal_code = serializers.CharField(
        max_length=10,
        validators=[RegexValidator(r'^\d{6}$', 'Enter a valid 6-digit PIN code.')],
    )


class CheckoutDraftSerializer(serializers.ModelSerializer):
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = CheckoutDraft
        fields = [
            'id', 'shipping_name', 'shipping_phone', 'shipping_address',
            'city', 'postal_code', 'items_snapshot', 'total_amount',
            'status', 'is_expired', 'created_at', 'expires_at',
        ]
        read_only_fields = fields