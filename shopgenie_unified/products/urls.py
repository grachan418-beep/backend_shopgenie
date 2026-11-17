from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ProductViewSet, ProductImageUploadView, ProductImageDeleteView
from .scan_views import ProductScanView

router = DefaultRouter()
router.register("", ProductViewSet, basename="product")

urlpatterns = [
    path("scan/", ProductScanView.as_view(), name="product-scan"),
    path("<int:product_id>/images/<int:image_id>/", ProductImageDeleteView.as_view(), name="product-image-delete"),
    path("<int:product_id>/images/", ProductImageUploadView.as_view(), name="product-image-upload"),
    path("", include(router.urls)),
]
