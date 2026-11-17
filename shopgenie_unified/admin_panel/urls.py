from django.urls import path
from .views import (
    DeveloperLoginView,
    AdminMeView,
    AdminDashboardView,
    AdminShopListView,
    AdminShopDetailView,
    AdminShopApproveView,
    AdminShopRejectView,
    AdminShopPublishView,
    AdminShopUnpublishView,
    AdminShopSuspendView,
    AdminUserListView,
    AdminUserDetailView,
    AdminUserResetCodeView,
    AdminUserResendVerificationView,
    AdminUserVerifyEmailView,
    AdminProductListView,
    AdminProductDetailView,
    AdminOfferListView,
    AdminOfferDetailView,
    AdminAppSettingsView,
    PublicAppSettingsView,
    AdminAuditLogView,
    AdminHealthView,
    AdminConsistencyCheckView,
)

urlpatterns = [
    # Developer auth
    path("admin/auth/login/", DeveloperLoginView.as_view(), name="admin-login"),
    path("admin/me/", AdminMeView.as_view(), name="admin-me"),

    # Dashboard
    path("admin/dashboard/", AdminDashboardView.as_view(), name="admin-dashboard"),

    # Shops
    path("admin/shops/", AdminShopListView.as_view(), name="admin-shop-list"),
    path("admin/shops/<int:pk>/", AdminShopDetailView.as_view(), name="admin-shop-detail"),
    path("admin/shops/<int:pk>/approve/", AdminShopApproveView.as_view(), name="admin-shop-approve"),
    path("admin/shops/<int:pk>/reject/", AdminShopRejectView.as_view(), name="admin-shop-reject"),
    path("admin/shops/<int:pk>/publish/", AdminShopPublishView.as_view(), name="admin-shop-publish"),
    path("admin/shops/<int:pk>/unpublish/", AdminShopUnpublishView.as_view(), name="admin-shop-unpublish"),
    path("admin/shops/<int:pk>/suspend/", AdminShopSuspendView.as_view(), name="admin-shop-suspend"),

    # Users
    path("admin/users/", AdminUserListView.as_view(), name="admin-user-list"),
    path("admin/users/<int:pk>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("admin/users/<int:pk>/reset-code/", AdminUserResetCodeView.as_view(), name="admin-user-reset-code"),
    path("admin/users/<int:pk>/resend-verification/", AdminUserResendVerificationView.as_view(), name="admin-user-resend-verification"),
    path("admin/users/<int:pk>/verify-email/", AdminUserVerifyEmailView.as_view(), name="admin-user-verify-email"),

    # Products
    path("admin/products/", AdminProductListView.as_view(), name="admin-product-list"),
    path("admin/products/<int:pk>/", AdminProductDetailView.as_view(), name="admin-product-detail"),

    # Offers
    path("admin/offers/", AdminOfferListView.as_view(), name="admin-offer-list"),
    path("admin/offers/<int:pk>/", AdminOfferDetailView.as_view(), name="admin-offer-detail"),

    # App Settings (developer only)
    path("admin/app-settings/<str:app_key>/", AdminAppSettingsView.as_view(), name="admin-app-settings"),

    # Audit Log
    path("admin/audit-logs/", AdminAuditLogView.as_view(), name="admin-audit-logs"),

    # Health + Consistency
    path("admin/health/", AdminHealthView.as_view(), name="admin-health"),
    path("admin/consistency-check/", AdminConsistencyCheckView.as_view(), name="admin-consistency"),

    # Public: app settings for apps to poll (no auth required)
    path("app-settings/<str:app_key>/", PublicAppSettingsView.as_view(), name="public-app-settings"),
]
