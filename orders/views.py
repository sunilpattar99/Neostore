from django.shortcuts import render

# Create your views here.
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Order
from .serializers import (
    CreateOrderSerializer, OrderListSerializer, OrderSerializer,
    OrderStatusUpdateSerializer, OrderTrackingSerializer,
)


def _visible_orders(user):
    """Customers see their own orders; staff can open any order by number."""
    queryset = Order.objects.all()
    return queryset if user.is_staff else queryset.filter(user=user)


class OrderListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status']

    def get_queryset(self):
        # The list is always "my orders", even for staff
        return Order.objects.filter(user=self.request.user).prefetch_related('items')

    def get_serializer_class(self):
        return CreateOrderSerializer if self.request.method == 'POST' else OrderListSerializer

    def create(self, request, *args, **kwargs):
        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order, created = services.create_order_from_checkout(
            request.user, serializer.validated_data['checkout_id'],
        )
        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class OrderDetailView(generics.RetrieveAPIView):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = 'order_number'

    def get_queryset(self):
        return _visible_orders(self.request.user).prefetch_related('items')


class OrderTrackingView(generics.RetrieveAPIView):
    serializer_class = OrderTrackingSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = 'order_number'

    def get_queryset(self):
        return _visible_orders(self.request.user).prefetch_related('history')


class OrderCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_number):
        order = services.cancel_order(request.user, order_number)
        return Response(OrderSerializer(order).data)


class OrderStatusUpdateView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, order_number):
        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = services.update_fulfilment_status(
            order_number, data['status'], changed_by=request.user,
            note=data['note'], carrier=data['carrier'],
            tracking_number=data['tracking_number'],
        )
        return Response(OrderSerializer(order).data)