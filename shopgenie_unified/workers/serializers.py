from rest_framework import serializers
from accounts.models import CustomUser


class WorkerSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="worker_name", read_only=True)
    phone = serializers.CharField(source="worker_phone", read_only=True)
    is_active = serializers.BooleanField(source="is_worker_active", read_only=True)
    created_at = serializers.DateTimeField(source="date_joined", read_only=True)
    last_login_at = serializers.DateTimeField(source="worker_last_login_at", read_only=True)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "name",
            "phone",
            "is_worker_active",
            "is_active",
            "can_view_invoices",
            "can_confirm_bills",
            "can_view_products",
            "can_manage_inventory",
            "permissions",
            "date_joined",
            "created_at",
            "last_login_at",
        ]
        read_only_fields = ["id", "date_joined"]

    def get_permissions(self, worker):
        return {
            "view_products": worker.can_view_products,
            "manage_inventory": worker.can_manage_inventory,
            "create_bills": worker.can_confirm_bills,
            "view_invoices": worker.can_view_invoices,
        }


class WorkerCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False, allow_blank=False)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    permissions = serializers.DictField(
        child=serializers.BooleanField(),
        required=False,
        default=dict,
    )
    username = serializers.CharField(max_length=150, required=False)
    email = serializers.EmailField(required=False)
    password = serializers.CharField(write_only=True, required=False, min_length=8)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    is_worker_active = serializers.BooleanField(required=False, default=True)
    can_view_invoices = serializers.BooleanField(required=False, default=True)
    can_confirm_bills = serializers.BooleanField(required=False, default=True)
    can_view_products = serializers.BooleanField(required=False, default=True)
    can_manage_inventory = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        shop = self.context.get("shop")
        if "name" in attrs:
            name = attrs["name"].strip()
            if not name:
                raise serializers.ValidationError({"name": "Name is required."})
            if shop and CustomUser.objects.filter(
                role=CustomUser.Role.SHOP_WORKER,
                assigned_shop=shop,
                worker_name__iexact=name,
            ).exists():
                raise serializers.ValidationError(
                    {"name": "A shopkeeper with this name already exists in this shop."}
                )
            allowed = {
                "view_products",
                "manage_inventory",
                "create_bills",
                "view_invoices",
            }
            unknown = set(attrs["permissions"]) - allowed
            if unknown:
                raise serializers.ValidationError(
                    {"permissions": f"Unknown permission(s): {', '.join(sorted(unknown))}"}
                )
            attrs["name"] = name
            return attrs

        missing = [field for field in ("username", "email", "password") if not attrs.get(field)]
        if missing:
            raise serializers.ValidationError(
                {field: "This field is required." for field in missing}
            )
        if CustomUser.objects.filter(username=attrs["username"]).exists():
            raise serializers.ValidationError({"username": "Username already taken."})
        if CustomUser.objects.filter(email=attrs["email"]).exists():
            raise serializers.ValidationError({"email": "Email already registered."})
        return attrs
