from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from accounts.views import SupabaseProfileView


def api_root(request):
    return JsonResponse(
        {
            "service": "ShopGenie Django API",
            "version": "1.0.0",
            "status": "online",
            "message": "ShopGenie backend is running.",
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api_root, name="api-root"),
    path("api/profile/", SupabaseProfileView.as_view(), name="supabase-profile"),
    path("api/auth/", include("accounts.urls")),
    path("api/customer/", include("customer_activity.urls")),
    path("api/products/", include("products.urls")),
    path("api/inventory/", include("inventory.urls")),
    path("api/invoices/", include("billing.urls")),
    path("api/billing/", include("billing.urls")),
    path("api/shops/", include("shops.urls")),
    path("api/workers/", include("workers.urls")),
    path("api/offers/", include("shops.offer_urls")),
    path("api/announcements/", include("shops.announcement_urls")),
    path("api/notifications/", include("accounts.notification_urls")),
    path("api/compat/", include("customer_legacy_compat")),
    path("api/", include("admin_panel.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
