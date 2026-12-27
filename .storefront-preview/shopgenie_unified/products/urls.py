from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ProductViewSet, ProductImageUploadView, ProductImageDeleteView
from .scan_views import GuestProductScanView, OwnerProductMatchView, ProductScanView

router = DefaultRouter()
router.register("", ProductViewSet, basename="product")

urlpatterns = [
    path("guest-scan/", GuestProductScanView.as_view(), name="guest-product-scan"),
    path("scan/", ProductScanView.as_view(), name="product-scan"),
    path("match/", OwnerProductMatchView.as_view(), name="owner-product-match"),
    path("<int:product_id>/images/<int:image_id>/", ProductImageDeleteView.as_view(), name="product-image-delete"),
    path("<int:product_id>/images/", ProductImageUploadView.as_view(), name="product-image-upload"),
    path("", include(router.urls)),
]
