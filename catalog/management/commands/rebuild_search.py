from django.core.management.base import BaseCommand, CommandError

from catalog.search import rebuild_search_vectors, search_supported


class Command(BaseCommand):
    help = "Rebuild every product's search vector (needed after bulk imports). PostgreSQL only."

    def handle(self, *args, **options):
        if not search_supported():
            raise CommandError("Full-text search needs PostgreSQL.")
        self.stdout.write(self.style.SUCCESS(f"Rebuilt {rebuild_search_vectors()} search vectors."))