from datetime import timedelta
import logging
import secrets
import string

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework import mixins, viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from .serializers import (
    LoginSerializer,
    PublicLoginSerializer,
    RegisterCustomerSerializer,
    RegisterOwnerSerializer,
    NotificationSerializer,
    VerifyEmailSerializer,
    ResendVerificationSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    SupabaseProfileUpdateSerializer,
)
from .models import CustomUser, Profile, Shop, Notification
from django.db import IntegrityError, transaction
from .authentication import SupabaseJWTAuthentication, can_link_legacy_account, link_legacy_account
from customer_activity.authentication import confirmed_google_identity, is_personal_account
from customer_activity.models import CustomerPresentationProfile
from .input_validation import normalize_indian_phone, validate_person_or_shop_name
from .email_verification import (
    is_email_access_allowed,
    reset_password_with_code,
    send_password_reset_code,
    send_verification_code,
    verify_email_code,
)
from .throttles import (
    LoginThrottle,
    LoginEmailThrottle,
    RegistrationThrottle,
    RegistrationEmailThrottle,
    VerificationThrottle,
    VerificationEmailThrottle,
    VerificationResendThrottle,
    VerificationResendEmailThrottle,
    PasswordResetThrottle,
    PasswordResetEmailThrottle,
    WorkerLoginThrottle,
)


logger = logging.getLogger(__name__)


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
        "is_email_verified": user.is_email_verified,
        "email_verification_required": user.email_verification_required,
        "shop_category": shop.category if shop else None,
        "shop_address": shop.address if shop else None,
        "pincode": shop.pincode if shop else None,
        "is_active": user.is_active and (not user.is_worker or user.is_worker_active),
        "permissions": permissions_payload,
        "date_joined": user.date_joined,
        "last_login_at": user.worker_last_login_at if user.is_worker else user.last_login,
    }


def _worker_access_code():
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(10))


def _record_public_auth_event(request, action, result, role="UNKNOWN"):
    from admin_panel.models import log_admin_action

    log_admin_action(
        actor_email="anonymous",
        actor_role="UNKNOWN",
        action=action,
        target_model="CustomUser",
        details={"result": result, "role": role},
        ip_address=request.META.get("REMOTE_ADDR"),
    )


def _registration_conflict(data, role):
    from django.db.models import Q

    conflict_query = Q(email__iexact=data["email"]) | Q(username__iexact=data["username"])
    return CustomUser.objects.filter(conflict_query).exists()


