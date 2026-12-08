import random
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.models import Category, Product

CATALOG = {
    "Electronics": {
        "description": "Gadgets, audio and everyday tech.",
        "price_range": (999, 59999),
        "items": ["Wireless Earbuds", "Smart Watch", "Bluetooth Speaker",
                  "Power Bank", "Mechanical Keyboard", "Gaming Mouse",
                  "Webcam HD", "USB-C Hub"],
    },
    "Books": {
        "description": "Fiction, non-fiction and technical reads.",
        "price_range": (199, 1499),
        "items": ["Clean Code Handbook", "Python Deep Dive", "System Design Primer",
                  "Mystery at Midnight", "The Startup Playbook", "Data Structures Made Easy",
                  "Cloud Fundamentals", "Algorithms Illustrated"],
    },
    "Fashion": {
        "description": "Clothing and accessories for every day.",
        "price_range": (299, 4999),
        "items": ["Cotton Crew T-Shirt", "Slim Fit Jeans", "Running Shoes",
                  "Leather Wallet", "Canvas Backpack", "Winter Hoodie",
                  "Analog Wrist Watch", "Polarized Sunglasses"],
    },
    "Home & Kitchen": {
        "description": "Appliances and essentials for your home.",
        "price_range": (149, 12999),
        "items": ["Steel Water Bottle", "Non-Stick Pan Set", "Electric Kettle",
                  "LED Desk Lamp", "Memory Foam Pillow", "Air Fryer",
                  "Storage Organizer", "Ceramic Dinner Set"],
    },
}

BRANDS = ["Nova", "Zenith", "Orbit", "Pixel", "Aero", "Terra", "Lumo", "Vertex"]


class Command(BaseCommand):
    help = "Seed the NeoStore catalog with sample categories and products."

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true',
                            help="Delete existing products and categories first.")

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(42)  # deterministic data, so benchmarks stay comparable

        if options['clear']:
            Product.objects.all().delete()
            Category.objects.all().delete()
            self.stdout.write(self.style.WARNING("Cleared existing catalog data."))

        created_products = 0
        for cat_name, config in CATALOG.items():
            category, _ = Category.objects.get_or_create(
                name=cat_name, defaults={'description': config['description']},
            )
            low, high = config['price_range']

            for item in config['items']:
                brand = random.choice(BRANDS)
                _, created = Product.objects.get_or_create(
                    name=f"{brand} {item}",
                    defaults={
                        'description': f"{item} from {brand}. Reliable quality at a fair price.",
                        'specifications': {
                            'brand': brand,
                            'warranty_months': random.choice([0, 6, 12, 24]),
                            'rating': round(random.uniform(3.5, 5.0), 1),
                        },
                        'price': Decimal(random.randint(low, high)),
                        'stock': random.choice([0, 5, 12, 25, 50, 100]),
                        'category': category,
                    },
                )
                created_products += int(created)

        self.stdout.write(self.style.SUCCESS(
            f"Seed complete: {Category.objects.count()} categories, "
            f"{created_products} new products."
        ))