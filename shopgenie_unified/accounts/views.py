from datetime import timedelta
import secrets
import string

from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from .serializers import (
    LoginSerializer,
    RegisterCustomerSerializer,
    RegisterOwnerSerializer,
    NotificationSerializer,
)
from .models import CustomUser, Shop, Notification
from django.db import transaction
from .throttles import WorkerLoginThrottle


def _profile_payload(user):
    shop = user.effective_shop
    permissions_payload = {}
    if user.is_worker:
        permissions_payload = {
            "view_products": user.can_view_products,
            "manage_inventory": user.can_manage_inventory,
            "create_bills": user.can_confirm_bills,
            "view_invoices": user.can_view_invoices,
        }
    return {
        "id": user.id,
        "username": user.worker_name or user.username,
        "email": user.email,
        "role": user.role,
        "shop_id": shop.id if shop else None,
        "shop_name": shop.name if shop else None,
        "phone_number": user.worker_phone if user.is_worker else shop.phone if shop else "",
        "shop_category": shop.category if shop else None,
        "shop_address": shop.address if shop else None,
        "is_active": user.is_active and (not user.is_worker or user.is_worker_active),
        "permissions": permissions_payload,
        "date_joined": user.date_joined,
        "last_login_at": user.worker_last_login_at if user.is_worker else user.last_login,
    }


def _worker_access_code():
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(10))


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "role": user.role,
                },
            },
            status=status.HTTP_200_OK,
        )


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(_profile_payload(request.user))


class WorkerLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [WorkerLoginThrottle]

    def post(self, request):
        name = request.data.get("name")
        code = request.data.get("code")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError({"name": "Shopkeeper name is required."})
        if not isinstance(code, str) or not code.strip():
            raise ValidationError({"code": "Access code is required."})
        if len(name.strip()) > 150 or len(code.strip()) > 128:
            raise ValidationError({"detail": "Invalid shopkeeper credentials."})

        candidates = CustomUser.objects.filter(
            role=CustomUser.Role.SHOP_WORKER,
            worker_name__iexact=name.strip(),
            is_active=True,
        ).select_related("assigned_shop")
        now = timezone.now()
        matching_worker = None
        for worker in candidates:
            if worker.worker_locked_until and worker.worker_locked_until > now:
                continue
            if worker.worker_code_hash and check_password(code.strip(), worker.worker_code_hash):
                if worker.is_worker_active and worker.assigned_shop_id is not None:
                    matching_worker = worker
                    break

        if matching_worker is None:
            for worker in candidates:
                if worker.worker_locked_until and worker.worker_locked_until > now:
                    continue
                worker.worker_failed_attempts += 1
                if worker.worker_failed_attempts >= 5:
                    worker.worker_failed_attempts = 0
                    worker.worker_locked_until = now + timedelta(minutes=5)
                worker.save(update_fields=["worker_failed_attempts", "worker_locked_until"])
            return Response(
                {"detail": "Shopkeeper name or access code is incorrect."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        matching_worker.worker_failed_attempts = 0
        matching_worker.worker_locked_until = None
        matching_worker.worker_last_login_at = now
        matching_worker.save(
            update_fields=[
                "worker_failed_attempts",
                "worker_locked_until",
                "worker_last_login_at",
            ]
        )
        refresh = RefreshToken.for_user(matching_worker)
        refresh["worker_code_version"] = matching_worker.worker_code_version
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": _profile_payload(matching_worker),
            },
            status=status.HTTP_200_OK,
        )


class RefreshTokenView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"error": "Refresh token is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            token = RefreshToken(refresh_token)
            access_token = str(token.access_token)

            return Response(
                {"access": access_token, "refresh": refresh_token},
                status=status.HTTP_200_OK,
            )
        except TokenError:
            return Response(
                {"error": "Invalid refresh token"}, status=status.HTTP_401_UNAUTHORIZED
            )


class RegisterCustomerView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterCustomerSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        user = serializer.save()
        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "role": user.role,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class RegisterOwnerView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterOwnerSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        user, shop = serializer.save()
        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "role": user.role,
                },
                "shop": {
                    "id": shop.id,
                    "name": shop.name,
                    "status": shop.status,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user)
        unread = self.request.query_params.get("unread_only")
        if unread and unread.lower() in ("true", "1", "t"):
            qs = qs.filter(is_read=False)
        return qs

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        return Response({"status": "all_marked_read"})
