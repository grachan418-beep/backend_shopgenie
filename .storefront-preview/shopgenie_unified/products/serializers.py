from django.urls import reverse
from rest_framework import serializers
from .models import Product, ProductImage


def _get_display_image_url(obj, request=None):
    disp = obj.images.filter(kind=ProductImage.Kind.DISPLAY).first()
    if disp and disp.image:
        return request.build_absolute_uri(disp.image.url) if request else disp.image.url
    return obj.image_url or ""


def _get_ai_image_count(obj):
    return obj.images.filter(kind=ProductImage.Kind.AI).count()


def _get_images_missing(obj):
    has_display = obj.images.filter(kind=ProductImage.Kind.DISPLAY).exists() or bool(obj.image_url)
    has_ai = obj.images.filter(kind=ProductImage.Kind.AI).count() >= 2
    return not (has_display and has_ai)


class ProductImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = ["id", "kind", "url", "order", "created_at"]

    def get_url(self, obj):
        if not obj.image:
            return ""
        request = self.context.get("request")
        path = reverse("product-image-delete", args=[obj.product_id, obj.pk])
        return request.build_absolute_uri(path) if request else path


class ProductPublicSerializer(serializers.ModelSerializer):
    store_id = serializers.CharField(source="shop.id", read_only=True)
    store_name = serializers.CharField(source="shop.name", read_only=True)
    price = serializers.DecimalField(source="selling_price", max_digits=12, decimal_places=2, read_only=True)
    display_image_url = serializers.SerializerMethodField()
    ai_image_count = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "shop", "store_id", "store_name", "name", "category",
            "brand", "size", "description", "mrp", "selling_price", "price",
            "stock_quantity", "unit", "barcode", "featured", "image_url",
            "display_image_url", "ai_image_count",
        ]

    def get_display_image_url(self, obj):
        return _get_display_image_url(obj, self.context.get("request"))

    def get_ai_image_count(self, obj):
        return _get_ai_image_count(obj)


class ProductOwnerSerializer(serializers.ModelSerializer):
    display_image_url = serializers.SerializerMethodField()
    ai_image_count = serializers.SerializerMethodField()
    images_missing = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "client_uuid", "shop", "name", "category", "description", "mrp",
            "selling_price", "cost_price", "stock_quantity", "unit",
            "image_url", "status", "brand", "size", "barcode", "featured",
            "ai_sync_status", "ai_synced_at",
            "display_image_url", "ai_image_count", "images_missing",
        ]

    def get_display_image_url(self, obj):
        return _get_display_image_url(obj, self.context.get("request"))

    def get_ai_image_count(self, obj):
        return _get_ai_image_count(obj)

    def get_images_missing(self, obj):
        return _get_images_missing(obj)


class ProductWriteSerializer(serializers.ModelSerializer):
    client_uuid = serializers.UUIDField(required=False, allow_null=True, validators=[])
    selling_type = serializers.CharField(write_only=True, required=False)
    quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, write_only=True, required=False
    )
    display_image_url = serializers.SerializerMethodField()
    ai_image_count = serializers.SerializerMethodField()
    images_missing = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "client_uuid", "shop", "name", "category", "brand", "size", "barcode",
            "featured", "description", "mrp", "selling_price", "cost_price",
            "stock_quantity", "unit", "image_url", "status",
            "ai_sync_status", "ai_synced_at",
            "selling_type", "quantity",
            "display_image_url", "ai_image_count", "images_missing",
        ]
        read_only_fields = [
            "id", "image_url", "ai_sync_status", "ai_synced_at",
            "display_image_url", "ai_image_count", "images_missing",
        ]

    def to_internal_value(self, data):
        # Support alias field names sent by clients
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "selling_type" in mutable_data and "unit" not in mutable_data:
            st = str(mutable_data["selling_type"]).upper().strip()
            if st in ("UNIT", "PIECE"):
                mutable_data["unit"] = Product.Unit.PIECE
            elif st == "KG":
                mutable_data["unit"] = Product.Unit.KG
            elif st in Product.Unit.values:
                mutable_data["unit"] = st
        if "quantity" in mutable_data and "stock_quantity" not in mutable_data:
            mutable_data["stock_quantity"] = mutable_data["quantity"]
        if "client_uuid" in mutable_data and not mutable_data["client_uuid"]:
            mutable_data["client_uuid"] = None
        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        mrp = attrs.get("mrp")
        selling_price = attrs.get("selling_price")
        cost_price = attrs.get("cost_price")
        if mrp is not None and selling_price is not None and mrp < selling_price:
            raise serializers.ValidationError({"selling_price": "selling_price cannot exceed mrp"})
        if cost_price is not None and selling_price is not None and cost_price > selling_price:
            raise serializers.ValidationError({"cost_price": "cost_price cannot exceed selling_price"})
        return attrs

    def get_display_image_url(self, obj):
        return _get_display_image_url(obj, self.context.get("request"))

    def get_ai_image_count(self, obj):
        return _get_ai_image_count(obj)

    def get_images_missing(self, obj):
        return _get_images_missing(obj)
