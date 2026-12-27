from django.db import models


class AuditLog(models.Model):
    """Append-only record of every developer action and failed login attempt.

    No API endpoint allows editing or deleting rows.
    The only way to create rows is via log_admin_action() in this module.
    """

    class EventType(models.TextChoices):
        ACTION = "ACTION", "Admin Action"
        LOGIN_OK = "LOGIN_OK", "Login Success"
        LOGIN_FAIL = "LOGIN_FAIL", "Login Failure"

    actor_email = models.CharField(max_length=254, db_index=True)
    actor_role = models.CharField(max_length=20, default="UNKNOWN")
    event_type = models.CharField(
        max_length=15,
        choices=EventType.choices,
        default=EventType.ACTION,
        db_index=True,
    )
    action = models.CharField(max_length=200, db_index=True)
    target_model = models.CharField(max_length=100, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "shopgenie_admin_audit_log"
        ordering = ["-timestamp"]

    def __str__(self):
        return f"[{self.timestamp}] {self.actor_email}: {self.action}"


def log_admin_action(
    *,
    actor_email: str,
    actor_role: str = "DEVELOPER",
    event_type: str = AuditLog.EventType.ACTION,
    action: str,
    target_model: str = "",
    target_id: str = "",
    details: dict | None = None,
    ip_address: str | None = None,
):
    """Helper to create an immutable audit log entry from any view."""
    AuditLog.objects.create(
        actor_email=actor_email,
        actor_role=actor_role,
        event_type=event_type,
        action=action,
        target_model=target_model,
        target_id=str(target_id),
        details=details or {},
        ip_address=ip_address,
    )


def get_client_ip(request) -> str | None:
    x_forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded:
        return x_forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


class AppSettings(models.Model):
    """One row per managed app. Readable by a public endpoint; writable only by developers.

    app_key values: "customer_app", "owner_app"
    """

    app_key = models.CharField(max_length=50, unique=True, db_index=True)
    maintenance_mode = models.BooleanField(default=False)
    maintenance_message = models.TextField(
        blank=True,
        default="The app is temporarily unavailable for maintenance. Please try again soon.",
    )
    feature_flags = models.JSONField(default=dict, blank=True)
    min_supported_version = models.CharField(max_length=20, blank=True, default="1.0.0")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField(max_length=254, blank=True, default="")

    class Meta:
        db_table = "shopgenie_app_settings"

    def __str__(self):
        return f"AppSettings[{self.app_key}]"