def _complete_registration(request, serializer_class, role):
    serializer = serializer_class(data=request.data)
    if not serializer.is_valid():
        _record_public_auth_event(request, "REGISTRATION", "validation_rejected", role)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    data = serializer.validated_data
    response = Response(
        {"detail": "If registration can be completed, check your inbox for a verification code."},
        status=status.HTTP_202_ACCEPTED,
    )
    if _registration_conflict(data, role):
        _record_public_auth_event(request, "REGISTRATION", "conflict", role)
        return response

    try:
        with transaction.atomic():
            created = serializer.save()
    except IntegrityError:
        if not _registration_conflict(data, role):
            raise
        _record_public_auth_event(request, "REGISTRATION", "conflict", role)
        return response

    user = created[0] if isinstance(created, tuple) else created
    if not send_verification_code(user):
        _record_public_auth_event(request, "REGISTRATION_EMAIL", "delivery_failed", role)
    _record_public_auth_event(request, "REGISTRATION", "created", role)
    return response


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle, LoginEmailThrottle]

    def post(self, request):
        serializer = PublicLoginSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            _record_public_auth_event(request, "PUBLIC_LOGIN", "rejected", request.data.get("role", "UNKNOWN"))
            return Response(
                {
                    "detail": (
                        "Invalid credentials or account unavailable. "
                        "If you recently registered, check your inbox for a verification code."
                    )
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        user = serializer.validated_data["user"]
        if not user.is_superuser and not is_email_access_allowed(user):
            _record_public_auth_event(request, "PUBLIC_LOGIN", "verification_required", user.role)
            return Response(
                {
                    "detail": "Please verify your email before signing in.",
                    "code": "email_verification_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        refresh = RefreshToken.for_user(user)
        _record_public_auth_event(request, "PUBLIC_LOGIN", "success", user.role)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "role": user.role,
                    "phone_number": user.owned_shop.phone if user.is_owner and hasattr(user, "owned_shop") else "",
                    "is_email_verified": user.is_email_verified,
                    "email_verification_required": user.email_verification_required,
                },
            },
            status=status.HTTP_200_OK,
        )


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(_profile_payload(request.user))


class SupabaseProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_authenticators(self):
        if self.request.method == "POST":
            return []
        return super().get_authenticators()

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return super().get_permissions()

    def get_throttles(self):
        if self.request.method == "POST":
            return [LoginThrottle()]
        return super().get_throttles()

    def post(self, request):
        authenticator = SupabaseJWTAuthentication()
        identity = authenticator.verified_identity(request)
        if identity is None or not authenticator.is_google_identity(identity[2]):
            raise PermissionDenied("Verified Google sign-in is required.")
        subject, email, _ = identity

        if not isinstance(request.data, dict) or (
            "existing_password" not in request.data
            and not all(request.data.get(field) for field in ("full_name", "shop_name", "phone_number"))
        ):
            raise ValidationError({"detail": "Name, shop name and phone number are required."})
        if not self._google_email_confirmed(subject, email):
            raise PermissionDenied("Your Google email could not be verified.")

        try:
            with transaction.atomic():
                user = CustomUser.objects.select_for_update().filter(supabase_user_id=subject).first()
                if user is not None:
                    if not is_personal_account(user) or user.email.casefold() != email:
                        raise PermissionDenied("Use your existing account sign-in method.")
                    if user.is_owner:
                        profile = Profile.objects.filter(user=user, supabase_user_id=subject).first()
                        if not profile:
                            raise PermissionDenied("A verified Owner profile is required.")
                        return Response(self._payload(profile))
                    if hasattr(user, "owned_shop") or Profile.objects.filter(user=user).exists():
                        raise PermissionDenied("This account already has business records.")
                else:
                    existing = CustomUser.objects.select_for_update().filter(email__iexact=email).first()
                    if existing is not None:
                        if not existing.is_owner or not can_link_legacy_account(existing):
                            raise PermissionDenied("Use your existing account sign-in method.")
                        link_legacy_account(existing, subject, request.data.get("existing_password"))
                        return Response(self._payload(existing.supabase_profile))

                serializer = SupabaseProfileUpdateSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                data = serializer.validated_data
                if not all(data.get(field) for field in ("full_name", "shop_name", "phone_number")):
                    raise ValidationError({"detail": "Name, shop name and phone number are required."})
                try:
                    full_name = validate_person_or_shop_name(data["full_name"])
                    shop_name = validate_person_or_shop_name(data["shop_name"])
                    phone = normalize_indian_phone(data["phone_number"])
                except DjangoValidationError as error:
                    raise ValidationError(error.messages) from error

                if CustomUser.objects.filter(role=CustomUser.Role.SHOP_OWNER, phone_number=phone).exists():
                    raise ValidationError({"phone_number": ["This mobile number is already registered to an Owner account."]})
                first_name, _, last_name = full_name.partition(" ")
                if user is None:
                    user = CustomUser.objects.create_user(
                        email=email, username=f"supabase_{subject.hex}", first_name=first_name,
                        last_name=last_name, role=CustomUser.Role.SHOP_OWNER,
                        supabase_user_id=subject, is_email_verified=True,
                        verified_at=timezone.now(), phone_number=phone,
                    )
                else:
                    # Customer activity stays attached to this same primary key.
                    CustomerPresentationProfile.objects.get_or_create(
                        account=user,
                        defaults={
                            "full_name": " ".join(filter(None, (user.first_name, user.last_name))),
                            "phone_number": user.phone_number,
                        },
                    )
                    user.role = CustomUser.Role.SHOP_OWNER
                    user.first_name, user.last_name = first_name, last_name
                    user.phone_number = phone
                    user.save(update_fields=["role", "first_name", "last_name", "phone_number"])
                profile = Profile.objects.create(
                    user=user, supabase_user_id=subject, full_name=full_name, phone_number=phone,
                )
                Shop.objects.create(owner=user, name=shop_name, phone=phone, status=Shop.Status.PENDING)
        except IntegrityError as error:
            cause = error.__cause__
            diagnostics = getattr(cause, "diag", None)
            logger.warning(
                "Google owner registration integrity failure: sqlstate=%s table=%s constraint=%s column=%s",
                getattr(cause, "sqlstate", None),
                getattr(diagnostics, "table_name", None),
                getattr(diagnostics, "constraint_name", None),
                getattr(diagnostics, "column_name", None),
            )
            if getattr(diagnostics, "constraint_name", None) == "unique_account_phone_per_role":
                raise ValidationError({
                    "phone_number": ["This mobile number is already registered to an Owner account."],
                }) from error
            raise PermissionDenied("Use your existing account sign-in method.") from error
        return Response(self._payload(profile), status=status.HTTP_201_CREATED)

    @staticmethod
    def _google_email_confirmed(subject, email):
        return confirmed_google_identity(subject, email)

    @staticmethod
    def _payload(profile):
        user = profile.user
        payload = _profile_payload(user)
        shop = user.effective_shop
        payload.update(
            {
                "supabase_user_id": str(profile.supabase_user_id),
                "name": profile.full_name,
                "owner_name": profile.full_name,
                "phone_number": profile.phone_number or payload["phone_number"],
                "shop_name": shop.name if shop else "",
                "shop_category": shop.category if shop else "",
                "shop_address": shop.address if shop else "",
                "pincode": shop.pincode if shop else "",
                "is_verified": user.is_email_verified,
            }
        )
        return payload

    def get(self, request):
        try:
            profile = Profile.objects.select_related("user").get(user=request.user)
        except Profile.DoesNotExist as error:
            raise PermissionDenied("A Supabase profile is required.") from error
        return Response(self._payload(profile))

    def put(self, request):
        try:
            profile = Profile.objects.select_related("user").get(user=request.user)
        except Profile.DoesNotExist as error:
            raise PermissionDenied("A Supabase profile is required.") from error
        serializer = SupabaseProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = profile.user

        with transaction.atomic():
            if "full_name" in data:
                full_name = data["full_name"].strip()
                profile.full_name = full_name
                user.first_name, _, user.last_name = full_name.partition(" ")
                user.save(update_fields=["first_name", "last_name"])
            if "phone_number" in data:
                profile.phone_number = data["phone_number"].strip()

            shop = Shop.objects.filter(owner=user).first()
            shop_fields = {
                "shop_name": "name",
                "shop_category": "category",
                "shop_address": "address",
                "pincode": "pincode",
            }
            if shop is None and "shop_name" in data:
                shop = Shop(owner=user, name=data["shop_name"])
            if shop is not None:
                from shops.storefront import apply_owner_edits
                changes = {field: data[key] for key, field in shop_fields.items() if key in data}
                if "phone_number" in data:
                    changes["phone"] = data["phone_number"].strip()
                if not shop.pk:
                    shop.save()
                apply_owner_edits(shop, changes)

            profile.save()

        profile.refresh_from_db()
        return Response(self._payload(profile))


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
            user = CustomUser.objects.get(pk=token["user_id"])
            if not is_email_access_allowed(user):
                raise TokenError("Email verification required.")
            access_token = str(token.access_token)

            return Response(
                {"access": access_token, "refresh": refresh_token},
                status=status.HTTP_200_OK,
            )
        except (TokenError, CustomUser.DoesNotExist, KeyError):
            return Response(
                {"detail": "Invalid or expired token."}, status=status.HTTP_401_UNAUTHORIZED
            )


class RegisterCustomerView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RegistrationThrottle, RegistrationEmailThrottle]

    def post(self, request):
        return _complete_registration(request, RegisterCustomerSerializer, CustomUser.Role.CUSTOMER)


