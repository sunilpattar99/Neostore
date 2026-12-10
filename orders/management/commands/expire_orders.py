from django.core.management.base import BaseCommand

from orders.services import expire_unpaid_orders


class Command(BaseCommand):
    help = "Cancel unpaid orders whose payment window has passed and return their stock."

    def handle(self, *args, **options):
        count = expire_unpaid_orders()
        self.stdout.write(self.style.SUCCESS(f"Expired {count} unpaid order(s)."))