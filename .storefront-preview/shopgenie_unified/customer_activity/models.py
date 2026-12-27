from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class SavedProduct(models.Model):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    observed_price = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    observed_available = models.BooleanField(null=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("account", "product"), name="customer_saved_product_unique"),
        ]


class FollowedShop(models.Model):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    shop = models.ForeignKey("accounts.Shop", on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("account", "shop"), name="customer_follow_shop_unique"),
        ]


class SavedLocation(models.Model):
    class Kind(models.TextChoices):
        HOME = "HOME", "Home"
        WORK = "WORK", "Work"
        CUSTOM = "CUSTOM", "Custom"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=6, choices=Kind.choices)
    label = models.CharField(max_length=80)
    address = models.CharField(max_length=350)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, validators=[
        MinValueValidator(Decimal("-90")), MaxValueValidator(Decimal("90")),
    ])
    longitude = models.DecimalField(max_digits=9, decimal_places=6, validators=[
        MinValueValidator(Decimal("-180")), MaxValueValidator(Decimal("180")),
    ])
    preferred = models.BooleanField(default=False)

    class Meta:
        ordering = ("-preferred", "label", "pk")
        constraints = [
            models.UniqueConstraint(fields=("account",), condition=Q(preferred=True),
                                    name="customer_one_preferred_location"),
            models.CheckConstraint(condition=Q(latitude__range=(-90, 90), longitude__range=(-180, 180)),
                                   name="customer_valid_coordinates"),
        ]


class ShoppingListItem(models.Model):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE)
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(999)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("account", "product"), name="customer_shopping_product_unique"),
            models.CheckConstraint(condition=Q(quantity__range=(1, 999)), name="customer_shopping_quantity_range"),
        ]


class NotificationPreference(models.Model):
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    price_changes = models.BooleanField(default=False)
    availability_updates = models.BooleanField(default=False)
    followed_shop_updates = models.BooleanField(default=False)
    platform_announcements = models.BooleanField(default=False)
    followed_updates_since = models.DateTimeField(null=True)


class FollowedAnnouncementReceipt(models.Model):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    announcement = models.ForeignKey("shops.Announcement", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("account", "announcement"), name="customer_announcement_once"),
        ]


class PlatformAnnouncement(models.Model):
    publication_key = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=200)
    message = models.TextField(max_length=4000)
    published_at = models.DateTimeField(auto_now_add=True)

class CustomerPresentationProfile(models.Model):
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    full_name = models.CharField(max_length=60)
    phone_number = models.CharField(max_length=30, blank=True, default="")
