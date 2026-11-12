import hashlib
import logging
import re

from django.core.exceptions import ImproperlyConfigured
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle


logger = logging.getLogger(__name__)

_THROTTLE_UNITS_IN_SECONDS = {
    "s": 1,
    "sec": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "minute": 60,
    "minutes": 60,
    "h": 60 * 60,
    "hour": 60 * 60,
    "hours": 60 * 60,
    "d": 24 * 60 * 60,
    "day": 24 * 60 * 60,
    "days": 24 * 60 * 60,
}


class ShopGenieRateThrottle(SimpleRateThrottle):
    def parse_rate(self, rate):
        if rate is None:
            return None, None
        try:
            requests, interval = rate.split("/", 1)
            match = re.fullmatch(r"(?:(\d+))?([a-z]+)", interval.lower())
            if not match:
                raise ValueError
            interval_count = int(match.group(1) or 1)
            interval_seconds = _THROTTLE_UNITS_IN_SECONDS[match.group(2)]
            request_count = int(requests)
        except (KeyError, ValueError):
            raise ImproperlyConfigured(
                f"Invalid throttle rate {rate!r}; use '<count>/<interval><unit>'."
            ) from None
        if request_count < 1 or interval_count < 1:
            raise ImproperlyConfigured(
                f"Invalid throttle rate {rate!r}; counts must be positive."
            )
        return request_count, interval_count * interval_seconds


class WorkerLoginThrottle(AnonRateThrottle):
    scope = "worker_login"


class LoggingIPRateThrottle(ShopGenieRateThrottle):
    def allow_request(self, request, view):
        allowed = super().allow_request(request, view)
        if not allowed:
            logger.warning("Rate limit exceeded: scope=%s", self.scope)
        return allowed

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class LoginThrottle(LoggingIPRateThrottle):
    """Rate-limits the public /api/auth/login/ endpoint by IP."""

    scope = "login"


class DeveloperLoginThrottle(AnonRateThrottle):
    """Rate-limits the developer-only /api/admin/auth/login/ endpoint."""

    scope = "developer_login"


class EmailScopedThrottle(ShopGenieRateThrottle):
    scope = ""

    def allow_request(self, request, view):
        allowed = super().allow_request(request, view)
        if not allowed:
            logger.warning("Rate limit exceeded: scope=%s", self.scope)
        return allowed

    def get_cache_key(self, request, view):
        identifier = request.data.get("email") or request.data.get("username")
        if not isinstance(identifier, str) or not identifier.strip():
            return None
        hashed_identifier = hashlib.sha256(identifier.strip().lower().encode()).hexdigest()
        return self.cache_format % {
            "scope": self.scope,
            "ident": hashed_identifier,
        }

class LoginEmailThrottle(EmailScopedThrottle):
    scope = "login_email"


class RegistrationThrottle(LoggingIPRateThrottle):
    scope = "registration"


class RegistrationEmailThrottle(EmailScopedThrottle):
    scope = "registration_email"


class VerificationThrottle(LoggingIPRateThrottle):
    scope = "verification"


class VerificationEmailThrottle(EmailScopedThrottle):
    scope = "verification_email"


class VerificationResendThrottle(LoggingIPRateThrottle):
    scope = "verification_resend"


class VerificationResendEmailThrottle(EmailScopedThrottle):
    scope = "verification_resend_email"


class PasswordResetThrottle(LoggingIPRateThrottle):
    scope = "password_reset"


class PasswordResetEmailThrottle(EmailScopedThrottle):
    scope = "password_reset_email"
