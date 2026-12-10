from rest_framework import serializers

from .models import Order, OrderItem, OrderStatusHistory


class OrderItemSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = OrderItem
        fields = ['product_id', 'product_name', 'unit_price', 'quantity', 'line_total']


class OrderListSerializer(serializers.ModelSerializer):
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = ['order_number', 'status', 'total_amount', 'item_count',
                  'created_at', 'payment_deadline']

    def get_item_count(self, obj):
        return sum(item.quantity for item in obj.items.all())


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            'order_number', 'status', 'total_amount', 'items',
            'shipping_name', 'shipping_phone', 'shipping_address', 'city', 'postal_code',
            'carrier', 'tracking_number',
            'created_at', 'payment_deadline', 'paid_at', 'shipped_at',
            'delivered_at', 'cancelled_at',
        ]


class OrderStatusHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStatusHistory
        fields = ['from_status', 'to_status', 'note', 'created_at']


class OrderTrackingSerializer(serializers.ModelSerializer):
    timeline = OrderStatusHistorySerializer(source='history', many=True, read_only=True)

    class Meta:
        model = Order
        fields = ['order_number', 'status', 'carrier', 'tracking_number', 'timeline']


class CreateOrderSerializer(serializers.Serializer):
    checkout_id = serializers.IntegerField(min_value=1)


class OrderStatusUpdateSerializer(serializers.Serializer):
    # Admins drive fulfilment only. PAID comes from payments, CANCELLED from cancel/expiry.
    status = serializers.ChoiceField(choices=['PROCESSING', 'SHIPPED', 'DELIVERED'])
    note = serializers.CharField(max_length=255, allow_blank=True, default='')
    carrier = serializers.CharField(max_length=60, allow_blank=True, default='')
    tracking_number = serializers.CharField(max_length=60, allow_blank=True, default='')

    def validate(self, attrs):
        if attrs['status'] == 'SHIPPED' and not attrs['tracking_number']:
            raise serializers.ValidationError(
                {'tracking_number': 'Required when marking an order as shipped.'}
            )
        return attrs