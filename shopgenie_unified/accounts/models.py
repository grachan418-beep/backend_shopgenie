from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from .managers import CustomUserManager


class Shop(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING = "PENDING", "Pending verification"
        PUBLISHED = "PUBLISHED", "Published"
        SUSPENDED = "SUSPENDED", "Suspended"

    owner = models.OneToOneField(
        "accounts.CustomUser", on_delete=models.CASCADE, related_name="owned_shop",
        null=True, blank=True,
    )
    name = models.CharField(max_length=200, db_index=True)
    category = models.CharField(max_length=100, default="General", db_index=True)
    description = models.TextField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    pincode = models.CharField(max_length=6, blank=True, default="")
    latitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=10, decimal_places=7, null=True, blank=True
    )
    show_location = models.BooleanField(default=False)
    phone = models.CharField(max_length=30, blank=True, default="")
    business_hours = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    rejection_reason = models.CharField(max_length=500, blank=True, default="")
    cover_image = models.ImageField(upload_to="storefront/covers/", blank=True)
    logo = models.ImageField(upload_to="storefront/logos/", blank=True)
    landmark = models.CharField(max_length=200, blank=True)
    business_timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    weekly_hours = models.JSONField(default=dict, blank=True)
    temporarily_closed = models.BooleanField(default=False)
    closed_until = models.DateTimeField(null=True, blank=True)
    closure_message = models.CharField(max_length=250, blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shopgenie_shops"

    def __str__(self):
        return self.name


class CustomUser(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        SHOP_OWNER = "SHOP_OWNER", "Shop Owner"
        SHOP_WORKER = "SHOP_WORKER", "Shop Worker"
        DEVELOPER = "DEVELOPER", "Developer"

    email = models.EmailField(unique=True, db_index=True)
    username = models.CharField(max_length=150, unique=True, db_index=True)
    supabase_user_id = models.UUIDField(null=True, blank=True, unique=True)
    phone_number = models.CharField(max_length=30, blank=True, default="")
    first_name = models.CharField(max_length=150, blank=True, default="")
    last_name = models.CharField(max_length=150, blank=True, default="")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    email_verification_required = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    assigned_shop = models.ForeignKey(Shop, on_delete=models.SET_NULL, null=True, blank=True, related_name="workers")
    is_worker_active = models.BooleanField(default=True)
    can_view_invoices = models.BooleanField(default=True)
    can_confirm_bills = models.BooleanField(default=True)
    can_view_products = models.BooleanField(default=True)
    can_manage_inventory = models.BooleanField(default=True)
    worker_name = models.CharField(max_length=150, blank=True, default="")
    worker_phone = models.CharField(max_length=30, blank=True, default="")
    worker_code_hash = models.CharField(max_length=256, blank=True, default="")
    worker_code_version = models.PositiveIntegerField(default=1)
    worker_last_login_at = models.DateTimeField(null=True, blank=True)
    worker_failed_attempts = models.PositiveSmallIntegerField(default=0)
    worker_locked_until = models.DateTimeField(null=True, blank=True)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        db_table = "shopgenie_users"
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="unique_customuser_email_ci",
            ),
            models.UniqueConstraint(
                Lower("username"),
                name="unique_customuser_username_ci",
            ),
            models.UniqueConstraint(
                Lower("worker_name"),
                "assigned_shop",
                name="unique_worker_name_per_shop_ci",
                condition=Q(role="SHOP_WORKER", worker_name__gt=""),
            )
        ]

    @property
    def is_owner(self):
        return self.role == self.Role.SHOP_OWNER

    @property
    def is_worker(self):
        return self.role == self.Role.SHOP_WORKER

    @property
    def effective_shop(self):
        if self.role == self.Role.SHOP_OWNER:
            return getattr(self, "owned_shop", None)
        if self.role == self.Role.SHOP_WORKER and self.is_worker_active:
            return self.assigned_shop
        return None

    def __str__(self):
        return f"{self.email} [{self.role}]"


class Profile(models.Model):
    supabase_user_id = models.UUIDField(primary_key=True, editable=False)
    user = models.OneToOneField(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="supabase_profile",
    )
    full_name = models.CharField(max_length=150, blank=True, default="")
    phone_number = models.CharField(max_length=30, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shopgenie_profiles"

    def __str__(self):
        return f"Profile for Supabase user {self.supabase_user_id}"


class Notification(models.Model):
    recipient = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=50, default="INFO")
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "shopgenie_notifications"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Notification for {self.recipient.username}: {self.title}"


class AuthCodeChallenge(models.Model):
    class Purpose(models.TextChoices):
        EMAIL_VERIFICATION = "EMAIL_VERIFICATION", "Email verification"
        PASSWORD_RESET = "PASSWORD_RESET", "Password reset"

    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="auth_code_challenges",
    )
    purpose = models.CharField(
        max_length=24,
        choices=Purpose.choices,
        default=Purpose.EMAIL_VERIFICATION,
    )
    code_hash = models.CharField(max_length=256)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "shopgenie_auth_code_challenges"
        indexes = [
            models.Index(
                fields=["user", "purpose", "-created_at"],
                name="auth_code_user_purpose_idx",
            ),
        ]
