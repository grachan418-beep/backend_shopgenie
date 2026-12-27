from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.utils import timezone
from rest_framework import serializers
from products.models import Product
from .models import Invoice, InvoiceItem


class InvoiceItemSerializer(serializers.ModelSerializer):
    unit = serializers.CharField(source="product.unit", read_only=True, allow_null=True)

    class Meta:
        model = InvoiceItem
        fields = ["id", "product", "product_name", "quantity", "unit_price", "line_total", "unit"]
        read_only_fields = ["id", "product_name", "unit_price", "line_total"]


class InvoiceCreateSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(max_length=128, required=True)
    client_created_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    items = serializers.ListField(
        child=serializers.DictField(), allow_empty=False, required=True
    )

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "client_created_at" in mutable_data and not mutable_data["client_created_at"]:
            mutable_data["client_created_at"] = None
        return super().to_internal_value(mutable_data)

    def validate_client_created_at(self, value):
        if value is not None:
            now = timezone.now()
            if value > now + timedelta(minutes=5):
                raise serializers.ValidationError("client_created_at cannot be more than 5 minutes in the future")
        return value

    def validate_items(self, value):
        seen_products = set()
        for item in value:
            product_id = item.get("product")
            quantity = item.get("quantity")
            if product_id is None:
                raise serializers.ValidationError("product is required for each item")
            if quantity is None:
                raise serializers.ValidationError("quantity is required for each item")
            try:
                quantity = Decimal(str(quantity))
            except (InvalidOperation, ValueError, TypeError):
                raise serializers.ValidationError({"quantity": "Invalid quantity"})
            if quantity <= 0:
                raise serializers.ValidationError({"quantity": "Quantity must be positive"})
            if product_id in seen_products:
                raise serializers.ValidationError({"items": "Duplicate product in invoice"})
            seen_products.add(product_id)
        return value
