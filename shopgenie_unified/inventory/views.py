from django.db import transaction
from rest_framework import mixins, viewsets, permissions
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from .models import StockAdjustment
from .serializers import StockAdjustmentSerializer
from products.models import Product


class StockChanged(APIException):
    status_code = 409
    default_detail = "Stock has changed. Refresh the product and review the quantity."


class StockAdjustmentViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = StockAdjustment.objects.all()
    serializer_class = StockAdjustmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_active and (user.is_owner or user.is_worker):
            shop = user.effective_shop
            if shop:
                if user.is_worker and not (
                    user.can_view_products or user.can_manage_inventory
                ):
                    return StockAdjustment.objects.none()
                return StockAdjustment.objects.filter(product__shop=shop)
        return StockAdjustment.objects.none()

    def perform_create(self, serializer):
        product = serializer.validated_data["product"]
        user = self.request.user
        shop = product.shop
        if not user.is_active or user.effective_shop != shop or (
            user.is_worker and not user.can_manage_inventory
        ):
            raise PermissionDenied()
        delta = serializer.validated_data["delta"]
        with transaction.atomic():
            p = Product.objects.select_for_update().filter(pk=product.pk, shop=shop).first()
            if p is None:
                raise ValidationError({"product": "Product is no longer available."})
            expected = serializer.validated_data.pop("expected_stock", None)
            if expected is not None and expected != p.stock_quantity:
                raise StockChanged()
            new_stock = p.stock_quantity + delta
            if p.unit == Product.Unit.PIECE and new_stock != new_stock.to_integral_value():
                raise ValidationError({"delta": "Piece counts must be whole numbers."})
            if new_stock < 0:
                raise ValidationError({"delta": "Insufficient stock"})
            if new_stock >= 1_000_000_000:
                raise ValidationError({"delta": "Stock exceeds the supported quantity."})
            p.stock_quantity = new_stock
            p.save(update_fields=["stock_quantity", "updated_at"])
            serializer.save(actor=user)
