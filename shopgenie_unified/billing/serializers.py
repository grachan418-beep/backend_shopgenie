from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from rest_framework import serializers
from .models import InvoiceItem


class InvoiceItemSerializer(serializers.ModelSerializer):
    unit = serializers.CharField(source="product.unit", read_only=True, allow_null=True)

    class Meta:
        model = InvoiceItem
        fields = ["id", "product", "product_name", "quantity", "unit_price", "line_total", "unit"]
        read_only_fields = ["id", "product_name", "unit_price", "line_total"]


class InvoiceProductField(serializers.IntegerField):
    def to_internal_value(self, data):
        if isinstance(data, bool) or not str(data).isascii() or not str(data).isdigit():
            self.fail("invalid")
        return super().to_internal_value(data)


class InvoiceItemInput(serializers.Serializer):
    product = InvoiceProductField(min_value=1, max_value=9223372036854775807)
    quantity = serializers.CharField(max_length=32)

    def validate_quantity(self, value):
        field = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
        field.run_validation(value)
        # Keep the input precision for compatibility with previously issued retry signatures.
        return value


class InvoiceCreateSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(max_length=128, required=True)
    client_created_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    items = serializers.ListField(
        child=InvoiceItemInput(), allow_empty=False, required=True
    )

    def to_internal_value(self, data):
        if isinstance(data, dict) and data.get("client_created_at") == "":
            data = {**data, "client_created_at": None}
        return super().to_internal_value(data)

    def validate_client_created_at(self, value):
        if value is not None:
            now = timezone.now()
            if value > now + timedelta(minutes=5):
                raise serializers.ValidationError("client_created_at cannot be more than 5 minutes in the future")
        return value

    def validate_items(self, value):
        ids = [item["product"] for item in value]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Duplicate product in invoice.")
        return value
