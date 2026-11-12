import logging
import secrets
import smtplib
import socket
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from .models import AuthCodeChallenge, CustomUser


logger = logging.getLogger(__name__)
CODE_LIFETIME = timedelta(minutes=10)
MAX_CODE_ATTEMPTS = 5


def send_auth_code(user, purpose):
    now = timezone.now()
    cooldown_key = f"auth-code-cooldown:{purpose}:{user.pk}"
    if not cache.add(cooldown_key, "1", timeout=60):
        return False
    code = f"{secrets.randbelow(1_000_000):06d}"
    with transaction.atomic():
        AuthCodeChallenge.objects.filter(
            user=user,
            purpose=purpose,
            used_at__isnull=True,
            invalidated_at__isnull=True,
        ).update(invalidated_at=now)
        challenge = AuthCodeChallenge.objects.create(
            user=user,
            purpose=purpose,
            code_hash=make_password(code),
            expires_at=now + CODE_LIFETIME,
        )

    if purpose == AuthCodeChallenge.Purpose.PASSWORD_RESET:
        subject = "Your password reset code"
        message = (
            f"Your password reset code is {code}. "
            "It expires in 10 minutes. If you did not request this, you can ignore this email."
        )
    else:
        subject = "Your email verification code"
        message = (
            f"Your email verification code is {code}. "
            "It expires in 10 minutes. If you did not request this, you can ignore this email."
        )
    try:
        sent = send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
    except (smtplib.SMTPException, OSError, socket.timeout):
        logger.exception("Auth code email delivery failed for user id %s.", user.pk)
        AuthCodeChallenge.objects.filter(pk=challenge.pk).update(
            invalidated_at=timezone.now()
        )
        return False

    if sent != 1:
        logger.error("Auth code email delivery returned no accepted messages for user id %s.", user.pk)
        AuthCodeChallenge.objects.filter(pk=challenge.pk).update(
            invalidated_at=timezone.now()
        )
        return False
    return True


def send_verification_code(user):
    return send_auth_code(user, AuthCodeChallenge.Purpose.EMAIL_VERIFICATION)


def send_password_reset_code(user):
    return send_auth_code(user, AuthCodeChallenge.Purpose.PASSWORD_RESET)


def verify_email_code(email, code):
    normalized_email = (email or "").strip().lower()
    with transaction.atomic():
        user = (
            CustomUser.objects.select_for_update()
            .filter(
                email__iexact=normalized_email,
                role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
            )
            .first()
        )
        if user is None:
            return False

        now = timezone.now()
        challenge = (
            AuthCodeChallenge.objects.select_for_update()
            .filter(
                user=user,
                purpose=AuthCodeChallenge.Purpose.EMAIL_VERIFICATION,
                used_at__isnull=True,
                invalidated_at__isnull=True,
                expires_at__gt=now,
            )
            .order_by("-created_at")
            .first()
        )
        if challenge is None or challenge.attempts >= MAX_CODE_ATTEMPTS:
            return False

        if not check_password(code, challenge.code_hash):
            challenge.attempts += 1
            if challenge.attempts >= MAX_CODE_ATTEMPTS:
                challenge.invalidated_at = now
            challenge.save(update_fields=["attempts", "invalidated_at"])
            return False

        challenge.used_at = now
        challenge.save(update_fields=["used_at"])
        user.is_email_verified = True
        user.verified_at = now
        user.email_verification_required = False
        user.save(
            update_fields=[
                "is_email_verified",
                "verified_at",
                "email_verification_required",
            ]
        )
    return True


def reset_password_with_code(email, code, new_password):
    with transaction.atomic():
        user = (
            CustomUser.objects.select_for_update()
            .filter(
                email__iexact=(email or "").strip().lower(),
                role__in=(CustomUser.Role.CUSTOMER, CustomUser.Role.SHOP_OWNER),
                is_active=True,
            )
            .first()
        )
        if user is None:
            return False, None

        now = timezone.now()
        challenge = (
            AuthCodeChallenge.objects.select_for_update()
            .filter(
                user=user,
                purpose=AuthCodeChallenge.Purpose.PASSWORD_RESET,
                used_at__isnull=True,
                invalidated_at__isnull=True,
                expires_at__gt=now,
            )
            .order_by("-created_at")
            .first()
        )
        if challenge is None or challenge.attempts >= MAX_CODE_ATTEMPTS:
            return False, None

        if not check_password(code, challenge.code_hash):
            challenge.attempts += 1
            if challenge.attempts >= MAX_CODE_ATTEMPTS:
                challenge.invalidated_at = now
            challenge.save(update_fields=["attempts", "invalidated_at"])
            return False, None

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as error:
            return False, error.messages

        challenge.used_at = now
        challenge.save(update_fields=["used_at"])
        user.set_password(new_password)
        user.save(update_fields=["password"])
        user.auth_code_challenges.filter(
            purpose=AuthCodeChallenge.Purpose.PASSWORD_RESET,
            used_at__isnull=True,
            invalidated_at__isnull=True,
        ).update(invalidated_at=now)
    return True, None


def is_email_access_allowed(user):
    if user.role in (CustomUser.Role.SHOP_WORKER, CustomUser.Role.DEVELOPER):
        return True
    if user.is_email_verified:
        return True
    if user.email_verification_required:
        return False
    grace_deadline = settings.EMAIL_VERIFICATION_GRACE_UNTIL
    return grace_deadline is None or timezone.now() < grace_deadline
