from rest_framework import serializers
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password
from django.db import models
from django.core.exceptions import ValidationError as DjangoValidationError
from accounts.models import CustomUser, Shop, Notification
from accounts.input_validation import (
    is_disposable_email,
    normalize_indian_phone,
    validate_person_or_shop_name,
)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(required=True)
    password = serializers.CharField(required=True, write_only=True)

    def validate(self, attrs):
        username = attrs.get("username")
        password = attrs.get("password")

        if not username or not password:
            raise serializers.ValidationError(
                "Username and password are required."
            )

        user = CustomUser.objects.filter(
            models.Q(username=username) | models.Q(email=username)
        ).first()

        if user is None or not check_password(password, user.password):
            raise serializers.ValidationError("Invalid credentials.")

        if not user.is_active:
            raise serializers.ValidationError("User account is inactive.")

        attrs["user"] = user
        return attrs


class PublicLoginSerializer(serializers.Serializer):
    username = serializers.CharField(required=True, trim_whitespace=True, max_length=254)
    password = serializers.CharField(required=True, write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(
        choices=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
        required=False,
    )

    def validate(self, attrs):
        identifier = attrs["username"]
        try:
            user = CustomUser.objects.get(
                models.Q(username__iexact=identifier) | models.Q(email__iexact=identifier)
            )
        except CustomUser.DoesNotExist:
            raise serializers.ValidationError("Invalid credentials.")

        if (
            not check_password(attrs["password"], user.password)
            or not user.is_active
            or user.role not in (CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER)
            or (attrs.get("role") and user.role != attrs["role"])
        ):
            raise serializers.ValidationError("Invalid credentials.")
        attrs["user"] = user
        return attrs


class RegistrationSerializer(serializers.Serializer):
    username = serializers.CharField(required=True, max_length=30, trim_whitespace=True)
    email = serializers.EmailField(required=True, max_length=254)
    password = serializers.CharField(required=True, write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(required=True, write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=60)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=60)

    def validate_username(self, value):
        if len(value) < 3 or not value[0].isalnum():
            raise serializers.ValidationError("Use 3 to 30 characters and start with a letter or number.")
        if any(not (character.isalnum() or character in "._-") for character in value):
            raise serializers.ValidationError("Use only letters, numbers, periods, underscores, and hyphens.")
        return value

    def validate_email(self, value):
        normalized = value.strip().lower()
        if is_disposable_email(normalized):
            raise serializers.ValidationError("Use a non-temporary email address.")
        return normalized

    def validate_first_name(self, value):
        return self._validate_optional_name(value)

    def validate_last_name(self, value):
        return self._validate_optional_name(value)

    @staticmethod
    def _validate_optional_name(value):
        if not value:
            return value
        try:
            return validate_person_or_shop_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate(self, attrs):
        if (
            "password_confirm" in attrs
            and attrs["password"] != attrs["password_confirm"]
        ):
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        candidate = CustomUser(
            username=attrs["username"],
            email=attrs["email"],
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": error.messages}) from error
        return attrs


class RegisterCustomerSerializer(RegistrationSerializer):
    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")
        return CustomUser.objects.create_user(
            **validated_data,
            password=password,
            role=CustomUser.Role.CUSTOMER,
            is_email_verified=False,
            email_verification_required=True,
        )


class RegisterOwnerSerializer(RegistrationSerializer):
    shop_name = serializers.CharField(required=True, max_length=60, trim_whitespace=True)
    phone_number = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=20,
    )

    def validate_shop_name(self, value):
        try:
            return validate_person_or_shop_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def validate_phone_number(self, value):
        if not value.strip():
            return ""
        try:
            return normalize_indian_phone(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")
        shop_name = validated_data.pop("shop_name")
        shop_phone = validated_data.pop("phone_number", "")
        user = CustomUser.objects.create_user(
            **validated_data,
            password=password,
            role=CustomUser.Role.SHOP_OWNER,
            is_email_verified=False,
            email_verification_required=True,
        )
        shop = Shop.objects.create(
            owner=user,
            name=shop_name,
            phone=shop_phone,
            status=Shop.Status.PENDING,
        )
        return user, shop


class VerifyEmailSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True, max_length=254)
    code = serializers.RegexField(r"^[0-9]{6}$", required=True, write_only=True)

    def validate_email(self, value):
        return value.strip().lower()


class ResendVerificationSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True, max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True, max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True, max_length=254)
    code = serializers.RegexField(r"^[0-9]{6}$", required=True, write_only=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        trim_whitespace=False,
    )
    password_confirm = serializers.CharField(
        required=True,
        write_only=True,
        trim_whitespace=False,
    )

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        if attrs["new_password"] != attrs["password_confirm"]:
            raise serializers.ValidationError(
                {"password_confirm": "Passwords do not match."}
            )
        return attrs


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "recipient",
            "title",
            "message",
            "notification_type",
            "is_read",
            "created_at",
        ]
        read_only_fields = ["id", "recipient", "created_at", "title", "message", "notification_type"]


class SupabaseProfileUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(required=False, max_length=150)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=30)
    shop_name = serializers.CharField(required=False, allow_blank=False, max_length=200)
    shop_category = serializers.CharField(required=False, max_length=100)
    shop_address = serializers.CharField(required=False, allow_blank=True)
    pincode = serializers.RegexField(r"^[0-9]{6}$", required=False)
