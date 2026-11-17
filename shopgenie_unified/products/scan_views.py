import logging
from PIL import Image
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status
from rest_framework.parsers import MultiPartParser, FormParser

from accounts.models import Shop
from .models import Product, ProductImage
from .ai_client import scan_image, AIServiceError

logger = logging.getLogger(__name__)

SUPPORTED_SCAN_FORMATS = {"JPEG", "JPG", "PNG", "WEBP"}
MAX_SCAN_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


class ProductScanView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, *args, **kwargs):
        errors = {}

        # 1. Validate image
        image_file = request.FILES.get("image")
        if not image_file:
            errors["image"] = ["Image file is required."]
        else:
            if image_file.size > MAX_SCAN_SIZE_BYTES:
                errors["image"] = [f"Image file exceeds maximum allowed size of 5 MB ({round(image_file.size / (1024 * 1024), 2)} MB)."]
            else:
                try:
                    # Validate readable with Pillow
                    image_file.seek(0)
                    with Image.open(image_file) as img:
                        fmt = (img.format or "").upper()
                        if fmt not in SUPPORTED_SCAN_FORMATS:
                            errors["image"] = [f"Unsupported image format: '{fmt}'. Allowed: JPG, PNG, WEBP."]
                    image_file.seek(0)
                except Exception as exc:
                    errors["image"] = [f"Corrupt or unreadable image: {exc}"]

        # 2. Validate latitude & longitude
        lat_val = request.data.get("latitude")
        lat = None
        if lat_val is not None and str(lat_val).strip() != "":
            try:
                lat = float(lat_val)
                if not (-90.0 <= lat <= 90.0):
                    errors["latitude"] = ["Latitude must be between -90 and 90."]
            except (ValueError, TypeError):
                errors["latitude"] = ["Latitude must be a valid float."]

        lng_val = request.data.get("longitude")
        lng = None
        if lng_val is not None and str(lng_val).strip() != "":
            try:
                lng = float(lng_val)
                if not (-180.0 <= lng <= 180.0):
                    errors["longitude"] = ["Longitude must be between -180 and 180."]
            except (ValueError, TypeError):
                errors["longitude"] = ["Longitude must be a valid float."]

        # 3. Validate radius_km
        radius_val = request.data.get("radius_km", 5.0)
        radius_km = 5.0
        if radius_val is not None and str(radius_val).strip() != "":
            try:
                radius_km = float(radius_val)
                if radius_km <= 0 or radius_km > 50:
                    errors["radius_km"] = ["Radius must be between 0 and 50 km."]
            except (ValueError, TypeError):
                errors["radius_km"] = ["Radius must be a valid number."]

        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        # 4. Call AI scanning service
        image_file.seek(0)
        image_bytes = image_file.read()
        filename = getattr(image_file, "name", "scan.jpg")
        content_type = getattr(image_file, "content_type", "image/jpeg") or "image/jpeg"

        try:
            ai_result = scan_image(
                image_bytes=image_bytes,
                filename=filename,
                content_type=content_type,
                latitude=lat,
                longitude=lng,
                radius_km=radius_km,
            )
        except AIServiceError as exc:
            logger.error(f"AIServiceError during scan: {exc}")
            return Response(
                {"detail": "Product scanning is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # 5. Post-process AI response:
        # Replace "image" with backend's display_image_url when DISPLAY image exists
        def _get_display_url(pid_val):
            try:
                pid_int = int(pid_val)
                disp = ProductImage.objects.filter(
                    product_id=pid_int,
                    kind=ProductImage.Kind.DISPLAY,
                ).first()
                if disp and disp.image:
                    return request.build_absolute_uri(disp.image.url)
            except Exception:
                pass
            return None

        matched_prod = ai_result.get("product")
        if matched_prod and isinstance(matched_prod, dict) and matched_prod.get("id"):
            disp_url = _get_display_url(matched_prod["id"])
            if disp_url:
                matched_prod["image"] = disp_url

        all_matching = ai_result.get("all_matching_products") or []
        if isinstance(all_matching, list):
            for item in all_matching:
                if isinstance(item, dict) and item.get("id"):
                    disp_url = _get_display_url(item["id"])
                    if disp_url:
                        item["image"] = disp_url

        # 6. Check optional shop_id parameter
        shop_id_val = request.data.get("shop_id")
        shop_product_payload = None

        if shop_id_val is not None and str(shop_id_val).strip() != "":
            user = request.user
            target_shop = None
            try:
                s_id = int(shop_id_val)
                target_shop = Shop.objects.filter(pk=s_id).first()
            except (ValueError, TypeError):
                target_shop = None

            # Verify caller owns that shop or is an assigned worker
            has_access = False
            if target_shop:
                if user.is_owner and getattr(user, "owned_shop", None) == target_shop:
                    has_access = True
                elif user.is_worker and user.assigned_shop_id == target_shop.id:
                    has_access = True

            if has_access and target_shop and matched_prod and matched_prod.get("id"):
                shop_product = None
                # Match by AI product id first if it belongs to target_shop
                try:
                    candidate_id = int(matched_prod["id"])
                    shop_product = Product.objects.filter(
                        pk=candidate_id,
                        shop=target_shop,
                    ).first()
                except Exception:
                    shop_product = None

                # Otherwise match by name + brand + size inside that shop
                if not shop_product:
                    name_q = (matched_prod.get("name") or "").strip()
                    brand_q = (matched_prod.get("brand") or "").strip()
                    size_q = (matched_prod.get("size") or "").strip()

                    qs = Product.objects.filter(shop=target_shop)
                    if name_q:
                        qs = qs.filter(name__iexact=name_q)
                    if brand_q:
                        qs = qs.filter(brand__iexact=brand_q)
                    if size_q:
                        qs = qs.filter(size__iexact=size_q)
                    shop_product = qs.first()

                if shop_product:
                    shop_product_payload = {
                        "id": shop_product.id,
                        "name": shop_product.name,
                        "selling_price": float(shop_product.selling_price or 0.0),
                        "stock_quantity": float(shop_product.stock_quantity or 0.0),
                        "unit": shop_product.unit,
                    }

        ai_result["shop_product"] = shop_product_payload
        return Response(ai_result, status=status.HTTP_200_OK)

