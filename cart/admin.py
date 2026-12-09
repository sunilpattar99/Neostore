from django.contrib import admin

# Register your models here.
from .models import Cart, CartItem, CheckoutDraft


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    raw_id_fields = ['product']


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ['user', 'item_count', 'updated_at']
    inlines = [CartItemInline]

    @admin.display(description='Items')
    def item_count(self, obj):
        return obj.items.count()


@admin.register(CheckoutDraft)
class CheckoutDraftAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'total_amount', 'status', 'created_at', 'expires_at']
    list_filter = ['status']
    readonly_fields = ['items_snapshot', 'total_amount', 'created_at']