from rest_framework import serializers
from accounts.models import CustomUser, Shop
from products.models import Product
from shops.models import Offer
from shops.serializers import ShopOwnerSerializer
from .models import AuditLog, AppSettings


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------
class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id", "actor_email", "actor_role", "event_type",
            "action", "target_model", "target_id",
            "details", "ip_address", "timestamp",
        ]
        read_only_fields = fields  # truly read-only; no create/update via API


# ---------------------------------------------------------------------------
# AppSettings
# ---------------------------------------------------------------------------
class AppSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppSettings
        fields = [
            "app_key", "maintenance_mode", "maintenance_message",
            "feature_flags", "min_supported_version",
            "updated_at", "updated_by",
        ]
        read_only_fields = ["app_key", "updated_at", "updated_by"]


# ---------------------------------------------------------------------------
# Admin: Shop
# ---------------------------------------------------------------------------
class AdminShopSerializer(serializers.ModelSerializer):
    owner_email = serializers.SerializerMethodField()
    worker_count = serializers.SerializerMethodField()
    product_count = serializers.SerializerMethodField()

    class Meta:
        model = Shop
        fields = [
            "id", "name", "category", "description", "address", "pincode",
            "latitude", "longitude", "show_location",
            "phone", "business_hours", "status", "rejection_reason", "rating",
            "owner_email", "worker_count", "product_count",
            "created_at", "updated_at",
        ]

    def get_owner_email(self, obj):
        return obj.owner.email if obj.owner else None

    def get_worker_count(self, obj):
        return obj.workers.filter(is_worker_active=True).count()

    def get_product_count(self, obj):
        return obj.products.count()


class AdminShopUpdateSerializer(ShopOwnerSerializer):
    def update(self, instance, validated_data):
        # An approved admin edit must bypass the owner's change-request queue.
        return serializers.ModelSerializer.update(self, instance, validated_data)

    class Meta:
        model = Shop
        fields = [
            "name", "category", "description", "address", "pincode",
            "latitude", "longitude", "show_location", "phone",
            "business_hours", "rejection_reason",
        ]
        read_only_fields = ["id"]


# ---------------------------------------------------------------------------
# Admin: User
# ---------------------------------------------------------------------------
class AdminUserSerializer(serializers.ModelSerializer):
    shop_name = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = [
            "id", "email", "username", "first_name", "last_name",
            "role", "is_active", "date_joined", "last_login",
            "is_email_verified", "email_verification_required", "verified_at",
            "shop_name",
            # worker-specific
            "worker_name", "worker_phone", "is_worker_active",
            "assigned_shop_id",
            "can_view_invoices", "can_confirm_bills",
            "can_view_products", "can_manage_inventory",
        ]
        read_only_fields = ["id", "email", "username", "role", "date_joined", "last_login"]

    def get_shop_name(self, obj):
        if obj.is_owner:
            shop = getattr(obj, "owned_shop", None)
            return shop.name if shop else None
        if obj.is_worker:
            return obj.assigned_shop.name if obj.assigned_shop else None
        return None


class AdminUserUpdateSerializer(serializers.ModelSerializer):
    """Only the fields a developer is allowed to change."""
    class Meta:
        model = CustomUser
        fields = [
            "is_active",
            "is_worker_active",
            "can_view_invoices", "can_confirm_bills",
            "can_view_products", "can_manage_inventory",
        ]


# ---------------------------------------------------------------------------
# Admin: Product
# ---------------------------------------------------------------------------
class AdminProductSerializer(serializers.ModelSerializer):
    shop_name = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "name", "category", "description",
            "mrp", "selling_price", "cost_price",
            "stock_quantity", "unit", "brand", "size",
            "barcode", "featured", "image_url", "status",
            "shop_id", "shop_name",
            "created_at", "updated_at",
        ]

    def get_shop_name(self, obj):
        return obj.shop.name if obj.shop else None


class AdminProductUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = [
            "name", "category", "description",
            "mrp", "selling_price", "cost_price",
            "stock_quantity", "unit", "brand", "size",
            "barcode", "featured", "image_url", "status",
        ]

    def validate_status(self, value):
        # Developer can only soft-delete to ARCHIVED
        allowed = [Product.Status.DRAFT, Product.Status.PUBLISHED, Product.Status.ARCHIVED]
        if value not in allowed:
            raise serializers.ValidationError(f"Status must be one of {allowed}")
        return value


# ---------------------------------------------------------------------------
# Admin: Offer
# ---------------------------------------------------------------------------
class AdminOfferSerializer(serializers.ModelSerializer):
    shop_name = serializers.SerializerMethodField()

    class Meta:
        model = Offer
        fields = [
            "id", "title", "description", "discount_type", "discount_value",
            "scope", "applicable_product_id", "start_date", "end_date",
            "is_active", "shop_id", "shop_name",
            "created_at", "updated_at",
        ]

    def get_shop_name(self, obj):
        return obj.shop.name if obj.shop else None
