from django.db import models
from django.utils import timezone
from accounts.models import Shop, CustomUser
from products.models import Product


class Offer(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage"
        FIXED = "FIXED", "Fixed Amount"

    class Scope(models.TextChoices):
        STORE_WIDE = "STORE_WIDE", "Store Wide"
        PRODUCT_SPECIFIC = "PRODUCT_SPECIFIC", "Product Specific"

    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="offers")
    title = models.CharField(max_length=200, db_index=True)
    description = models.TextField(blank=True, default="")
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices, default=DiscountType.PERCENTAGE)
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    scope = models.CharField(max_length=20, choices=Scope.choices, default=Scope.STORE_WIDE)
    applicable_product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="offers")
    start_date = models.DateTimeField(default=timezone.now)
    end_date = models.DateTimeField()
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shopgenie_offers"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.shop.name})"

    @property
    def is_currently_valid(self):
        now = timezone.now()
        return self.is_active and self.start_date <= now <= self.end_date


class Announcement(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        ARCHIVED = "ARCHIVED", "Archived"

    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="announcements")
    title = models.CharField(max_length=200, db_index=True)
    content = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PUBLISHED, db_index=True)
    created_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shopgenie_announcements"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.shop.name})"
