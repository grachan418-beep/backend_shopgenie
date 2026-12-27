import secrets
import string
import uuid

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import CustomUser
from .serializers import WorkerCreateSerializer, WorkerSerializer


def _owner_shop(user):
    return getattr(user, "owned_shop", None) if user.is_owner else None


def _new_access_code():
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(10))


def _worker_response(worker, code=None):
    data = WorkerSerializer(worker).data
    if code is None:
        return data
    return {**data, "worker": data, "code": code}


class WorkerViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def _require_owner(self, request):
        if not request.user.is_owner:
            raise PermissionDenied("Only shop owners can manage shopkeepers.")
        shop = _owner_shop(request.user)
        if shop is None:
            raise PermissionDenied("No authorized shop")
        return shop

    def list(self, request):
        shop = self._require_owner(request)
        workers = CustomUser.objects.filter(
            role=CustomUser.Role.SHOP_WORKER,
            assigned_shop=shop,
        ).order_by("-date_joined")
        return Response(WorkerSerializer(workers, many=True).data)

    def retrieve(self, request, pk=None):
        shop = self._require_owner(request)
        worker = self._get_worker(shop, pk)
        return Response(_worker_response(worker))

    def _get_worker(self, shop, pk):
        try:
            return CustomUser.objects.get(
                pk=pk,
                role=CustomUser.Role.SHOP_WORKER,
                assigned_shop=shop,
            )
        except CustomUser.DoesNotExist as error:
            raise ValidationError({"detail": "Worker not found"}) from error

    def create(self, request):
        shop = self._require_owner(request)
        serializer = WorkerCreateSerializer(
            data=request.data,
            context={"shop": shop},
        )
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        try:
            with transaction.atomic():
                if "name" in validated:
                    code = _new_access_code()
                    user_key = uuid.uuid4().hex
                    requested_permissions = validated.get("permissions", {})
                    worker = CustomUser.objects.create_user(
                        email=f"worker-{user_key}@workers.shopgenie.invalid",
                        username=f"worker_{user_key}",
                        password=secrets.token_urlsafe(32),
                        first_name=validated["name"][:150],
                        role=CustomUser.Role.SHOP_WORKER,
                        assigned_shop=shop,
                        is_worker_active=True,
                        can_view_invoices=requested_permissions.get(
                            "view_invoices", False
                        ),
                        can_confirm_bills=requested_permissions.get(
                            "create_bills", False
                        ),
                        can_view_products=requested_permissions.get(
                            "view_products", False
                        ),
                        can_manage_inventory=requested_permissions.get(
                            "manage_inventory", False
                        ),
                        worker_name=validated["name"],
                        worker_phone=validated.get("phone", "").strip(),
                        worker_code_hash=make_password(code),
                    )
                    return Response(
                        _worker_response(worker, code),
                        status=status.HTTP_201_CREATED,
                    )

                worker = CustomUser.objects.create_user(
                    email=validated["email"],
                    username=validated["username"],
                    password=validated["password"],
                    first_name=validated.get("first_name", ""),
                    last_name=validated.get("last_name", ""),
                    role=CustomUser.Role.SHOP_WORKER,
                    assigned_shop=shop,
                    is_worker_active=validated.get("is_worker_active", True),
                    can_view_invoices=validated.get("can_view_invoices", True),
                    can_confirm_bills=validated.get("can_confirm_bills", True),
                    can_view_products=validated.get("can_view_products", True),
                    can_manage_inventory=validated.get("can_manage_inventory", True),
                    worker_name=(
                        f'{validated.get("first_name", "")} '
                        f'{validated.get("last_name", "")}'
                    ).strip(),
                )
        except IntegrityError as error:
            raise ValidationError(
                {"name": "A shopkeeper with this name already exists in this shop."}
            ) from error
        return Response(_worker_response(worker), status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        shop = self._require_owner(request)
        worker = self._get_worker(shop, pk)
        data = request.data
        if "name" in data:
            name = data["name"].strip() if isinstance(data["name"], str) else ""
            if not name:
                raise ValidationError({"name": "Name is required."})
            if CustomUser.objects.filter(
                role=CustomUser.Role.SHOP_WORKER,
                assigned_shop=shop,
                worker_name__iexact=name,
            ).exclude(pk=worker.pk).exists():
                raise ValidationError(
                    {"name": "A shopkeeper with this name already exists in this shop."}
                )
            worker.worker_name = name
            worker.first_name = name[:150]
        if "phone" in data:
            worker.worker_phone = str(data["phone"]).strip()
        if "permissions" in data:
            permissions_data = data["permissions"]
            if not isinstance(permissions_data, dict):
                raise ValidationError({"permissions": "Expected an object."})
            permission_fields = {
                "view_products": "can_view_products",
                "manage_inventory": "can_manage_inventory",
                "create_bills": "can_confirm_bills",
                "view_invoices": "can_view_invoices",
            }
            unknown = set(permissions_data) - set(permission_fields)
            if unknown:
                raise ValidationError(
                    {"permissions": f"Unknown permission(s): {', '.join(sorted(unknown))}"}
                )
            for key, field in permission_fields.items():
                if key in permissions_data:
                    if not isinstance(permissions_data[key], bool):
                        raise ValidationError({key: "Expected a boolean."})
                    setattr(worker, field, permissions_data[key])

        allowed_fields = {
            "first_name",
            "last_name",
            "can_view_invoices",
            "can_confirm_bills",
            "can_view_products",
            "can_manage_inventory",
        }
        for field in allowed_fields:
            if field in data:
                setattr(worker, field, data[field])
        if "is_active" in data or "is_worker_active" in data:
            is_active = data.get("is_active", data.get("is_worker_active"))
            if not isinstance(is_active, bool):
                raise ValidationError({"is_active": "Expected a boolean."})
            if worker.is_worker_active and not is_active:
                worker.worker_code_version += 1
            worker.is_worker_active = is_active
        worker.save()
        return Response(_worker_response(worker))

    def destroy(self, request, pk=None):
        shop = self._require_owner(request)
        self._get_worker(shop, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="regenerate-code")
    def regenerate_code(self, request, pk=None):
        shop = self._require_owner(request)
        worker = self._get_worker(shop, pk)
        if not worker.is_worker_active:
            raise ValidationError(
                {"detail": "Activate the shopkeeper before generating a new code."}
            )
        code = _new_access_code()
        worker.worker_code_hash = make_password(code)
        worker.worker_code_version += 1
        worker.worker_failed_attempts = 0
        worker.worker_locked_until = None
        worker.save(
            update_fields=[
                "worker_code_hash",
                "worker_code_version",
                "worker_failed_attempts",
                "worker_locked_until",
            ]
        )
        return Response(_worker_response(worker, code))
