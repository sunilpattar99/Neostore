from django.contrib.postgres.search import SearchVector
from django.db import connection


def search_supported():
    return connection.vendor == 'postgresql'


def product_search_vector():
    """Name matches (weight A) count more than description matches (weight B)."""
    return (
        SearchVector('name', weight='A', config='english')
        + SearchVector('description', weight='B', config='english')
    )


def rebuild_search_vectors():
    from .models import Product
    return Product.objects.update(search_vector=product_search_vector())