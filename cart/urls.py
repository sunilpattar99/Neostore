from django.urls import path
from .views import CartView, CartItemListView, CartItemDetailView

urlpatterns = [
    path('', CartView.as_view(), name='cart-detail'),
    path('items/', CartItemListView.as_view(), name='cart-items'),
    path('items/<int:product_id>/', CartItemDetailView.as_view(), name='cart-item-detail'),
]