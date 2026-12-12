from django.db import models

# Create your models here.
from django.utils.text import slugify
from django.contrib.postgres.search import SearchVectorField
from .search import product_search_vector, search_supported

def _generate_unique_slug(model_cls, value, instance_pk=None):
    """Build a slug from `value`, appending -2, -3... if it already exists."""
    base = slugify(value)[:100] or 'item'
    slug = base
    counter = 2
    while model_cls.objects.filter(slug=slug).exclude(pk=instance_pk).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        'self', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='children',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _generate_unique_slug(Category, self.name, self.pk)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField()
    specifications = models.JSONField(default=dict, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name='products',
    )
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    search_vector = SearchVectorField(null=True, editable=False)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['price']),
            models.Index(fields=['is_active', 'category']),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _generate_unique_slug(Product, self.name, self.pk)
        super().save(*args, **kwargs)

        # Skip the extra UPDATE when only stock/price changed (e.g. order processing)
        update_fields = kwargs.get('update_fields')
        text_changed = update_fields is None or {'name', 'description'} & set(update_fields)
        if search_supported() and text_changed:
            Product.objects.filter(pk=self.pk).update(search_vector=product_search_vector())

    @property
    def in_stock(self):
        return self.stock > 0

    def __str__(self):
        return self.name