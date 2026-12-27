from django.db import models
from django.utils import timezone
from accounts.models import Shop, CustomUser
from products.models import Product


class Offer(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage"
        SPECIAL = "SPECIAL", "Special selling price"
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
    terms = models.TextField(blank=True)
    banner = models.ImageField(upload_to="storefront/offers/", blank=True)
    products = models.ManyToManyField(Product, through="OfferProduct", related_name="multi_product_offers")
    draft = models.BooleanField(default=False)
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
        return not self.draft and self.is_active and self.start_date <= now <= self.end_date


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


class OfferProduct(models.Model):
    offer = models.ForeignKey(Offer, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["offer", "product"], name="unique_offer_product")]


class ShopStorefrontChangeRequest(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="change_requests")
    changes = models.JSONField()
    status = models.CharField(max_length=12, default="PENDING", db_index=True)
    decision_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shop"], condition=models.Q(status="PENDING"), name="one_pending_storefront_edit")]


class ShopReview(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=1200, blank=True)
    hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["shop", "customer"], name="one_customer_review_per_shop"),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name="shop_review_rating_range"),
        ]
        indexes = [models.Index(fields=["shop", "hidden", "-updated_at"])]


class ShopReviewResponse(models.Model):
    review = models.OneToOneField(ShopReview, on_delete=models.CASCADE, related_name="reply")
    body = models.CharField(max_length=1200)
    hidden = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class ShopReviewReport(models.Model):
    reporter = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    review = models.ForeignKey(ShopReview, null=True, on_delete=models.CASCADE)
    response = models.ForeignKey(ShopReviewResponse, null=True, on_delete=models.CASCADE)
    reason = models.CharField(max_length=500)
    resolved = models.BooleanField(default=False)
    decision_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(models.Q(review__isnull=False, response__isnull=True) |
                                  models.Q(review__isnull=True, response__isnull=False)), name="one_shop_report_target"),
            models.UniqueConstraint(fields=["reporter", "review"], condition=models.Q(resolved=False), name="unique_open_review_report"),
            models.UniqueConstraint(fields=["reporter", "response"], condition=models.Q(resolved=False), name="unique_open_reply_report"),
        ]
