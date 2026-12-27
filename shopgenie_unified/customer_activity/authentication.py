import base64
import hashlib
import re
import secrets
from collections.abc import Mapping
from types import SimpleNamespace
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from rest_framework import permissions
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import SupabaseJWTAuthentication, can_link_legacy_account, link_legacy_account
from accounts.input_validation import validate_person_or_shop_name
from accounts.models import CustomUser, Profile
from accounts.throttles import LoginThrottle

from .models import CustomerPresentationProfile


SESSION_SALT = "shopgenie.customer.session.v1"
SESSION_AGE = 12 * 60 * 60
LINK_SALT = "shopgenie.customer.link.v1"


def customer_session(user):
    return signing.dumps({"account": user.pk, "subject": str(user.supabase_user_id)}, salt=SESSION_SALT)


def is_personal_account(user):
    return user.is_active and user.is_email_verified and not (user.is_staff or user.is_superuser) and (
        user.role in (CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER)
    )


class CustomerSessionAuthentication(BaseAuthentication):
    """Customer credentials have their own scheme and never authenticate owner routes."""

    def authenticate_header(self, request):
        return "Customer"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != b"customer":
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Invalid Customer session.")
        try:
            payload = signing.loads(parts[1].decode("ascii"), salt=SESSION_SALT, max_age=SESSION_AGE)
            user = CustomUser.objects.get(pk=payload["account"], supabase_user_id=payload["subject"])
        except (UnicodeError, signing.BadSignature, KeyError, ValueError, CustomUser.DoesNotExist) as exc:
            raise AuthenticationFailed("Invalid or expired Customer session.") from exc
        if not is_personal_account(user):
            raise AuthenticationFailed("This account cannot access Customer features.")
        return user, payload


