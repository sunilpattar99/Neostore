from django.urls import path
from .views import (
    CartView, CartItemListView, CartItemDetailView,
    CheckoutView, CheckoutDetailView,
)

urlpatterns = [
    path('', CartView.as_view(), name='cart-detail'),
    path('items/', CartItemListView.as_view(), name='cart-items'),
    path('items/<int:product_id>/', CartItemDetailView.as_view(), name='cart-item-detail'),
    path('checkout/', CheckoutView.as_view(), name='checkout-create'),
    path('checkout/<int:pk>/', CheckoutDetailView.as_view(), name='checkout-detail'),
]