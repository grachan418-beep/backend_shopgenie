from rest_framework import serializers
from .serializers import InvoiceCreateSerializer, InvoiceItemInput, InvoiceProductField


class FlutterInvoiceItemSerializer(InvoiceItemInput):
    product = None
    product_id = InvoiceProductField(source="product", min_value=1, max_value=9223372036854775807)
    unit_price = serializers.CharField(required=False, allow_blank=True, default="0")


class FlutterInvoiceSerializer(InvoiceCreateSerializer):
    payment_mode = serializers.CharField(required=False, allow_blank=True, default="")
    customer_name = serializers.CharField(required=False, allow_blank=True, default="")
    customer_phone = serializers.CharField(required=False, allow_blank=True, default="")
    items = serializers.ListField(child=FlutterInvoiceItemSerializer(), allow_empty=False)
