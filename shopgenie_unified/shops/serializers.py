from rest_framework import serializers
from accounts.models import Shop
from .models import Offer, Announcement
from products.models import Product


class ShopPublicSerializer(serializers.ModelSerializer):
    hours = serializers.CharField(source="business_hours", read_only=True)

    class Meta:
        model = Shop
        fields = [
            "id",
            "name",
            "category",
            "description",
            "address",
            "phone",
            "business_hours",
            "hours",
            "rating",
            "status",
        ]


class ShopOwnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = [
            "id",
            "name",
            "category",
            "description",
            "address",
            "phone",
            "business_hours",
            "status",
            "rating",
        ]
        read_only_fields = ["id", "status", "rating"]


class OfferSerializer(serializers.ModelSerializer):
    shop_name = serializers.CharField(source="shop.name", read_only=True)
    product_name = serializers.CharField(source="applicable_product.name", read_only=True)
    is_valid = serializers.BooleanField(source="is_currently_valid", read_only=True)

    class Meta:
        model = Offer
        fields = [
            "id",
            "shop",
            "shop_name",
            "title",
            "description",
            "discount_type",
            "discount_value",
            "scope",
            "applicable_product",
            "product_name",
            "start_date",
            "end_date",
            "is_active",
            "is_valid",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "shop", "shop_name", "product_name", "is_valid", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_date") or getattr(self.instance, "start_date", None)
        end = attrs.get("end_date") or getattr(self.instance, "end_date", None)
        if start and end and end <= start:
            raise serializers.ValidationError({"end_date": "End date must be after start date."})
        val = attrs.get("discount_value") or getattr(self.instance, "discount_value", None)
        if val is not None and val <= 0:
            raise serializers.ValidationError({"discount_value": "Discount value must be greater than zero."})
        dtype = attrs.get("discount_type") or getattr(self.instance, "discount_type", None)
        if dtype == Offer.DiscountType.PERCENTAGE and val and val > 100:
            raise serializers.ValidationError({"discount_value": "Percentage discount cannot exceed 100%."})
        return attrs


class AnnouncementSerializer(serializers.ModelSerializer):
    shop_name = serializers.CharField(source="shop.name", read_only=True)

    class Meta:
        model = Announcement
        fields = [
            "id",
            "shop",
            "shop_name",
            "title",
            "content",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "shop", "shop_name", "created_by", "created_at", "updated_at"]
