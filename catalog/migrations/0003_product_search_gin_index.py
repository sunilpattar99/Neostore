from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import migrations

INDEX_NAME = 'catalog_product_search_gin'


def add_index_and_backfill(apps, schema_editor):
    # A GIN index only exists on PostgreSQL; on SQLite this migration does nothing
    if schema_editor.connection.vendor != 'postgresql':
        return
    Product = apps.get_model('catalog', 'Product')
    Product.objects.update(
        search_vector=SearchVector('name', weight='A', config='english')
        + SearchVector('description', weight='B', config='english')
    )
    schema_editor.add_index(Product, GinIndex(fields=['search_vector'], name=INDEX_NAME))


def drop_index(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    Product = apps.get_model('catalog', 'Product')
    schema_editor.remove_index(Product, GinIndex(fields=['search_vector'], name=INDEX_NAME))


class Migration(migrations.Migration):
    dependencies = [('catalog', '0002_product_search_vector')]
    operations = [migrations.RunPython(add_index_and_backfill, drop_index)]