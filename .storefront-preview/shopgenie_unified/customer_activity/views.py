from decimal import Decimal
from math import asin, cos, radians, sin, sqrt

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.input_validation import normalize_indian_phone, validate_person_or_shop_name
from accounts.models import CustomUser, Notification, Shop
from accounts.serializers import NotificationSerializer
from products.models import Product, ProductImage
from products.serializers import ProductPublicSerializer
from shops.serializers import ShopPublicSerializer

from .authentication import CustomerSessionAuthentication, account_payload, is_personal_account
from .models import CustomerPresentationProfile, FollowedShop, NotificationPreference, SavedLocation, SavedProduct, ShoppingListItem


def published_products():
    return Product.objects.filter(status=Product.Status.PUBLISHED, shop__status=Shop.Status.PUBLISHED)


def product_images():
    return Prefetch("images", queryset=ProductImage.objects.filter(kind=ProductImage.Kind.DISPLAY))


class CustomerAccess:
    authentication_classes = [CustomerSessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]


class CustomerProfileSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=60)
    phone_number = serializers.CharField(max_length=30, allow_blank=True, required=False)

    def validate_full_name(self, value):
        try:
            return validate_person_or_shop_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_phone_number(self, value):
        if not value:
            return ""
        try:
            return normalize_indian_phone(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error


class CustomerSessionView(CustomerAccess, APIView):
    def get(self, request):
        return Response(account_payload(request.user), headers={"Cache-Control": "no-store"})

    @transaction.atomic
    def patch(self, request):
        user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
        if not is_personal_account(user):
            raise PermissionDenied("This account cannot edit a Customer profile.")
        if not isinstance(request.data, dict) or set(request.data) - {"full_name", "phone_number"}:
            raise ValidationError({"detail": "Only full name and phone number may be changed."})
        serializer = CustomerProfileSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if user.is_owner:
            if data:
                profile = account_payload(user)
                name = data.get("full_name", profile["full_name"])
                if not name:
                    raise ValidationError({"full_name": ["Enter your full name."]})
                CustomerPresentationProfile.objects.update_or_create(
                    account=user,
                    defaults={
                        "full_name": name,
                        "phone_number": data.get("phone_number", profile["phone_number"]),
                    },
                )
            return Response(account_payload(user), headers={"Cache-Control": "no-store"})
        fields = []
        if "full_name" in data:
            user.first_name, _, user.last_name = data["full_name"].partition(" ")
            fields.extend(("first_name", "last_name"))
        if "phone_number" in data:
            user.phone_number = data["phone_number"]
            fields.append("phone_number")
        if fields:
            user.save(update_fields=fields)
        return Response(account_payload(user), headers={"Cache-Control": "no-store"})


class CustomerInbox(CustomerAccess, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user)


class CatalogReferenceView(CustomerAccess, APIView):
    """PUT and DELETE are idempotent and use catalog IDs instead of personal record IDs."""

    def delete(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("DELETE")
        self.model.objects.filter(account=request.user, **{self.reference: catalog_id}).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SavedProductsView(CatalogReferenceView):
    model = SavedProduct
    reference = "product_id"

    def get(self, request, catalog_id=None):
        if catalog_id is not None:
            raise MethodNotAllowed("GET")
        records = SavedProduct.objects.filter(
            account=request.user, product__in=published_products()
        ).select_related("product", "product__shop")
        records = records.prefetch_related(
            Prefetch("product__images", queryset=ProductImage.objects.filter(kind=ProductImage.Kind.DISPLAY))
        )
        return Response(ProductPublicSerializer(
            [record.product for record in records], many=True, context={"request": request}
        ).data)

    def put(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("PUT")
        product = get_object_or_404(published_products(), pk=catalog_id)
        _, created = SavedProduct.objects.get_or_create(
            account=request.user,
            product=product,
            defaults={"observed_price": product.selling_price, "observed_available": product.stock_quantity > 0},
        )
        return Response(status=status.HTTP_201_CREATED if created else status.HTTP_204_NO_CONTENT)


def distance_km(location, shop):
    if not location or not shop.show_location or shop.latitude is None or shop.longitude is None:
        return None
    if not (-90 <= shop.latitude <= 90 and -180 <= shop.longitude <= 180):
        return None
    lat1, lon1, lat2, lon2 = map(radians, (
        location.latitude, location.longitude, shop.latitude, shop.longitude,
    ))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(12742 * asin(sqrt(min(1, a))), 2)


class FollowedShopsView(CatalogReferenceView):
    model = FollowedShop
    reference = "shop_id"

    def get(self, request, catalog_id=None):
        if catalog_id is not None:
            raise MethodNotAllowed("GET")
        shops = [item.shop for item in FollowedShop.objects.filter(
            account=request.user, shop__status=Shop.Status.PUBLISHED
        ).select_related("shop")]
        return Response(shop_payloads(shops, request.user))

    def put(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("PUT")
        shop = get_object_or_404(Shop, pk=catalog_id, status=Shop.Status.PUBLISHED)
        _, created = FollowedShop.objects.get_or_create(account=request.user, shop=shop)
        return Response(status=status.HTTP_201_CREATED if created else status.HTTP_204_NO_CONTENT)


def shop_payloads(shops, user):
    preferred = SavedLocation.objects.filter(account=user, preferred=True).first()
    return [
        {**record, "distance_km": distance_km(preferred, shop)}
        for shop, record in zip(shops, ShopPublicSerializer(shops, many=True).data)
    ]


class CustomerNearbyShopsView(CustomerAccess, APIView):
    def get(self, request):
        shops = list(Shop.objects.filter(status=Shop.Status.PUBLISHED).order_by("name"))
        rows = shop_payloads(shops, request.user)
        rows.sort(key=lambda row: (row["distance_km"] is None, row["distance_km"] or 0))
        return Response(rows)


class FollowedShopProductsView(CustomerAccess, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ProductPublicSerializer

    def get_queryset(self):
        follow = get_object_or_404(
            FollowedShop, account=self.request.user, shop_id=self.kwargs["catalog_id"],
            shop__status=Shop.Status.PUBLISHED,
        )
        return published_products().filter(shop=follow.shop).order_by("name", "pk").select_related("shop").prefetch_related(product_images())


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedLocation
        fields = ("id", "kind", "label", "address", "latitude", "longitude", "preferred")
        read_only_fields = ("preferred",)


class SavedLocationsView(CustomerAccess, viewsets.ModelViewSet):
    serializer_class = LocationSerializer

    def get_queryset(self):
        return SavedLocation.objects.filter(account=self.request.user)

    def perform_create(self, serializer):
        serializer.save(account=self.request.user)

    @action(detail=True, methods=["put"])
    @transaction.atomic
    def prefer(self, request, pk=None):
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        target = self.get_object()
        self.get_queryset().filter(preferred=True).exclude(pk=target.pk).update(preferred=False)
        self.get_queryset().filter(pk=target.pk).update(preferred=True)
        target.preferred = True
        return Response(self.get_serializer(target).data)


class QuantitySerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=999)


class ShoppingListView(CatalogReferenceView):
    model = ShoppingListItem
    reference = "product_id"

    def get(self, request, catalog_id=None):
        if catalog_id is not None:
            raise MethodNotAllowed("GET")
        records = ShoppingListItem.objects.filter(account=request.user)
        visible = list(records.filter(product__in=published_products()).select_related(
            "product", "product__shop"
        ).prefetch_related(Prefetch(
            "product__images", queryset=ProductImage.objects.filter(kind=ProductImage.Kind.DISPLAY)
        )))
        products = ProductPublicSerializer(
            [item.product for item in visible], many=True, context={"request": request}
        ).data
        total = Decimal(0)
        items = []
        for item, product in zip(visible, products):
            subtotal = item.product.selling_price * item.quantity
            total += subtotal
            items.append({"product": product, "quantity": item.quantity, "subtotal": str(subtotal)})
        return Response({
            "items": items,
            "estimated_total": format(total, ".2f"),
            "hidden_item_count": records.exclude(product__in=published_products()).count(),
        })

    @transaction.atomic
    def put(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("PUT")
        payload = QuantitySerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        get_object_or_404(published_products(), pk=catalog_id)
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        ShoppingListItem.objects.update_or_create(
            account=request.user, product_id=catalog_id, defaults=payload.validated_data,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def post(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("POST")
        payload = QuantitySerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        get_object_or_404(published_products(), pk=catalog_id)
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        row, created = ShoppingListItem.objects.get_or_create(
            account=request.user, product_id=catalog_id, defaults=payload.validated_data,
        )
        if not created:
            total = QuantitySerializer(data={"quantity": row.quantity + payload.validated_data["quantity"]})
            total.is_valid(raise_exception=True)
            row.quantity = total.validated_data["quantity"]
            row.save(update_fields=["quantity"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def patch(self, request, catalog_id=None):
        if catalog_id is None:
            raise MethodNotAllowed("PATCH")
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        row = ShoppingListItem.objects.filter(account=request.user, product_id=catalog_id).first()
        if row is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if row.quantity == 1:
            row.delete()
        else:
            row.quantity -= 1
            row.save(update_fields=["quantity"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def delete(self, request, catalog_id=None):
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        if catalog_id is None:
            ShoppingListItem.objects.filter(account=request.user).delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        return super().delete(request, catalog_id)


class PreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ("price_changes", "availability_updates", "followed_shop_updates", "platform_announcements")


class PreferencesView(CustomerAccess, APIView):
    def get(self, request):
        preferences = NotificationPreference.objects.filter(account=request.user).first()
        return Response(PreferenceSerializer(preferences or NotificationPreference()).data)

    @transaction.atomic
    def patch(self, request):
        CustomUser.objects.select_for_update().get(pk=request.user.pk)
        preferences, _ = NotificationPreference.objects.select_for_update().get_or_create(account=request.user)
        payload = PreferenceSerializer(preferences, data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        price_enabled = payload.validated_data.get("price_changes") is True and not preferences.price_changes
        stock_enabled = payload.validated_data.get("availability_updates") is True and not preferences.availability_updates
        if price_enabled or stock_enabled:
            rows = SavedProduct.objects.filter(account=request.user).select_related("product", "product__shop")
            for row in rows.select_for_update(of=("self",)):
                product = row.product
                public = product.status == Product.Status.PUBLISHED and product.shop.status == Shop.Status.PUBLISHED
                fields = []
                if price_enabled:
                    row.observed_price = product.selling_price if public else None
                    fields.append("observed_price")
                if stock_enabled:
                    row.observed_available = public and product.stock_quantity > 0
                    fields.append("observed_available")
                row.save(update_fields=fields)
        is_following = payload.validated_data.get("followed_shop_updates", preferences.followed_shop_updates)
        if is_following and not preferences.followed_shop_updates:
            payload.save(followed_updates_since=timezone.now())
        else:
            payload.save()
        return Response(payload.data)
