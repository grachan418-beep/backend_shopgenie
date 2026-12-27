from django.utils import timezone
from django.db.models import Sum, Count, F, DecimalField, ExpressionWrapper
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.decorators import action
from rest_framework.response import Response
from accounts.models import Shop, CustomUser
from products.models import Product
from products.serializers import ProductOwnerSerializer
from billing.models import Invoice
from .models import Offer, Announcement
from .serializers import (
    ShopPublicSerializer,
    ShopOwnerSerializer,
    OfferSerializer,
    AnnouncementSerializer,
)


class IsShopOwner(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "is_owner", False)
        )


class IsPublicReadOrAuthenticated(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated)


class ShopViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ShopPublicSerializer
    permission_classes = [IsPublicReadOrAuthenticated]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ["category", "status"]
    search_fields = ["name", "category"]
    ordering_fields = ["name", "category", "created_at", "rating"]
    ordering = ["name"]

    def get_permissions(self):
        if self.action in ["my_shop", "dashboard", "resubmit"]:
            return [IsShopOwner()]
        return [permission() for permission in self.permission_classes]

    def get_queryset(self):
        return Shop.objects.filter(status=Shop.Status.PUBLISHED)

    @action(detail=False, methods=["get", "patch"], permission_classes=[IsShopOwner])
    def my_shop(self, request):
        shop = getattr(request.user, "owned_shop", None)
        if shop is None:
            return Response(
                {"detail": "No shop is associated with this user."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if request.method == "GET":
            serializer = ShopOwnerSerializer(shop)
            return Response(serializer.data)

        # PATCH
        serializer = ShopOwnerSerializer(shop, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=False, methods=["post"], permission_classes=[IsShopOwner], url_path="my_shop/resubmit")
    def resubmit(self, request):
        shop = getattr(request.user, "owned_shop", None)
        if shop is None:
            return Response(
                {"detail": "No shop is associated with this user."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if shop.status != Shop.Status.SUSPENDED or not (shop.rejection_reason or "").strip():
            return Response(
                {"detail": "Resubmission is only allowed for suspended shops with a rejection reason."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        shop.status = Shop.Status.PENDING
        # keep original rejection_reason unchanged
        shop.save(update_fields=["status", "updated_at"])
        serializer = ShopOwnerSerializer(shop)
        return Response(serializer.data)

    @action(detail=False, methods=["get"], permission_classes=[IsShopOwner])
    def dashboard(self, request):
        shop = getattr(request.user, "owned_shop", None)
        if shop is None:
            return Response(
                {"detail": "No shop is associated with this user."},
                status=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # Product metrics
        total_products = Product.objects.filter(shop=shop).count()
        available_products = Product.objects.filter(shop=shop, status=Product.Status.PUBLISHED).count()
        low_stock_products = Product.objects.filter(shop=shop, stock_quantity__lte=5).count()
        low_stock_items = Product.objects.filter(
            shop=shop,
            stock_quantity__lte=5,
        ).order_by("stock_quantity", "name")[:10]
        inventory_valuation_cost = Product.objects.filter(shop=shop).aggregate(
            total=Sum(
                ExpressionWrapper(
                    F("stock_quantity") * F("cost_price"),
                    output_field=DecimalField(max_digits=18, decimal_places=2),
                )
            )
        )["total"] or 0
        inventory_valuation_retail = Product.objects.filter(shop=shop).aggregate(
            total=Sum(
                ExpressionWrapper(
                    F("stock_quantity") * F("selling_price"),
                    output_field=DecimalField(max_digits=18, decimal_places=2),
                )
            )
        )["total"] or 0

        # Offer metrics
        active_offers = Offer.objects.filter(
            shop=shop, is_active=True, start_date__lte=now, end_date__gte=now
        ).count()

        # Sales & Invoice metrics
        invoices = Invoice.objects.filter(shop=shop)
        total_invoices = invoices.count()
        total_sales = invoices.aggregate(total=Sum("total_amount"))["total"] or 0.0

        today_invoices_qs = invoices.filter(created_at__gte=start_of_day)
        today_invoices_count = today_invoices_qs.count()
        today_sales = today_invoices_qs.aggregate(total=Sum("total_amount"))["total"] or 0.0

        # Worker count
        active_workers = CustomUser.objects.filter(assigned_shop=shop, is_worker_active=True).count()

        # Recent 5 invoices
        recent_invoices = [
            {
                "id": inv.id,
                "created_at": inv.created_at,
                "total_amount": str(inv.total_amount),
                "status": inv.status,
            }
            for inv in invoices.order_by("-created_at")[:5]
        ]

        return Response({
            "shop_id": shop.id,
            "shop_name": shop.name,
            "shop_status": shop.status,
            "total_products": total_products,
            "available_products": available_products,
            "low_stock_products": low_stock_products,
            "low_stock_count": low_stock_products,
            "low_stock_items": ProductOwnerSerializer(low_stock_items, many=True).data,
            "inventory_valuation_cost": float(inventory_valuation_cost),
            "inventory_valuation_retail": float(inventory_valuation_retail),
            "active_offers": active_offers,
            "total_invoices": total_invoices,
            "total_sales": float(total_sales),
            "today_invoices": today_invoices_count,
            "today_sales": float(today_sales),
            "active_workers": active_workers,
            "recent_invoices": recent_invoices,
        })


class OfferViewSet(viewsets.ModelViewSet):
    serializer_class = OfferSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ["shop", "is_active", "scope"]
    search_fields = ["title", "description"]
    ordering_fields = ["created_at", "start_date", "end_date", "discount_value"]
    ordering = ["-created_at"]

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [permissions.AllowAny()]
        return [IsShopOwner()]

    def get_queryset(self):
        user = self.request.user
        if user and user.is_authenticated and getattr(user, "is_owner", False):
            shop = getattr(user, "owned_shop", None)
            if shop:
                return Offer.objects.filter(shop=shop)
            return Offer.objects.none()

        # Customer or public request
        qs = Offer.objects.filter(
            draft=False,
            is_active=True,
            shop__status=Shop.Status.PUBLISHED,
            shop__show_location=True,
            shop__latitude__isnull=False,
            shop__longitude__isnull=False,
        )
        shop_id = self.request.query_params.get("shop")
        if shop_id:
            qs = qs.filter(shop_id=shop_id)
        now = timezone.now()
        return qs.filter(start_date__lte=now, end_date__gte=now)

    def perform_create(self, serializer):
        shop = getattr(self.request.user, "owned_shop", None)
        if not shop:
            raise permissions.exceptions.PermissionDenied("User must have an owned shop to create offers.")
        if serializer.validated_data.get("is_active", True):
            _require_public_shop_location(shop)
        serializer.save(shop=shop)

    def perform_update(self, serializer):
        offer = serializer.instance
        is_active = serializer.validated_data.get("is_active", offer.is_active)
        if is_active and not offer.is_active:
            _require_public_shop_location(offer.shop)
        serializer.save()


class AnnouncementViewSet(viewsets.ModelViewSet):
    serializer_class = AnnouncementSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ["shop", "status"]
    search_fields = ["title", "content"]
    ordering = ["-created_at"]

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [permissions.AllowAny()]
        return [IsShopOwner()]

    def get_queryset(self):
        user = self.request.user
        if user and user.is_authenticated and getattr(user, "is_owner", False):
            shop = getattr(user, "owned_shop", None)
            if shop:
                return Announcement.objects.filter(shop=shop)
            return Announcement.objects.none()

        # Public / Customer
        qs = Announcement.objects.filter(
            status=Announcement.Status.PUBLISHED,
            shop__status=Shop.Status.PUBLISHED,
            shop__show_location=True,
            shop__latitude__isnull=False,
            shop__longitude__isnull=False,
        )
        shop_id = self.request.query_params.get("shop")
        if shop_id:
            qs = qs.filter(shop_id=shop_id)
        return qs

    def perform_create(self, serializer):
        shop = getattr(self.request.user, "owned_shop", None)
        if not shop:
            raise permissions.exceptions.PermissionDenied("User must have an owned shop to create announcements.")
        _require_public_shop_location(shop)
        serializer.save(shop=shop, created_by=self.request.user)

    def perform_update(self, serializer):
        announcement = serializer.instance
        post_status = serializer.validated_data.get("status", announcement.status)
        if (
            post_status == Announcement.Status.PUBLISHED
            and announcement.status != Announcement.Status.PUBLISHED
        ):
            _require_public_shop_location(announcement.shop)
        serializer.save()


def _require_public_shop_location(shop):
    if (
        not shop.show_location
        or shop.latitude is None
        or shop.longitude is None
    ):
        raise ValidationError(
            "Add your shop coordinates and enable customer map visibility before publishing."
        )
