from uuid import UUID

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from jwt import PyJWKClient, PyJWKClientError
from jwt.exceptions import PyJWTError
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

from .email_verification import is_email_access_allowed
from .models import Profile, Shop

ALLOWED_SUPABASE_ALGORITHMS = {"ES256", "RS256", "EdDSA", "HS256"}


def can_link_legacy_account(user):
    return (
        user.is_active and not user.is_staff and not user.is_superuser
        and user.role in (user.Role.CUSTOMER, user.Role.SHOP_OWNER)
        and user.supabase_user_id is None and user.has_usable_password()
        and not Profile.objects.filter(user=user).exists()
    )


def link_legacy_account(user, subject, password):
    """Called under a row lock after verifying the Google subject and email."""
    if not can_link_legacy_account(user):
        raise PermissionDenied("Use your existing account sign-in method.")
    if not isinstance(password, str) or len(password) > 1024 or not user.check_password(password):
        raise PermissionDenied({
            "detail": "Enter the correct password for your existing ShopGenie account.",
            "code": "existing_owner_confirmation_required",
        })
    user.supabase_user_id = subject
    user.is_email_verified = True
    user.email_verification_required = False
    user.verified_at = user.verified_at or timezone.now()
    user.save(update_fields=["supabase_user_id", "is_email_verified", "email_verification_required", "verified_at"])
    if user.is_owner:
        Profile.objects.create(
            user=user, supabase_user_id=subject,
            full_name=" ".join(filter(None, (user.first_name, user.last_name))),
            phone_number=user.phone_number,
        )


