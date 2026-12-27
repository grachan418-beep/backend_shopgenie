import base64
import binascii
import io
import logging
from PIL import Image
from rest_framework.views import APIView
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.response import Response
from rest_framework import permissions, status
from rest_framework.exceptions import APIException, ParseError, PermissionDenied
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from accounts.models import Shop
from .models import Product, ProductImage
from .ai_client import scan_image, AIServiceError

logger = logging.getLogger(__name__)

SUPPORTED_SCAN_FORMATS = {"JPEG", "JPG", "PNG", "WEBP"}
MAX_SCAN_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_OWNER_BASE64_LENGTH = 4 * ((MAX_SCAN_SIZE_BYTES + 2) // 3)
MAX_OWNER_REQUEST_BYTES = MAX_OWNER_BASE64_LENGTH + 4096
MAX_OWNER_IMAGE_PIXELS = 20_000_000
OWNER_IMAGE_TYPES = {
    "JPEG": ("scan.jpg", "image/jpeg"),
    "PNG": ("scan.png", "image/png"),
    "WEBP": ("scan.webp", "image/webp"),
}


def _catalog_id(value):
    value = str(value)
    if value.isascii() and value.isdecimal() and len(value) <= 19:
        number = int(value)
        if 0 < number <= 2**63 - 1:
            return number
    return None


class OwnerScanPayloadTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "The scan payload or image is too large."


class OwnerScanJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        body = stream.read(MAX_OWNER_REQUEST_BYTES + 1)
        if len(body) > MAX_OWNER_REQUEST_BYTES:
            raise OwnerScanPayloadTooLarge
        try:
            return super().parse(io.BytesIO(body), media_type, parser_context)
        except ParseError:
            raise ParseError("Invalid scan JSON.") from None


class OwnerProductMatchView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [OwnerScanJSONParser]

    def post(self, request):
        user = request.user
        if not user.is_active or not (user.is_owner or (user.is_worker and user.can_confirm_bills)):
            raise PermissionDenied("You are not authorized to scan for billing.")
        shop = user.effective_shop
        if shop is None:
            raise PermissionDenied("You are not authorized to scan for billing.")

        data = request.data
        if not isinstance(data, dict):
            raise ParseError("A scan JSON object is required.")
        if data.get("capture_from_esp32") or "esp32_cam_url" in data:
            raise ParseError("Use the phone camera to scan a product.")
        encoded_image = data.get("image_base64")
        if not isinstance(encoded_image, str) or not encoded_image:
            raise ParseError("A base64 scan image is required.")
        if len(encoded_image) > MAX_OWNER_BASE64_LENGTH:
            raise OwnerScanPayloadTooLarge
        try:
            image_bytes = base64.b64decode(encoded_image, validate=True)
        except (ValueError, binascii.Error):
            raise ParseError("Invalid base64 scan image.") from None
        if not image_bytes:
            raise ParseError("A base64 scan image is required.")
        if len(image_bytes) > MAX_SCAN_SIZE_BYTES:
            raise OwnerScanPayloadTooLarge
        try:
            with Image.open(io.BytesIO(image_bytes), formats=tuple(OWNER_IMAGE_TYPES)) as image:
                if image.width * image.height > MAX_OWNER_IMAGE_PIXELS:
                    raise OwnerScanPayloadTooLarge
                filename, content_type = OWNER_IMAGE_TYPES[image.format]
                image.load()
        except Image.DecompressionBombError:
            raise OwnerScanPayloadTooLarge from None
        except (EOFError, OSError, SyntaxError, ValueError):
            raise ParseError("Invalid scan image. Use JPEG, PNG, or WebP.") from None

        threshold = data.get("similarity_threshold", 0)
        if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
            raise ParseError("Similarity threshold must be a number between 0 and 1.")

        try:
            result = scan_image(
                image_bytes=image_bytes,
                filename=filename,
                content_type=content_type,
                owner_shop_id=shop.pk,
            )
            if not isinstance(result, dict) or type(result.get("found")) is not bool:
                raise AIServiceError("Invalid owner scanning response.")
            product = None
            if result["found"]:
                candidate = result.get("product")
                confidence = result.get("confidence")
                if (
                    not isinstance(candidate, dict)
                    or type(confidence) not in (int, float)
                    or not 0 <= confidence <= 1
                ):
                    raise AIServiceError("Invalid owner scanning result.")
                product_id = _catalog_id(candidate.get("id"))
                store_id = candidate.get("store_id")
                if (
                    product_id is not None and confidence >= threshold
                    and (store_id in (None, "") or _catalog_id(store_id) == shop.pk)
                ):
                    product = Product.objects.filter(
                        pk=product_id, shop_id=shop.pk, status=Product.Status.PUBLISHED,
                    ).first()
        except AIServiceError:
            logger.warning("Owner billing scan could not be completed.")
            return Response(
                {"detail": "Product scanning is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if product is None:
            return Response({
                "match_type": "UNKNOWN",
                "matched_product": None,
                "candidates": [],
                "message": "No matching product. Select a product manually.",
            })

        return Response({
            "match_type": "PRODUCT",
            "matched_product": {
                "product_id": product.pk,
                "name": product.name,
                "category": product.category,
                "selling_type": "KG" if product.unit == Product.Unit.KG else "UNIT",
                "cost_price": float(product.cost_price),
                "price_per_unit": float(product.selling_price),
                "quantity": float(product.stock_quantity),
                "unit": product.unit,
            },
            "similarity": confidence,
            "candidates": [],
        })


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

        # Keep the AI candidate for the separately authorized shop lookup.
        matched_prod = ai_result.get("product")
        all_matching = ai_result.get("all_matching_products") or []
        suggestions = ai_result.get("suggestions") or []
        shops = ai_result.get("shops") or []
        product_ids = {
            product_id
            for item in [matched_prod, *all_matching, *suggestions]
            if isinstance(item, dict)
            if (product_id := _catalog_id(item.get("id"))) is not None
        }
        public_product_shops = dict(
            Product.objects.filter(
                pk__in=product_ids,
                status=Product.Status.PUBLISHED,
                shop__status=Shop.Status.PUBLISHED,
            ).values_list("pk", "shop_id")
        )

        def is_public(item):
            if not isinstance(item, dict):
                return False
            shop_id = public_product_shops.get(_catalog_id(item.get("id")))
            store_id = item.get("store_id")
            return shop_id is not None and (
                store_id in (None, "") or _catalog_id(store_id) == shop_id
            )

        if "suggestions" in ai_result:
            ai_result["suggestions"] = [item for item in suggestions if is_public(item)]

        if (matched_prod is not None or ai_result.get("found")) and not is_public(matched_prod):
            ai_result.update(
                found=False,
                has_stock_nearby=False,
                confidence=0.0,
                product=None,
                shops=[],
                all_matching_products=[],
                message="No matching product found.",
            )
        else:
            public_matches = [item for item in all_matching if is_public(item)]
            public_shop_ids = {
                public_product_shops[_catalog_id(item["id"])] for item in public_matches
            }
            public_shops = [
                shop for shop in shops
                if isinstance(shop, dict) and _catalog_id(shop.get("shop_id")) in public_shop_ids
            ]
            if "all_matching_products" in ai_result:
                ai_result["all_matching_products"] = public_matches
            if "shops" in ai_result:
                ai_result["shops"] = public_shops
            if len(public_shops) != len(shops) or len(public_matches) != len(all_matching):
                ai_result["has_stock_nearby"] = bool(public_shops)

        # Prefer Django's display image on surviving public results.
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

        for item in [ai_result.get("product"), *(ai_result.get("all_matching_products") or [])]:
            if item:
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





class GuestProductScanThrottle(SimpleRateThrottle):
    scope = "guest_product_scan"
    rate = "12/min"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class GuestProductScanView(ProductScanView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [GuestProductScanThrottle]

    def post(self, request, *args, **kwargs):
        if "shop_id" in request.data:
            return Response({"shop_id": ["Shop-specific scans require the Owner App."]}, status=400)
        return super().post(request, *args, **kwargs)
