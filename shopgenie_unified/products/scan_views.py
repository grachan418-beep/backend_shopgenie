import base64
import binascii
import io
import logging
import math
from django.db.models import Prefetch
from django.conf import settings
from django.utils import timezone
from customer_activity.authentication import CustomerSessionAuthentication
from shops.models import Offer
from PIL import Image
from rest_framework.views import APIView
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle
from rest_framework.response import Response
from rest_framework import permissions, status
from rest_framework.exceptions import APIException, ParseError, PermissionDenied
from rest_framework.parsers import BaseParser, MultiPartParser, FormParser, JSONParser

from accounts.models import Shop
from .models import Product, ProductImage
from .identity import identity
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


class OwnerScanJSONParser(BaseParser):
    # Bound the scan before DRF buffers the default JSON request body.
    media_type = "application/json"

    def parse(self, stream, media_type=None, parser_context=None):
        body = stream.read(MAX_OWNER_REQUEST_BYTES + 1)
        if len(body) > MAX_OWNER_REQUEST_BYTES:
            raise OwnerScanPayloadTooLarge
        try:
            return JSONParser().parse(io.BytesIO(body), media_type, parser_context)
        except ParseError:
            raise ParseError("Invalid scan JSON.") from None


class ProductScanThrottle(UserRateThrottle):
    scope = "product_scan"


