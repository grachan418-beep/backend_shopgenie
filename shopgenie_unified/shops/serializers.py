from rest_framework import serializers
from accounts.models import Shop
from django.core.exceptions import ValidationError as DjangoValidationError
from accounts.input_validation import (
    normalize_indian_phone,
    validate_address,
    validate_pincode,
    validate_person_or_shop_name,
)
from .models import Offer, Announcement
from products.models import Product


class ShopPublicSerializer(serializers.ModelSerializer):
    hours = serializers.CharField(source="business_hours", read_only=True)
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()

    def get_latitude(self, obj):
        return obj.latitude if obj.show_location else None

    def get_longitude(self, obj):
        return obj.longitude if obj.show_location else None

    class Meta:
        model = Shop
        fields = [
            "id",
            "name",
            "category",
            "description",
            "address",
            "pincode",
            "latitude",
            "longitude",
            "show_location",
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
            "pincode",
            "latitude",
            "longitude",
            "show_location",
            "phone",
            "business_hours",
            "status",
            "rejection_reason",
            "rating",
        ]
        read_only_fields = ["id", "status", "rating", "rejection_reason"]

    def validate_name(self, value):
        try:
            return validate_person_or_shop_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_phone(self, value):
        if not value.strip():
            return ""
        try:
            return normalize_indian_phone(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_address(self, value):
        try:
            return validate_address(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_pincode(self, value):
        try:
            return validate_pincode(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_latitude(self, value):
        if value is not None and not -90 <= value <= 90:
            raise serializers.ValidationError("Latitude must be between -90 and 90.")
        return value

    def validate_longitude(self, value):
        if value is not None and not -180 <= value <= 180:
            raise serializers.ValidationError(
                "Longitude must be between -180 and 180."
            )
        return value

    def validate(self, attrs):
        latitude = attrs.get(
            "latitude", getattr(self.instance, "latitude", None)
        )
        longitude = attrs.get(
            "longitude", getattr(self.instance, "longitude", None)
        )
        show_location = attrs.get(
            "show_location", getattr(self.instance, "show_location", False)
        )
        if show_location and (latitude is None or longitude is None):
            raise serializers.ValidationError(
                {"latitude": "Set both coordinates before sharing the shop location."}
            )
        return attrs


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
