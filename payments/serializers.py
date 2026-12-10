from rest_framework import serializers

from .models import Payment


class InitiatePaymentSerializer(serializers.Serializer):
    order_number = serializers.CharField(max_length=24)
    method = serializers.ChoiceField(choices=Payment.Method.choices)


class PaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_number', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id', 'order_number', 'method', 'provider', 'provider_reference',
            'amount', 'currency', 'status', 'failure_reason',
            'receipt_number', 'created_at', 'completed_at',
        ]
        read_only_fields = fields


class PaymentReceiptSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_number')
    customer_email = serializers.CharField(source='order.user.email')
    items = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ['receipt_number', 'order_number', 'customer_email', 'method',
                  'amount', 'currency', 'completed_at', 'items']

    def get_items(self, obj):
        return [
            {
                'name': item.product_name,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
                'line_total': str(item.line_total),
            }
            for item in obj.order.items.all()
        ]