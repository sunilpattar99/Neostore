from django.shortcuts import render

# Create your views here.
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import CheckoutDraft
from .serializers import (
    AddToCartSerializer, UpdateQuantitySerializer,
    CheckoutInputSerializer, CheckoutDraftSerializer,
)


class CartView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(services.get_cart_payload(request.user))

    def delete(self, request):
        services.clear_cart(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CartItemListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = AddToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = services.add_item(request.user, **serializer.validated_data)
        return Response(payload, status=status.HTTP_201_CREATED)


class CartItemDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, product_id):
        serializer = UpdateQuantitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = services.update_item(
            request.user, product_id, serializer.validated_data['quantity'],
        )
        return Response(payload)

    def delete(self, request, product_id):
        return Response(services.remove_item(request.user, product_id))

class CheckoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CheckoutInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        draft = services.create_checkout_draft(request.user, serializer.validated_data)
        return Response(CheckoutDraftSerializer(draft).data, status=status.HTTP_201_CREATED)


class CheckoutDetailView(generics.RetrieveAPIView):
    serializer_class = CheckoutDraftSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # Users can only ever see their own drafts
        return CheckoutDraft.objects.filter(user=self.request.user)