class SupabaseJWTAuthentication(BaseAuthentication):
    _jwks_client = None

    def verified_identity(self, request):
        authorization = get_authorization_header(request).split()
        if not authorization or authorization[0].lower() != b"bearer":
            return None
        if len(authorization) != 2 or not settings.SUPABASE_URL:
            return None

        try:
            token = authorization[1].decode("ascii")
            unverified = jwt.decode(
                token,
                options={
                    "verify_signature": False,
                    "verify_aud": False,
                    "verify_exp": False,
                },
            )
        except (PyJWTError, UnicodeDecodeError):
            return None

        issuer = f"{settings.SUPABASE_URL}/auth/v1"
        if unverified.get("iss") != issuer:
            return None

        try:
            claims = self._decode_token(token, issuer)
            supabase_user_id = UUID(claims["sub"])
            email_claim = claims.get("email")
            if not isinstance(email_claim, str):
                raise ValueError("The token does not contain an email.")
            email = email_claim.strip().lower()
            if not email:
                raise ValueError("The token does not contain an email.")
        except (KeyError, TypeError, ValueError, PyJWTError, PyJWKClientError) as error:
            raise AuthenticationFailed("Invalid Supabase access token.") from error
        return supabase_user_id, email, claims

    @staticmethod
    def is_google_identity(claims):
        metadata = claims.get("app_metadata")
        if not isinstance(metadata, dict):
            return False
        providers = metadata.get("providers")
        methods = claims.get("amr")
        return metadata.get("provider") == "google" or (
            isinstance(providers, list) and "google" in providers
            and isinstance(methods, list)
            and any(isinstance(method, dict) and method.get("method") == "oauth"
                    for method in methods)
        )

    def authenticate(self, request):
        if not get_authorization_header(request).lower().startswith(b"bearer "):
            return None
        identity = self.verified_identity(request)
        if identity is None:
            return None
        supabase_user_id, email, claims = identity
        try:
            if self.is_google_identity(claims):
                user = get_user_model().objects.filter(
                    supabase_user_id=supabase_user_id,
                ).first()
                if user is None:
                    existing = get_user_model().objects.filter(email__iexact=email).first()
                    if existing and existing.is_owner and can_link_legacy_account(existing):
                        raise PermissionDenied({
                            "detail": "Confirm your existing Owner password to link Google.",
                            "code": "existing_owner_confirmation_required",
                        })
                    raise PermissionDenied({
                        "detail": "Complete owner registration or use your existing sign-in method.",
                        "code": "google_owner_registration_required",
                    })
                if (
                    user.email.casefold() != email.casefold()
                    or user.role not in (user.Role.CUSTOMER, user.Role.SHOP_OWNER)
                    or not user.is_active
                    or not user.is_email_verified
                    or user.is_staff
                    or user.is_superuser
                ):
                    raise PermissionDenied({
                        "detail": "This Google account cannot access ShopGenie Owner.",
                        "code": "google_owner_access_denied",
                    })
                if not user.is_owner:
                    raise PermissionDenied({
                        "detail": "Complete Owner registration to open a shop.",
                        "code": "google_owner_registration_required",
                    })
            else:
                user = self._get_or_create_user(supabase_user_id, email, claims)
        except IntegrityError as error:
            raise AuthenticationFailed(
                "The Supabase account conflicts with an existing profile."
            ) from error
        # Pending shops may complete onboarding and check their status. Only a
        # published shop can use the business APIs, including after suspension.
        route = request.resolver_match.url_name if request.resolver_match else None
        if route not in {"supabase-profile", "shop-my-shop", "shop-my-shop-resubmit"}:
            if not Shop.objects.filter(owner=user, status=Shop.Status.PUBLISHED).exists():
                raise PermissionDenied({
                    "detail": "Your shop needs admin approval before using business features.",
                    "code": "shop_approval_required",
                })
        return user, claims

    def _decode_token(self, token, issuer):
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if algorithm not in ALLOWED_SUPABASE_ALGORITHMS:
            raise AuthenticationFailed("Unsupported Supabase token algorithm.")

        if algorithm == "HS256":
            key = settings.SUPABASE_JWT_SECRET
            if not key:
                raise AuthenticationFailed("Supabase JWT verification is not configured.")
        else:
            if not settings.SUPABASE_JWKS_URL:
                raise AuthenticationFailed("Supabase JWKS verification is not configured.")
            if self._jwks_client is None:
                self._jwks_client = PyJWKClient(settings.SUPABASE_JWKS_URL)
            key = self._jwks_client.get_signing_key_from_jwt(token).key

        return jwt.decode(
            token,
            key,
            algorithms=[algorithm],
            audience="authenticated",
            issuer=issuer,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )

    @staticmethod
    @transaction.atomic
    def _get_or_create_user(supabase_user_id, email, claims):
        User = get_user_model()
        user = (
            User.objects.select_for_update()
            .filter(supabase_user_id=supabase_user_id)
            .first()
        )
        metadata = claims.get("user_metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        full_name = metadata.get("full_name", "")
        full_name = full_name.strip() if isinstance(full_name, str) else ""
        phone_number = metadata.get("phone_number", "")
        phone_number = phone_number.strip() if isinstance(phone_number, str) else ""
        shop_name = metadata.get("shop_name", "")
        shop_name = shop_name.strip() if isinstance(shop_name, str) else ""

        if user is None:
            user = (
                User.objects.select_for_update()
                .filter(email__iexact=email)
                .first()
            )
            if user is not None:
                raise AuthenticationFailed("Use verified Google sign-in and confirm your existing password.")
            else:
                first_name, _, last_name = full_name.partition(" ")
                user = User(
                    email=email,
                    username=f"supabase_{supabase_user_id.hex}",
                    first_name=first_name,
                    last_name=last_name,
                    role=User.Role.SHOP_OWNER,
                    supabase_user_id=supabase_user_id,
                    is_email_verified=True,
                    verified_at=timezone.now(),
                    email_verification_required=False,
                )
                user.set_unusable_password()
                user.save()
        if (user.email.casefold() != email.casefold() or not user.is_active
                or user.is_staff or user.is_superuser or not user.is_email_verified
                or user.role != User.Role.SHOP_OWNER):
            raise AuthenticationFailed("This email is not registered as a shop owner.")

        profile, _ = Profile.objects.get_or_create(
            supabase_user_id=supabase_user_id,
            defaults={
                "user": user,
                "full_name": full_name or " ".join(
                    part for part in (user.first_name, user.last_name) if part
                ),
                "phone_number": phone_number,
            },
        )
        if profile.user_id != user.pk:
            raise AuthenticationFailed("This Supabase account is linked to another profile.")

        if not hasattr(user, "owned_shop") and shop_name and not user.has_usable_password():
            Shop.objects.create(
                owner=user,
                name=shop_name,
                phone=phone_number,
                status=Shop.Status.PENDING,
            )
        return user

    def authenticate_header(self, request):
        return 'Bearer realm="api"'


class WorkerJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.is_worker:
            token_version = validated_token.get("worker_code_version")
            if (
                not user.is_worker_active
                or not user.assigned_shop_id
                or user.assigned_shop.status != Shop.Status.PUBLISHED
                or token_version is None
                or str(token_version) != str(user.worker_code_version)
            ):
                raise AuthenticationFailed("Shopkeeper access has been revoked. Sign in again.")
        elif user.is_owner and not user.is_superuser:
            raise AuthenticationFailed("Shop owner API requests require a Supabase access token.")
        elif not user.is_superuser and not is_email_access_allowed(user):
            raise AuthenticationFailed(
                {
                    "detail": "Please verify your email before using this account.",
                    "code": "email_verification_required",
                }
            )
        return user
