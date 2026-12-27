import os

from django.db import connection, OperationalError, transaction
from django.db.models import Q
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination
from rest_framework_simplejwt.tokens import RefreshToken

import secrets
import string

from accounts.models import AuthCodeChallenge, CustomUser, Shop
from accounts.serializers import LoginSerializer
from accounts.throttles import DeveloperLoginThrottle
from accounts.email_verification import send_verification_code
from accounts.email_verification import is_email_access_allowed
from billing.models import Invoice
from products.models import Product
from shops.models import Offer

from .models import AuditLog, AppSettings, log_admin_action, get_client_ip
from .permissions import IsDeveloper
from .serializers import (
    AuditLogSerializer,
    AppSettingsSerializer,
    AdminShopSerializer,
    AdminShopUpdateSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
    AdminProductSerializer,
    AdminProductUpdateSerializer,
    AdminOfferSerializer,
)


# ---------------------------------------------------------------------------
# Shared pagination
# ---------------------------------------------------------------------------
class AdminPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


def _search_primary_key(search):
    if not search.isascii() or not search.isdecimal() or len(search) > 19:
        return None
    value = int(search)
    return value if value <= 9223372036854775807 else None


# ---------------------------------------------------------------------------
# Developer login — dedicated endpoint, rejects non-DEVELOPER accounts
# ---------------------------------------------------------------------------
class DeveloperLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [DeveloperLoginThrottle]

    def post(self, request):
        ip = get_client_ip(request)
        serializer = LoginSerializer(data=request.data, context={"request": request})

        if not serializer.is_valid():
            log_admin_action(
                actor_email=request.data.get("username", "unknown"),
                actor_role="UNKNOWN",
                event_type=AuditLog.EventType.LOGIN_FAIL,
                action="Developer login attempt — invalid credentials",
                ip_address=ip,
            )
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data["user"]

        # Role check — non-developer accounts receive 403
        if user.role != CustomUser.Role.DEVELOPER:
            log_admin_action(
                actor_email=user.email,
                actor_role=user.role,
                event_type=AuditLog.EventType.LOGIN_FAIL,
                action="Developer login attempt — role is not DEVELOPER",
                ip_address=ip,
            )
            return Response(
                {"detail": "Access denied. Developer account required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        log_admin_action(
            actor_email=user.email,
            actor_role=user.role,
            event_type=AuditLog.EventType.LOGIN_OK,
            action="Developer login success",
            ip_address=ip,
        )

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "username": user.username,
                    "role": user.role,
                },
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Verify token / me
# ---------------------------------------------------------------------------
class AdminMeView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        return Response({
            "id": request.user.id,
            "email": request.user.email,
            "username": request.user.username,
            "role": request.user.role,
        })


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class AdminDashboardView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        shops = Shop.objects.all()
        users = CustomUser.objects.all()
        products = Product.objects.all()
        offers = Offer.objects.all()

        db_healthy = True
        db_error = None
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except OperationalError:
            db_healthy = False
            db_error = "Database unavailable."

        return Response({
            "shops": {
                "total": shops.count(),
                "draft": shops.filter(status=Shop.Status.DRAFT).count(),
                "pending": shops.filter(status=Shop.Status.PENDING).count(),
                "published": shops.filter(status=Shop.Status.PUBLISHED).count(),
                "suspended": shops.filter(status=Shop.Status.SUSPENDED).count(),
            },
            "users": {
                "owners": users.filter(role=CustomUser.Role.SHOP_OWNER).count(),
                "workers": users.filter(role=CustomUser.Role.SHOP_WORKER).count(),
                "customers": users.filter(role=CustomUser.Role.CUSTOMER).count(),
                "developers": users.filter(role=CustomUser.Role.DEVELOPER).count(),
            },
            "products": {
                "total": products.count(),
                "published": products.filter(status=Product.Status.PUBLISHED).count(),
                "draft": products.filter(status=Product.Status.DRAFT).count(),
                "archived": products.filter(status=Product.Status.ARCHIVED).count(),
            },
            "offers": {
                "total": offers.count(),
                "active": offers.filter(is_active=True).count(),
            },
            "invoices": Invoice.objects.count(),
            "database": {
                "healthy": db_healthy,
                "error": db_error,
            },
        })


# ---------------------------------------------------------------------------
# Shops
# ---------------------------------------------------------------------------
class AdminShopListView(APIView):
    permission_classes = [IsDeveloper]
    pagination_class = AdminPagination

    def get(self, request):
        qs = Shop.objects.select_related("owner").all().order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        search = request.query_params.get("search", "").strip()
        if search:
            search_query = Q(name__icontains=search) | Q(category__icontains=search)
            search_query |= Q(owner__email__icontains=search)
            search_id = _search_primary_key(search)
            if search_id is not None:
                search_query |= Q(pk=search_id)
            qs = qs.filter(search_query)
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AdminShopSerializer(page, many=True).data)


