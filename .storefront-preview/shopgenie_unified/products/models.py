from django.db import models
from django.core.validators import MinValueValidator
from accounts.models import Shop


def product_image_upload_to(instance, filename):
    pid = instance.product_id or "temp"
    kind = instance.kind or "misc"
    return f"products/{pid}/{kind}/{filename}"


class Product(models.Model):
    class Unit(models.TextChoices):
        PIECE = "PIECE", "Piece"
        KG = "KG", "Kilogram"
        GRAM = "GRAM", "Gram"
        LITER = "LITER", "Liter"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        ARCHIVED = "ARCHIVED", "Archived"

    class AISyncStatus(models.TextChoices):
        NOT_SYNCED = "NOT_SYNCED", "Not synced"
        SYNCED = "SYNCED", "Synced"
        FAILED = "FAILED", "Failed"

    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=200, db_index=True)
    category = models.CharField(max_length=100, default="General", db_index=True)
    description = models.TextField(blank=True, default="")
    mrp = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    stock_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0, validators=[MinValueValidator(0)])
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECE)
    brand = models.CharField(max_length=100, blank=True, default='')
    size = models.CharField(max_length=50, blank=True, default='')
    barcode = models.CharField(max_length=128, blank=True, default='', db_index=True)
    client_uuid = models.UUIDField(null=True, blank=True, unique=True, db_index=True)
    featured = models.BooleanField(default=False, db_index=True)
    image_url = models.URLField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    ai_sync_status = models.CharField(
        max_length=20,
        choices=AISyncStatus.choices,
        default=AISyncStatus.NOT_SYNCED,
        db_index=True,
    )
    ai_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shopgenie_products"

    def __str__(self):
        return f"{self.name} ({self.shop_id})"


class ProductImage(models.Model):
    class Kind(models.TextChoices):
        DISPLAY = "DISPLAY", "Display"
        AI = "AI", "AI scan"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
    )
    kind = models.CharField(
        max_length=10,
        choices=Kind.choices,
        db_index=True,
    )
    image = models.ImageField(upload_to=product_image_upload_to)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "shopgenie_product_images"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.product_id} [{self.kind}] #{self.order}"
