from django.contrib import admin

# Register your models here.
from .models import Payment, WebhookEvent


class ReadOnlyAdmin(admin.ModelAdmin):
    """Money records are written by code paths, never edited by hand."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ['provider_reference', 'order', 'method', 'amount', 'status', 'created_at']
    list_filter = ['status', 'method']
    search_fields = ['provider_reference', 'order__order_number', 'receipt_number']


@admin.register(WebhookEvent)
class WebhookEventAdmin(ReadOnlyAdmin):
    list_display = ['event_id', 'event_type', 'received_at']