def confirmed_google_identity(subject, email):
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM auth.users AS u
                JOIN auth.identities AS i ON i.user_id = u.id AND i.provider = 'google'
                WHERE u.id = %s AND lower(u.email) = %s AND u.email_confirmed_at IS NOT NULL
            )
            """,
            [subject, email],
        )
        return cursor.fetchone()[0]


def account_payload(user):
    name = " ".join(filter(None, (user.first_name, user.last_name)))
    phone = user.phone_number
    if user.is_owner:
        customer_profile = CustomerPresentationProfile.objects.filter(account=user).first()
        if customer_profile:
            name = customer_profile.full_name
            phone = customer_profile.phone_number
        else:
            owner_profile = Profile.objects.filter(user=user).first()
            name = (owner_profile.full_name if owner_profile else "") or name
            phone = ""
    return {
        "id": user.pk,
        "username": user.username,
        "email": user.email,
        "full_name": name or stored_google_display_name(user),
        "phone_number": phone,
        "profile_editable": True,
    }


def stored_google_display_name(user):
    if connection.vendor != "postgresql" or not user.supabase_user_id:
        return ""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('auth.identities')")
        if cursor.fetchone()[0] is None:
            return ""
        cursor.execute(
            """
            SELECT to_jsonb(i)->'identity_data'
            FROM auth.identities i
            WHERE i.user_id = %s AND i.provider = 'google'
            LIMIT 1
            """,
            [user.supabase_user_id],
        )
        row = cursor.fetchone()
    return google_display_name({"user_metadata": row[0]}) if row else ""


def google_display_name(claims):
    metadata = claims.get("user_metadata")
    if not isinstance(metadata, dict):
        return ""
    for field in ("full_name", "name"):
        value = metadata.get(field)
        if isinstance(value, str):
            try:
                return validate_person_or_shop_name(value)
            except DjangoValidationError:
                continue
    return ""


class CustomerGoogleSessionView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        if isinstance(request.data, Mapping) and "link_challenge" in request.data:
            return self._confirm_link(request)
        google_request = self._exchange_code(request.data)
        authenticator = SupabaseJWTAuthentication()
        identity = authenticator.verified_identity(google_request)
        if identity is None or not authenticator.is_google_identity(identity[2]):
            raise PermissionDenied("Verified Google sign-in is required.")
        subject, email, claims = identity
        try:
            validate_email(email)
        except DjangoValidationError as exc:
            raise PermissionDenied("Your Google email could not be verified.") from exc
        if not confirmed_google_identity(subject, email):
            raise PermissionDenied("Your Google email could not be verified.")
        try:
            with transaction.atomic():
                user = CustomUser.objects.select_for_update().filter(supabase_user_id=subject).first()
                if user is None:
                    existing = CustomUser.objects.select_for_update().filter(email__iexact=email).first()
                    if existing is not None:
                        if can_link_legacy_account(existing):
                            # Only issue a short-lived proof on a secure connection.
                            if request.is_secure():
                                challenge = signing.dumps({
                                    "account": existing.pk, "subject": str(subject),
                                    "email": email, "name": google_display_name(claims),
                                }, salt=LINK_SALT)
                                return Response(
                                    {"code": "account_link_required", "link_challenge": challenge},
                                    status=403, headers={"Cache-Control": "no-store"},
                                )
                            if existing.is_owner:
                                raise PermissionDenied({
                                    "detail": "Confirm your existing Owner password in the Owner app.",
                                    "code": "existing_owner_link_required",
                                })
                        raise PermissionDenied("This email is already registered with another sign-in identity.")
                    user = CustomUser.objects.create_user(
                        email=email,
                        username=f"customer_{subject.hex}",
                        password=None,
                        role=CustomUser.Role.CUSTOMER,
                        supabase_user_id=subject,
                        is_email_verified=True,
                        verified_at=timezone.now(),
                    )
                if not is_personal_account(user) or user.email.casefold() != email.casefold():
                    raise PermissionDenied("This account cannot access Customer features.")
                if user.role == CustomUser.Role.CUSTOMER and not (user.first_name or user.last_name):
                    name = google_display_name(claims)
                    if name:
                        user.first_name, _, user.last_name = name.partition(" ")
                        user.save(update_fields=["first_name", "last_name"])
                elif user.is_owner:
                    self._ensure_customer_profile(user, google_display_name(claims))
        except IntegrityError as exc:
            raise PermissionDenied("This identity could not be linked. Please retry.") from exc
        return self._session_response(user)

    @staticmethod
    def _ensure_customer_profile(user, name):
        CustomerPresentationProfile.objects.get_or_create(
            account=user, defaults={"full_name": name or account_payload(user)["full_name"][:60]},
        )

    @staticmethod
    def _session_response(user):
        response = Response({"access": customer_session(user), "user": account_payload(user)})
        response["Cache-Control"] = "no-store"
        return response

    @transaction.atomic
    def _confirm_link(self, request):
        if not request.is_secure():
            raise PermissionDenied("Account linking requires HTTPS.")
        try:
            proof = signing.loads(request.data["link_challenge"], salt=LINK_SALT, max_age=300)
            user = CustomUser.objects.select_for_update().get(pk=proof["account"], email__iexact=proof["email"])
        except (signing.BadSignature, TypeError, ValueError, CustomUser.DoesNotExist) as exc:
            raise PermissionDenied("Start Google sign-in again.") from exc
        if not confirmed_google_identity(proof["subject"], proof["email"]):
            raise PermissionDenied("Your Google identity could not be verified.")
        try:
            link_legacy_account(user, proof["subject"], request.data.get("existing_password"))
        except IntegrityError as exc:
            raise PermissionDenied("This identity could not be linked. Please retry.") from exc
        if user.is_owner:
            self._ensure_customer_profile(user, proof["name"])
        return self._session_response(user)

    @staticmethod
    def _exchange_code(data):
        if not isinstance(data, Mapping):
            raise ValidationError("Expected a JSON object.")
        code, verifier = data.get("code"), data.get("verifier")
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,256}", code):
            raise ValidationError({"code": "Invalid authorization code."})
        if not isinstance(verifier, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
            raise ValidationError({"verifier": "Invalid authorization verifier."})
        if not settings.SUPABASE_URL or not settings.CUSTOMER_OAUTH_SUPABASE_KEY:
            raise PermissionDenied("Customer Google sign-in is not configured.")
        try:
            result = requests.post(
                f"{settings.SUPABASE_URL}/auth/v1/token",
                params={"grant_type": "pkce"},
                headers={"apikey": settings.CUSTOMER_OAUTH_SUPABASE_KEY},
                json={"auth_code": code, "code_verifier": verifier},
                timeout=8,
            )
            result.raise_for_status()
            token = result.json()["access_token"]
            if not isinstance(token, str) or not token:
                raise ValueError("Missing token")
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise PermissionDenied("Google sign-in expired or could not be completed.") from exc
        # DRF reads request.headers. Keep META for older DRF versions.
        bearer = f"Bearer {token}"
        return SimpleNamespace(headers={"authorization": bearer}, META={"HTTP_AUTHORIZATION": bearer})


class CustomerGoogleStartView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        if not isinstance(request.data, Mapping):
            raise ValidationError("Expected a JSON object.")
        redirect = request.data.get("redirect")
        if not isinstance(redirect, str) or redirect not in settings.CUSTOMER_OAUTH_REDIRECTS:
            raise ValidationError({"redirect": "Customer sign-in redirect is not allowed."})
        if not settings.SUPABASE_URL or not settings.CUSTOMER_OAUTH_SUPABASE_KEY:
            raise PermissionDenied("Customer Google sign-in is not configured.")
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = urlencode({
            "provider": "google", "redirect_to": redirect,
            "prompt": "select_account",
            "code_challenge": challenge, "code_challenge_method": "s256",
        })
        response = Response({"url": f"{settings.SUPABASE_URL}/auth/v1/authorize?{query}", "verifier": verifier})
        response["Cache-Control"] = "no-store"
        return response
