from rest_framework import serializers
from .models import StockAdjustment


class StockAdjustmentSerializer(serializers.ModelSerializer):
    expected_stock = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, write_only=True
    )

    class Meta:
        model = StockAdjustment
        fields = ["id", "product", "delta", "reason", "note", "created_at", "expected_stock"]
        read_only_fields = ["id", "created_at"]

    def validate_delta(self, value):
        if value == 0:
            raise serializers.ValidationError("delta cannot be zero")
        return value
