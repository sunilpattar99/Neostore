import statistics
import time

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import F, Q

from catalog.models import Product
from catalog.search import search_supported

TERMS = ['wireless', 'bottle', 'cotton', 'headphones', 'smart watch']


def icontains_qs(term):                       # what Day 2's search did
    return Product.objects.filter(is_active=True).filter(
        Q(name__icontains=term) | Q(description__icontains=term))


def fts_qs(term):                             # what the API does now on PostgreSQL
    query = SearchQuery(term, config='english', search_type='websearch')
    return (Product.objects.filter(is_active=True, search_vector=query)
            .annotate(rank=SearchRank(F('search_vector'), query))
            .order_by('-rank', '-created_at', '-pk'))


def measure(build_qs, runs):
    """Time what one API request does: the total count plus the first page of 10."""
    for term in TERMS:                         # warm-up, not measured
        build_qs(term).count()
    samples = []
    for i in range(runs):
        qs = build_qs(TERMS[i % len(TERMS)])
        start = time.perf_counter()
        qs.count()
        list(qs[:10])
        samples.append((time.perf_counter() - start) * 1000)
    return sorted(samples)


class Command(BaseCommand):
    help = "Benchmark product search: icontains vs full-text search without and with a GIN index."

    def add_arguments(self, parser):
        parser.add_argument('--runs', type=int, default=100)
        parser.add_argument('--explain', action='store_true', help="print the query plan")

    def handle(self, *args, **options):
        total = Product.objects.count()
        if total < 1000:
            raise CommandError("Too few rows to benchmark. Run: python manage.py seed_bulk --count 100000")

        runs = options['runs']
        self.stdout.write(f"{total} products | {runs} runs per mode | terms: {', '.join(TERMS)}\n")
        self.stdout.write(f"{'mode':<24}{'mean ms':>10}{'median ms':>12}{'p95 ms':>10}")

        results = {'icontains (LIKE %x%)': measure(icontains_qs, runs)}

        if search_supported():
            with transaction.atomic():
                with connection.cursor() as cursor:
                    # GIN indexes are used through bitmap scans only; disabling them forces a seq scan
                    cursor.execute('SET LOCAL enable_bitmapscan = off')
                results['FTS, no index'] = measure(fts_qs, runs)
            results['FTS + GIN index'] = measure(fts_qs, runs)
        else:
            self.stdout.write(self.style.WARNING("(SQLite: PostgreSQL rows skipped)"))

        for label, samples in results.items():
            self.stdout.write(
                f"{label:<24}{statistics.mean(samples):>10.2f}{statistics.median(samples):>12.2f}"
                f"{samples[max(int(0.95 * len(samples)) - 1, 0)]:>10.2f}")

        if 'FTS + GIN index' in results:
            base = statistics.mean(results['icontains (LIKE %x%)'])
            fast = statistics.mean(results['FTS + GIN index'])
            self.stdout.write(self.style.SUCCESS(
                f"\nMean latency: {base:.2f} ms -> {fast:.2f} ms ({(1 - fast / base) * 100:.1f}% lower)"))

            if options['explain']:
                self.stdout.write("\n" + fts_qs('wireless').explain(analyze=True))