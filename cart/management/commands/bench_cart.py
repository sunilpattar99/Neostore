import statistics
import time

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError

from cart import services
from catalog.models import Product


class Command(BaseCommand):
    help = "Benchmark cart reads with and without caching."

    def add_arguments(self, parser):
        parser.add_argument('--runs', type=int, default=300)
        parser.add_argument('--items', type=int, default=8)

    def handle(self, *args, **options):
        runs, item_count = options['runs'], options['items']
        User = get_user_model()

        user = User.objects.filter(email='bench@neostore.com').first() or \
            User.objects.create_user(username='bench_user', email='bench@neostore.com', password=None)

        products = list(Product.objects.filter(is_active=True, stock__gte=5)[:item_count])
        if not products:
            raise CommandError("No products found. Run `python manage.py seed_catalog` first.")

        services.clear_cart(user)
        for product in products:
            services.add_item(user, product.pk, 2)

        def measure(use_cache):
            services.invalidate_cart_cache(user.pk)
            samples = []
            for _ in range(runs):
                start = time.perf_counter()
                services.get_cart_payload(user, use_cache=use_cache)
                samples.append((time.perf_counter() - start) * 1000)
            return sorted(samples)

        backend = cache.__class__.__module__
        self.stdout.write(f"Cache backend: {backend} | {len(products)} items | {runs} runs\n")
        self.stdout.write(f"{'mode':<12}{'mean ms':>10}{'median ms':>12}{'p95 ms':>10}")

        results = {}
        for label, use_cache in (('no cache', False), ('cached', True)):
            s = measure(use_cache)
            results[label] = statistics.mean(s)
            self.stdout.write(
                f"{label:<12}{statistics.mean(s):>10.3f}{statistics.median(s):>12.3f}"
                f"{s[int(0.95 * len(s)) - 1]:>10.3f}"
            )

        improvement = (1 - results['cached'] / results['no cache']) * 100
        self.stdout.write(self.style.SUCCESS(f"\nMean latency reduced by {improvement:.1f}%"))
        services.clear_cart(user)