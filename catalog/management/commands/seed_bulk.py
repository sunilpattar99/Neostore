import random
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from catalog.models import Category, Product
from catalog.search import rebuild_search_vectors, search_supported

ADJECTIVES = ['Wireless', 'Portable', 'Compact', 'Premium', 'Cotton', 'Steel', 'Smart', 'Classic',
              'Ergonomic', 'Waterproof', 'Foldable', 'Rechargeable', 'Vintage', 'Modern', 'Eco',
              'Rugged', 'Slim', 'Ultra', 'Mini', 'Deluxe']
NOUNS = ['Headphones', 'Bottle', 'Keyboard', 'Backpack', 'Lamp', 'Speaker', 'Charger', 'Notebook',
         'Jacket', 'Mug', 'Watch', 'Camera', 'Router', 'Blender', 'Kettle', 'Wallet', 'Sneakers',
         'Tripod', 'Monitor', 'Printer', 'Drone', 'Helmet', 'Tent', 'Mixer', 'Scanner',
         'Projector', 'Toaster', 'Fan', 'Heater', 'Cable']
SYLLABLES = ['ka', 'lu', 'mi', 'ro', 'ta', 'ne', 'sa', 'vi', 'do', 'pe']
FILLER = [a + b + c for a in SYLLABLES for b in SYLLABLES for c in SYLLABLES[:5]]   # 500 words


class Command(BaseCommand):
    help = "Generate synthetic products (slugs start with 'bulk-') to benchmark search."

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=50000)
        parser.add_argument('--clear', action='store_true', help="delete earlier bulk data first")

    def handle(self, *args, **options):
        bulk = Product.objects.filter(slug__startswith='bulk-')
        if options['clear']:
            bulk.delete()
        elif bulk.exists():
            raise CommandError("Bulk data already exists. Re-run with --clear to replace it.")

        rng = random.Random(7)          # deterministic, so benchmark runs are comparable
        category, _ = Category.objects.get_or_create(name='Bulk Test Data')
        batch, total = [], options['count']

        for i in range(total):
            adjective, noun = rng.choice(ADJECTIVES), rng.choice(NOUNS)
            batch.append(Product(
                name=f"{adjective} {noun} {i}",
                slug=f"bulk-{i}",
                description=(f"{adjective.lower()} {noun.lower()} for everyday use. "
                             + ' '.join(rng.choices(FILLER, k=10))),
                price=Decimal(rng.randint(99, 49999)),
                stock=rng.choice([0, 5, 20, 100]),
                category=category,
            ))
            if len(batch) == 2000:
                Product.objects.bulk_create(batch)
                batch = []
        if batch:
            Product.objects.bulk_create(batch)

        if search_supported():
            rebuild_search_vectors()        # bulk_create bypasses save(), so fill vectors here
            with connection.cursor() as cursor:
                cursor.execute('ANALYZE catalog_product')   # fresh stats so the planner picks the index

        self.stdout.write(self.style.SUCCESS(f"Created {total} products."))