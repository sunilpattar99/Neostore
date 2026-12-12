import django_filters
from .models import Product
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F
from rest_framework import filters as drf_filters

from .search import search_supported


class ProductFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(field_name='category__slug')
    min_price = django_filters.NumberFilter(field_name='price', lookup_expr='gte')
    max_price = django_filters.NumberFilter(field_name='price', lookup_expr='lte')
    in_stock = django_filters.BooleanFilter(method='filter_in_stock')

    class Meta:
        model = Product
        fields = ['category', 'min_price', 'max_price', 'in_stock']

    def filter_in_stock(self, queryset, name, value):
        return queryset.filter(stock__gt=0) if value else queryset.filter(stock=0)

class ProductSearchFilter(drf_filters.SearchFilter):
    """
    PostgreSQL: ranked full-text search (stemming, GIN index, "quoted phrases", -exclusions).
    """

    def filter_queryset(self, request, queryset, view):
        terms = request.query_params.get(self.search_param, '').strip()
        if not terms or not search_supported():
            return super().filter_queryset(request, queryset, view)

        query = SearchQuery(terms, config='english', search_type='websearch')
        return (
            queryset.filter(search_vector=query)
            .annotate(rank=SearchRank(F('search_vector'), query))
            .order_by('-rank', '-created_at', '-pk')
        )