class AdminShopDetailView(APIView):
    permission_classes = [IsDeveloper]

    def _get(self, pk):
        try:
            return Shop.objects.select_related("owner").get(pk=pk)
        except Shop.DoesNotExist:
            return None

    def get(self, request, pk):
        shop = self._get(pk)
        if not shop:
            return Response({"detail": "Shop not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminShopSerializer(shop).data)

    def patch(self, request, pk):
        shop = self._get(pk)
        if not shop:
            return Response({"detail": "Shop not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdminShopUpdateSerializer(shop, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_admin_action(
            actor_email=request.user.email,
            action="Edit shop details",
            target_model="Shop",
            target_id=pk,
            details=request.data,
            ip_address=get_client_ip(request),
        )
        return Response(AdminShopSerializer(shop).data)


def _change_shop_status(request, pk, new_status, action_label, reason=""):
    try:
        shop = Shop.objects.get(pk=pk)
    except Shop.DoesNotExist:
        return Response({"detail": "Shop not found."}, status=status.HTTP_404_NOT_FOUND)
    if (
        new_status == Shop.Status.PUBLISHED
        and shop.owner_id
        and not is_email_access_allowed(shop.owner)
    ):
        return Response(
            {"detail": "Owner email verification is required before publishing this shop."},
            status=status.HTTP_403_FORBIDDEN,
        )
    old_status = shop.status
    shop.status = new_status
    if new_status == Shop.Status.PUBLISHED:
        shop.rejection_reason = ""
    elif reason:
        shop.rejection_reason = reason
    shop.save(update_fields=["status", "rejection_reason", "updated_at"])
    details = {"old_status": old_status, "new_status": new_status}
    if reason:
        details["reason"] = reason
    log_admin_action(
        actor_email=request.user.email,
        action=action_label,
        target_model="Shop",
        target_id=pk,
        details=details,
        ip_address=get_client_ip(request),
    )
    return Response(AdminShopSerializer(shop).data)


class AdminShopApproveView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        return _change_shop_status(request, pk, Shop.Status.PUBLISHED, "Approve shop")


class AdminShopRejectView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response(
                {"reason": ["A rejection reason is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return _change_shop_status(
            request, pk, Shop.Status.SUSPENDED, "Reject shop", reason=reason
        )


class AdminShopPublishView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        return _change_shop_status(request, pk, Shop.Status.PUBLISHED, "Publish shop")


class AdminShopUnpublishView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        return _change_shop_status(request, pk, Shop.Status.DRAFT, "Unpublish shop")


class AdminShopSuspendView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        return _change_shop_status(request, pk, Shop.Status.SUSPENDED, "Suspend shop")


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class AdminUserListView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        qs = CustomUser.objects.select_related("owned_shop", "assigned_shop").order_by("-date_joined")
        role_filter = request.query_params.get("role")
        if role_filter:
            qs = qs.filter(role=role_filter.upper())
        search = request.query_params.get("search", "").strip()
        if search:
            search_query = (
                Q(email__icontains=search)
                | Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )
            search_id = _search_primary_key(search)
            if search_id is not None:
                search_query |= Q(pk=search_id)
            qs = qs.filter(search_query)
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AdminUserSerializer(page, many=True).data)


class AdminUserDetailView(APIView):
    permission_classes = [IsDeveloper]

    def _get(self, pk):
        try:
            return CustomUser.objects.select_related("owned_shop", "assigned_shop").get(pk=pk)
        except CustomUser.DoesNotExist:
            return None

    def get(self, request, pk):
        user = self._get(pk)
        if not user:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminUserSerializer(user).data)

    def patch(self, request, pk):
        user = self._get(pk)
        if not user:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)
        if user.role == CustomUser.Role.DEVELOPER:
            return Response(
                {"detail": "Developer accounts cannot be modified via the panel."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = AdminUserUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_admin_action(
            actor_email=request.user.email,
            action="Update user",
            target_model="CustomUser",
            target_id=pk,
            details=request.data,
            ip_address=get_client_ip(request),
        )
        return Response(AdminUserSerializer(user).data)


class AdminUserResendVerificationView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        user = CustomUser.objects.filter(
            pk=pk,
            role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
            is_active=True,
            is_email_verified=False,
        ).first()
        if user is not None:
            sent = send_verification_code(user)
            log_admin_action(
                actor_email=request.user.email,
                action="Developer resend email verification",
                target_model="CustomUser",
                target_id=pk,
                details={"result": "sent" if sent else "not_sent"},
                ip_address=get_client_ip(request),
            )
        return Response(
            {"detail": "If the account is eligible, a verification code will be sent."},
            status=status.HTTP_202_ACCEPTED,
        )


class AdminUserVerifyEmailView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        if request.data.get("confirm") is not True:
            return Response(
                {"confirm": ["Explicit confirmation is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            user = CustomUser.objects.select_for_update().filter(
                pk=pk,
                role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
                is_active=True,
            ).first()
            if user is None:
                return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)
            user.is_email_verified = True
            user.email_verification_required = False
            user.verified_at = timezone.now()
            user.save(
                update_fields=[
                    "is_email_verified",
                    "email_verification_required",
                    "verified_at",
                ]
            )
            user.auth_code_challenges.filter(
                purpose=AuthCodeChallenge.Purpose.EMAIL_VERIFICATION,
                used_at__isnull=True,
                invalidated_at__isnull=True,
            ).update(invalidated_at=timezone.now())
        log_admin_action(
            actor_email=request.user.email,
            action="Developer manually verified email",
            target_model="CustomUser",
            target_id=pk,
            details={"result": "verified"},
            ip_address=get_client_ip(request),
        )
        return Response(AdminUserSerializer(user).data)


class AdminUserResetCodeView(APIView):
    permission_classes = [IsDeveloper]

    def post(self, request, pk):
        try:
            worker = CustomUser.objects.get(pk=pk, role=CustomUser.Role.SHOP_WORKER)
        except CustomUser.DoesNotExist:
            return Response(
                {"detail": "Worker not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        alphabet = string.ascii_uppercase + string.digits
        new_code = "".join(secrets.choice(alphabet) for _ in range(10))
        worker.worker_code_hash = make_password(new_code)
        worker.worker_code_version += 1
        worker.worker_failed_attempts = 0
        worker.worker_locked_until = None
        worker.save(update_fields=[
            "worker_code_hash", "worker_code_version",
            "worker_failed_attempts", "worker_locked_until",
        ])
        log_admin_action(
            actor_email=request.user.email,
            action="Reset worker access code",
            target_model="CustomUser",
            target_id=pk,
            ip_address=get_client_ip(request),
        )
        return Response({"detail": "Access code reset.", "new_code": new_code})


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
class AdminProductListView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        qs = Product.objects.select_related("shop").all().order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        shop_id = request.query_params.get("shop")
        if shop_id:
            qs = qs.filter(shop_id=shop_id)
        search = request.query_params.get("search", "").strip()
        if search:
            search_query = (
                Q(name__icontains=search)
                | Q(category__icontains=search)
                | Q(brand__icontains=search)
                | Q(barcode__icontains=search)
            )
            search_id = _search_primary_key(search)
            if search_id is not None:
                search_query |= Q(pk=search_id)
            qs = qs.filter(search_query)
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AdminProductSerializer(page, many=True).data)


class AdminProductDetailView(APIView):
    permission_classes = [IsDeveloper]

    def _get(self, pk):
        try:
            return Product.objects.select_related("shop").get(pk=pk)
        except Product.DoesNotExist:
            return None

    def get(self, request, pk):
        product = self._get(pk)
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminProductSerializer(product).data)

    def patch(self, request, pk):
        product = self._get(pk)
        if not product:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdminProductUpdateSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_admin_action(
            actor_email=request.user.email,
            action="Update product",
            target_model="Product",
            target_id=pk,
            details=request.data,
            ip_address=get_client_ip(request),
        )
        return Response(AdminProductSerializer(product).data)


# ---------------------------------------------------------------------------
# Offers
# ---------------------------------------------------------------------------
class AdminOfferListView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        qs = Offer.objects.select_related("shop").all().order_by("-created_at")
        shop_id = request.query_params.get("shop")
        if shop_id:
            qs = qs.filter(shop_id=shop_id)
        search = request.query_params.get("search", "").strip()
        if search:
            search_query = Q(title__icontains=search) | Q(description__icontains=search)
            search_id = _search_primary_key(search)
            if search_id is not None:
                search_query |= Q(pk=search_id)
            qs = qs.filter(search_query)
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AdminOfferSerializer(page, many=True).data)


class AdminOfferDetailView(APIView):
    permission_classes = [IsDeveloper]

    def _get(self, pk):
        try:
            return Offer.objects.select_related("shop").get(pk=pk)
        except Offer.DoesNotExist:
            return None

    def get(self, request, pk):
        offer = self._get(pk)
        if not offer:
            return Response({"detail": "Offer not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminOfferSerializer(offer).data)

    def patch(self, request, pk):
        offer = self._get(pk)
        if not offer:
            return Response({"detail": "Offer not found."}, status=status.HTTP_404_NOT_FOUND)
        allowed = {"is_active", "title", "description", "end_date"}
        data = {k: v for k, v in request.data.items() if k in allowed}
        for field, val in data.items():
            setattr(offer, field, val)
        offer.save()
        log_admin_action(
            actor_email=request.user.email,
            action="Update offer",
            target_model="Offer",
            target_id=pk,
            details=data,
            ip_address=get_client_ip(request),
        )
        return Response(AdminOfferSerializer(offer).data)


# ---------------------------------------------------------------------------
# App Settings
# ---------------------------------------------------------------------------
class AdminAppSettingsView(APIView):
    permission_classes = [IsDeveloper]

    def _get_or_create(self, app_key):
        obj, _ = AppSettings.objects.get_or_create(app_key=app_key)
        return obj

    def get(self, request, app_key):
        return Response(AppSettingsSerializer(self._get_or_create(app_key)).data)

    def patch(self, request, app_key):
        obj = self._get_or_create(app_key)
        serializer = AppSettingsSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        obj = serializer.save(updated_by=request.user.email)
        log_admin_action(
            actor_email=request.user.email,
            action=f"Update app settings [{app_key}]",
            target_model="AppSettings",
            target_id=app_key,
            details=request.data,
            ip_address=get_client_ip(request),
        )
        return Response(AppSettingsSerializer(obj).data)


class PublicAppSettingsView(APIView):
    """Public read-only endpoint. Apps poll this to check maintenance mode / feature flags."""
    permission_classes = [AllowAny]

    def get(self, request, app_key):
        allowed_keys = {"customer_app", "owner_app"}
        if app_key not in allowed_keys:
            return Response({"detail": "Unknown app key."}, status=status.HTTP_404_NOT_FOUND)
        obj, _ = AppSettings.objects.get_or_create(app_key=app_key)
        return Response({
            "app_key": obj.app_key,
            "maintenance_mode": obj.maintenance_mode,
            "maintenance_message": obj.maintenance_message if obj.maintenance_mode else "",
            "feature_flags": obj.feature_flags,
            "min_supported_version": obj.min_supported_version,
        })


# ---------------------------------------------------------------------------
# Audit Log (read-only)
# ---------------------------------------------------------------------------
class AdminAuditLogView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        qs = AuditLog.objects.all().order_by("-timestamp")
        event_type = request.query_params.get("event_type")
        if event_type:
            qs = qs.filter(event_type=event_type.upper())
        actor = request.query_params.get("actor")
        if actor:
            qs = qs.filter(actor_email__icontains=actor)
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AuditLogSerializer(page, many=True).data)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
class AdminHealthView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        if request.query_params.get("scanner") == "1":
            from products.ai_client import scanner_health
            return Response({"scanner": scanner_health()}, headers={"Cache-Control": "no-store"})
        db_healthy = True
        db_error = None
        db_latency_ms = None
        try:
            import time
            t0 = time.monotonic()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            db_latency_ms = round((time.monotonic() - t0) * 1000, 1)
        except OperationalError as exc:
            db_healthy = False
            db_error = str(exc)

        backend_base = os.getenv("BACKEND_PUBLIC_URL", request.build_absolute_uri("/")).rstrip("/")
        return Response({
            "database": {
                "healthy": db_healthy,
                "latency_ms": db_latency_ms,
                "error": db_error,
                "engine": connection.settings_dict.get("ENGINE", "unknown"),
            },
            "api_base_urls": {
                "backend": backend_base,
                "admin": f"{backend_base}/api/admin/",
                "public": f"{backend_base}/api/",
            },
        })


# ---------------------------------------------------------------------------
# Consistency Check
# ---------------------------------------------------------------------------
class AdminConsistencyCheckView(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        now = timezone.now()

        # Shops that are PUBLISHED but missing address or phone
        incomplete_shops = list(
            Shop.objects.filter(status=Shop.Status.PUBLISHED)
            .filter(models_q(address="") | models_q(phone=""))
            .values("id", "name", "address", "phone", "status")
        )

        # Shops that are DRAFT (not visible to customers)
        draft_shops = list(
            Shop.objects.filter(status=Shop.Status.DRAFT)
            .values("id", "name", "status", "created_at")
        )

        # Products with no shop (orphaned — should not be possible but worth checking)
        orphaned_products = list(
            Product.objects.filter(shop__isnull=True)
            .values("id", "name", "status")
        )

        # Published shops with zero published products
        from django.db.models import Count
        shops_no_products = list(
            Shop.objects.filter(status=Shop.Status.PUBLISHED)
            .annotate(pub_count=Count("products", filter=models_q(products__status="PUBLISHED")))
            .filter(pub_count=0)
            .values("id", "name", "pub_count")
        )

        return Response({
            "published_shops_missing_details": incomplete_shops,
            "draft_shops": draft_shops,
            "orphaned_products": orphaned_products,
            "published_shops_with_no_products": shops_no_products,
            "checked_at": now,
        })


# Tiny helper to avoid importing Q at module level and colliding with the name
def models_q(**kwargs):
    from django.db.models import Q
    return Q(**kwargs)