class RegisterOwnerView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RegistrationThrottle, RegistrationEmailThrottle]

    def post(self, request):
        return _complete_registration(request, RegisterOwnerSerializer, CustomUser.Role.SHOP_OWNER)


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [VerificationThrottle, VerificationEmailThrottle]

    def post(self, request):
        serializer = VerifyEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": "The verification code is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        valid = verify_email_code(
            serializer.validated_data["email"],
            serializer.validated_data["code"],
        )
        _record_public_auth_event(request, "EMAIL_VERIFICATION", "success" if valid else "rejected")
        if not valid:
            return Response(
                {"detail": "The verification code is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"detail": "Email verified. You can now sign in."}, status=status.HTTP_200_OK)


class ResendVerificationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [VerificationResendThrottle, VerificationResendEmailThrottle]

    def post(self, request):
        serializer = ResendVerificationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": "If the account is eligible, a verification email will be sent."},
                status=status.HTTP_202_ACCEPTED,
            )

        user = CustomUser.objects.filter(
            email__iexact=serializer.validated_data["email"],
            role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
            is_active=True,
            is_email_verified=False,
        ).first()
        if user is not None and not send_verification_code(user):
            _record_public_auth_event(request, "EMAIL_VERIFICATION_RESEND", "delivery_failed", user.role)
        else:
            _record_public_auth_event(
                request,
                "EMAIL_VERIFICATION_RESEND",
                "requested",
                user.role if user is not None else "UNKNOWN",
            )
        return Response(
            {"detail": "If the account is eligible, a verification email will be sent."},
            status=status.HTTP_202_ACCEPTED,
        )


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetThrottle, PasswordResetEmailThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": "If the account is eligible, a password reset code will be sent."},
                status=status.HTTP_202_ACCEPTED,
            )
        user = CustomUser.objects.filter(
            email__iexact=serializer.validated_data["email"],
            role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
            is_active=True,
        ).first()
        if user is not None:
            sent = send_password_reset_code(user)
            _record_public_auth_event(
                request,
                "PASSWORD_RESET_REQUEST",
                "sent" if sent else "not_sent",
                user.role,
            )
        else:
            _record_public_auth_event(
                request,
                "PASSWORD_RESET_REQUEST",
                "not_eligible",
            )
        return Response(
            {"detail": "If the account is eligible, a password reset code will be sent."},
            status=status.HTTP_202_ACCEPTED,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [VerificationThrottle, VerificationEmailThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": "The reset code is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        valid, password_errors = reset_password_with_code(
            serializer.validated_data["email"],
            serializer.validated_data["code"],
            serializer.validated_data["new_password"],
        )
        if password_errors:
            return Response(
                {"new_password": password_errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _record_public_auth_event(
            request,
            "PASSWORD_RESET_CONFIRM",
            "success" if valid else "rejected",
        )
        if not valid:
            return Response(
                {"detail": "The reset code is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {"detail": "Password reset complete. You can now sign in."},
            status=status.HTTP_200_OK,
        )


class NotificationViewSet(mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.ReadOnlyModelViewSet):
    http_method_names = ["get", "patch", "post", "delete", "head", "options"]
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user).exclude(notification_type__startswith="CUSTOMER_")
        unread = self.request.query_params.get("unread_only")
        if unread and unread.lower() in ("true", "1", "t"):
            qs = qs.filter(is_read=False)
        return qs

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({"status": "all_marked_read"})