class OwnerProductMatchView(APIView):
    throttle_classes = [ProductScanThrottle]
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [OwnerScanJSONParser]

    def post(self, request):
        user = request.user
        if not user.is_active or not (user.is_owner or (user.is_worker and user.can_confirm_bills)):
            raise PermissionDenied("You are not authorized to scan for billing.")
        shop = user.effective_shop
        if shop is None or shop.status != Shop.Status.PUBLISHED:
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
                    product_id is not None and confidence >= max(threshold, settings.AI_MIN_CONFIDENCE)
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
                "message": _guidance(result, "No matching product. Select a product manually."),
            })

        return Response({
            "match_type": "PRODUCT",
            "matched_product": {
                "product_id": product.pk,
                "name": product.name,
                "category": product.category,
                "brand": product.brand,
                "size": product.size,
                "barcode": product.barcode,
                "shop_id": shop.pk,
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
    throttle_classes = [ProductScanThrottle]
    permission_classes = [permissions.IsAuthenticated]
    authentication_classes = [*APIView.authentication_classes, CustomerSessionAuthentication]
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
                        if img.width * img.height > MAX_OWNER_IMAGE_PIXELS or getattr(img, "is_animated", False):
                            errors["image"] = ["Choose one photo under 20 megapixels."]
                        elif fmt not in SUPPORTED_SCAN_FORMATS:
                            errors["image"] = [f"Unsupported image format: '{fmt}'. Allowed: JPG, PNG, WEBP."]
                        else:
                            img.load()
                    image_file.seek(0)
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    errors["image"] = ["Corrupt or unreadable image."]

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
                if not 0 < radius_km <= 50:
                    errors["radius_km"] = ["Radius must be between 0 and 50 km."]
            except (ValueError, TypeError):
                errors["radius_km"] = ["Radius must be a valid number."]

        if (lat is None) != (lng is None):
            errors["location"] = ["Provide both latitude and longitude."]
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        owner_scope = getattr(user, "is_owner", False) or getattr(user, "is_worker", False)
        shop_id = None
        selected = request.data.get("shop_id")
        public_filter = request.data.get("customer_shop_id")
        if owner_scope:
            shop = user.effective_shop
            if (not user.is_active or shop is None or shop.status != Shop.Status.PUBLISHED
                    or (user.is_worker and not user.can_view_products)
                    or (selected is not None and _catalog_id(selected) != shop.pk)
                    or public_filter is not None):
                raise PermissionDenied("Scanning is restricted to your authorized shop.")
            shop_id = shop.pk
        elif selected is not None or "scope" in request.data:
            raise PermissionDenied("Use a public shop filter for a Customer scan.")
        if public_filter is not None and _catalog_id(public_filter) is None:
            return Response({"customer_shop_id": ["Select a valid shop."]}, status=400)

        image_file.seek(0)
        scope = {}
        if owner_scope:
            scope["owner_shop_id"] = shop_id
        elif public_filter is not None:
            scope["customer_shop_id"] = _catalog_id(public_filter)
        try:
            result = scan_image(
                image_bytes=image_file.read(), filename="scan.jpg", content_type="image/jpeg",
                latitude=None if owner_scope else lat, longitude=None if owner_scope else lng,
                radius_km=radius_km, **scope,
            )
            return Response(self._catalog_response(request, result, shop_id, _catalog_id(public_filter), lat, lng, radius_km))
        except AIServiceError:
            logger.warning("Product scan failed.")
            return Response({"detail": "Product scanning is temporarily unavailable."}, status=503)

    @staticmethod
    def _catalog_response(request, result, owner_id, selected_id, lat, lng, radius):
        """Use the scanner only as an identity hint. Re-read every listing and offer."""
        if not isinstance(result, dict) or type(result.get("found")) is not bool:
            raise AIServiceError("Invalid scan response.")
        confidence = result.get("confidence", 0)
        if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
            raise AIServiceError("Invalid confidence.")
        primary = result.get("product")
        suggestions = result.get("suggestions", [])
        matches = result.get("all_matching_products", [])
        if not isinstance(suggestions, list) or not isinstance(matches, list):
            raise AIServiceError("Invalid scan candidates.")
        hints = [primary, *matches, *suggestions[:3]]
        ids = {_catalog_id(item.get("id")) for item in hints if isinstance(item, dict)}
        listings = Product.objects.filter(
            pk__in=ids, status=Product.Status.PUBLISHED, shop__status=Shop.Status.PUBLISHED,
        ).select_related("shop").prefetch_related(Prefetch(
            "images", queryset=ProductImage.objects.filter(kind=ProductImage.Kind.DISPLAY),
            to_attr="scan_display_photos",
        ))
        if owner_id or selected_id:
            listings = listings.filter(shop_id=owner_id or selected_id)
        products = {product.pk: product for product in listings}

        def resolve(item):
            if not isinstance(item, dict):
                return None
            product = products.get(_catalog_id(item.get("id")))
            if product and item.get("store_id") not in (None, ""):
                if _catalog_id(item["store_id"]) != product.shop_id:
                    return None
            return product

        response = {
            "found": False, "has_stock_nearby": False, "product": None, "shops": [],
            "all_matching_products": [], "suggestions": [], "shop_product": None,
            "confidence": 0.0, "message": "No matching product found. Scan one clear label or barcode.",
        }
        if not result["found"]:
            response["message"] = _guidance(result, response["message"])
            for item in suggestions[:3]:
                product = resolve(item)
                if product:
                    if lat is not None and not owner_id:
                        distance = _distance(product.shop, lat, lng)
                        if distance is None or distance > radius:
                            continue
                    suggestion = _listing(request, product)
                    score = item.get("confidence")
                    if type(score) in (float, int) and 0 <= score <= 1:
                        suggestion["confidence"] = score
                    response["suggestions"].append(suggestion)
            return response
        product = resolve(primary)
        if not product or confidence < settings.AI_MIN_CONFIDENCE:
            return response
        response.update(found=True, confidence=confidence, message="Product recognized successfully.")
        response["product"] = _listing(request, product)
        if owner_id:
            response["shop_product"] = {
                "id": product.pk, "name": product.name, "unit": product.unit,
                "selling_price": float(product.selling_price), "stock_quantity": float(product.stock_quantity),
            }
        # Recheck the identity for every listing, even when the service supplied a valid ID.
        eligible = {}
        for item in [primary, *matches]:
            row = resolve(item)
            if not row or identity(row) != identity(product) or row.stock_quantity <= 0:
                continue
            distance = _distance(row.shop, lat, lng) if lat is not None and not owner_id else None
            if lat is not None and not owner_id and (distance is None or distance > radius):
                continue
            eligible[row.pk] = (row, distance)
        offers = _current_offers(eligible) if not owner_id else {}
        for row, distance in sorted(eligible.values(), key=lambda pair: (
            pair[1] if pair[1] is not None else 0, pair[0].selling_price, pair[0].pk,
        )):
            listing = _listing(request, row)
            listing["distance_km"] = distance
            response["all_matching_products"].append(listing)
            shop = row.shop
            response["shops"].append({
                "shop_id": shop.pk, "product_id": row.pk, "name": shop.name, "price": listing["price"],
                "stock_quantity": float(row.stock_quantity), "address": shop.address, "phone": shop.phone,
                "distance_km": distance, "lat": float(shop.latitude) if shop.show_location and shop.latitude is not None else None,
                "lng": float(shop.longitude) if shop.show_location and shop.longitude is not None else None,
                "offers": offers.get(row.pk, []),
            })
        if response["shops"]:
            response["has_stock_nearby"] = True
            response["product"] = response["all_matching_products"][0]
        elif not owner_id:
            response["product"].update(store_id="", store_name="", stock_quantity=0)
        return response


def _guidance(result, fallback):
    message = result.get("message")
    if isinstance(message, str) and message in {
        "Multiple products detected. Scan one label at a time.",
        "The photo is too dark. Turn on the light and try again.",
        "Hold the camera steady and focus on the full label.",
        "The label conflicts with the catalog. Check the size or scan again.",
        "Similar products detected. Scan the barcode or show the full variant label.",
        "This barcode is not in the available catalogue.",
    }:
        return message
    return fallback


def _listing(request, product):
    display = product.scan_display_photos
    return {
        "id": str(product.pk), "store_id": str(product.shop_id), "store_name": product.shop.name,
        "name": product.name, "brand": product.brand, "size": product.size, "category": product.category,
        "unit": product.unit, "barcode": product.barcode, "price": float(product.selling_price),
        "mrp": float(product.mrp), "stock_quantity": float(product.stock_quantity),
        "image": request.build_absolute_uri(display[0].image.url) if display and display[0].image else None,
    }


def _distance(shop, latitude, longitude):
    if not shop.show_location or shop.latitude is None or shop.longitude is None:
        return None
    a, b = map(math.radians, (latitude, float(shop.latitude)))
    delta = math.radians(float(shop.longitude) - longitude)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(delta / 2) ** 2
    return round(12742 * math.asin(math.sqrt(min(1, h))), 3)


def _current_offers(eligible):
    if not eligible:
        return {}
    now = timezone.now()
    offers = Offer.objects.filter(
        shop_id__in={row.shop_id for row, _ in eligible.values()}, draft=False, is_active=True,
        start_date__lte=now, end_date__gte=now, shop__status=Shop.Status.PUBLISHED,
        shop__show_location=True, shop__latitude__isnull=False, shop__longitude__isnull=False,
    ).prefetch_related("products")
    by_product = {}
    for offer in offers:
        targets = {item.pk for item in offer.products.all()} | {offer.applicable_product_id}
        for pid, (row, _) in eligible.items():
            if row.shop_id == offer.shop_id and (offer.scope == Offer.Scope.STORE_WIDE or pid in targets):
                by_product.setdefault(pid, []).append({
                    "title": offer.title, "discount_type": offer.discount_type,
                    "discount_value": str(offer.discount_value), "terms": offer.terms,
                })
    return by_product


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
        if "shop_id" in request.data or "scope" in request.data:
            return Response({"shop_id": ["Shop-specific scans require the Owner App."]}, status=400)
        return super().post(request, *args, **kwargs)
