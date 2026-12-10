from django.contrib import admin

# Register your models here.
from .models import Order, OrderItem, OrderStatusHistory


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ['product', 'product_name', 'unit_price', 'quantity', 'line_total']

    def has_add_permission(self, request, obj=None):
        return False


class OrderStatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    can_delete = False
    readonly_fields = ['from_status', 'to_status', 'note', 'changed_by', 'created_at']

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['order_number', 'user', 'status', 'total_amount', 'created_at']
    list_filter = ['status']
    search_fields = ['order_number', 'user__email']
    readonly_fields = [
        'order_number', 'user', 'checkout', 'status', 'total_amount',
        'payment_deadline', 'paid_at', 'shipped_at', 'delivered_at',
        'cancelled_at', 'created_at', 'updated_at',
    ]
    inlines = [OrderItemInline, OrderStatusHistoryInline]