from django.shortcuts import render

# Create your views here.
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, filters
from rest_framework.decorators import action

from .filters import ProductFilter
from .models import Category, Product
from .permissions import IsAdminOrReadOnly
from .serializers import CategorySerializer, ProductSerializer

from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.response import Response

from .filters import ProductFilter, ProductSearchFilter

class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]
    lookup_field = 'slug'

    @action(detail=True, methods=['get'])
    def products(self, request, slug=None):
        """GET /api/catalog/categories/<slug>/products/ - browse by category."""
        category = self.get_object()
        queryset = (
            Product.objects.filter(category=category, is_active=True)
            .select_related('category')
        )
        page = self.paginate_queryset(queryset)
        serializer = ProductSerializer(page, many=True, context={'request': request})
        return self.get_paginated_response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"detail": "Cannot delete a category that still has products. "
                           "Move or delete its products first."},
                status=status.HTTP_409_CONFLICT,
            )


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [IsAdminOrReadOnly]
    lookup_field = 'slug'

    filter_backends = [DjangoFilterBackend, ProductSearchFilter, filters.OrderingFilter]
    filterset_class = ProductFilter
    search_fields = ['name', 'description', 'category__name']
    ordering_fields = ['price', 'created_at', 'name']

    def get_queryset(self):
        queryset = Product.objects.select_related('category')
        # Customers only see active products; staff see everything
        if not self.request.user.is_staff:
            queryset = queryset.filter(is_active=True)
        return queryset