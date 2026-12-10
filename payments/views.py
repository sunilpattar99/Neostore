from django.shortcuts import render

# Create your views here.
import json

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .gateways import verify_signature
from .models import Payment
from .serializers import (
    InitiatePaymentSerializer, PaymentReceiptSerializer, PaymentSerializer,
)


class PaymentCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = InitiatePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = services.initiate_payment(request.user, **serializer.validated_data)
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class PaymentDetailView(generics.RetrieveAPIView):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Payment.objects.filter(order__user=self.request.user).select_related('order')


class PaymentReceiptView(generics.RetrieveAPIView):
    serializer_class = PaymentReceiptSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # Only successful payments have a receipt; anything else is a 404
        return (
            Payment.objects
            .filter(order__user=self.request.user, status=Payment.Status.SUCCESS)
            .select_related('order__user').prefetch_related('order__items')
        )


class GatewayWebhookView(APIView):
    """Called by the payment provider, not by browsers: no JWT, trust comes from the signature."""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        raw_body = request.body                    # the signature covers the raw bytes
        signature = request.headers.get('X-NeoStore-Signature', '')
        if not verify_signature(raw_body, signature):
            return Response({'detail': 'Invalid signature.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            event = json.loads(raw_body)
        except ValueError:
            event = None
        if not isinstance(event, dict) or not {'event_id', 'type', 'reference'} <= event.keys():
            return Response({'detail': 'Malformed event.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            result = services.process_gateway_event(event)
        except services.WebhookRejected as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'status': result})