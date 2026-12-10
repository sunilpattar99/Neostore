from django.urls import path
from .views import (
    PaymentCreateView, PaymentDetailView, PaymentReceiptView, GatewayWebhookView,
)

urlpatterns = [
    path('', PaymentCreateView.as_view(), name='payment-create'),
    path('webhook/', GatewayWebhookView.as_view(), name='payment-webhook'),
    path('<int:pk>/', PaymentDetailView.as_view(), name='payment-detail'),
    path('<int:pk>/receipt/', PaymentReceiptView.as_view(), name='payment-receipt'),
]