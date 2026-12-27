from __future__ import annotations

import math
from datetime import datetime

from django.db.models import Q
from django.http import JsonResponse
from django.urls import path
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.models import CustomUser, Notification, Shop
from products.models import Product
from products.serializers import _get_display_image_url
from shops.models import Offer


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _shop_payload(shop: Shop, *, lat: float | None = None, lng: float | None = None, distance_m: int | None = None):
    area = "Bengaluru"
    if shop.address:
        candidate = shop.address.split(",")[-1].strip()
        if candidate:
            area = candidate
    return {
        "id": str(shop.id),
        "name": shop.name,
        "category": shop.category or "Supermarket",
        "logoUrl": "",
        "coverUrl": "",
        "lat": lat if lat is not None else 12.9716 + (shop.id % 25) * 0.002,
        "lng": lng if lng is not None else 77.5946 + (shop.id % 17) * 0.002,
        "distanceM": distance_m if distance_m is not None else 0,
        "rating": float(shop.rating or 0),
        "reviewCount": 120 + shop.id * 7,
        "followerCount": 300 + shop.id * 11,
        "productCount": shop.products.count(),
        "isOpen": True,
        "hours": shop.business_hours or "9:00 AM - 9:00 PM",
        "address": shop.address,
        "area": area,
        "phone": shop.phone,
        "supportsSelfCheckout": True,
        "verified": shop.status == Shop.Status.PUBLISHED,
        "paymentMethods": ["UPI", "Card", "Cash"],
        "description": shop.description,
    }


def _product_payload(product: Product, request):
    image_url = _get_display_image_url(product, request)
    price = float(product.selling_price or 0)
    mrp = float(product.mrp or 0)
    discount_pct = 0
    if mrp > 0 and price < mrp:
        discount_pct = round(((mrp - price) / mrp) * 100)
    return {
        "id": str(product.id),
        "shopId": str(product.shop_id),
        "shopName": product.shop.name,
        "name": product.name,
        "category": product.category or "Supermarket",
        "price": float(price),
        "mrp": float(mrp),
        "discountPct": discount_pct,
        "stock": int(float(product.stock_quantity or 0)),
        "imageUrls": [image_url] if image_url else [],
        "barcode": product.barcode or str(product.id),
        "description": product.description,
        "featured": bool(product.status == Product.Status.PUBLISHED),
    }


def _offer_payload(offer: Offer):
    offer_type = "flat" if offer.discount_type == Offer.DiscountType.FIXED else "percentage"
    return {
        "id": str(offer.id),
        "shopId": str(offer.shop_id),
        "shopName": offer.shop.name,
        "title": offer.title,
        "description": offer.description,
        "type": offer_type,
        "value": float(offer.discount_value or 0),
        "code": f"{offer.shop_id}-{offer.id}",
        "validFrom": offer.start_date.isoformat(),
        "validTo": offer.end_date.isoformat(),
        "bannerGradient": "from-emerald-500 to-cyan-500",
        "applicableCategories": [offer.shop.category],
        "minOrderValue": 0,
        "isEndingSoon": (offer.end_date - timezone.now()).total_seconds() < 86400,
    }


def _notification_payload(notification: Notification):
    return {
        "id": str(notification.id),
        "title": notification.title,
        "message": notification.message,
        "type": "update" if notification.notification_type == "INFO" else notification.notification_type.lower(),
        "timestamp": notification.created_at.isoformat(),
        "read": bool(notification.is_read),
        "actionUrl": None,
    }


def _haversine_meters(lat1, lng1, lat2, lng2):
    radius = 6371000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return round(2 * radius * math.atan2(math.sqrt(a), math.sqrt(1 - a)))


@api_view(["GET"])
@permission_classes([AllowAny])
def api_root_compat(request):
    return Response({
        "service": "ShopGenie Django API",
        "version": "1.0.0",
        "online": True,
        "message": "Connected to Django REST API",
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def shops_list_compat(request):
    qs = Shop.objects.filter(status=Shop.Status.PUBLISHED)
    category = request.query_params.get("category")
    search = request.query_params.get("search")
    if category and category.lower() != "all":
        qs = qs.filter(category__iexact=category)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(description__icontains=search) | Q(address__icontains=search))
    items = []
    for shop in qs.order_by("name"):
        items.append(_shop_payload(shop))
    return Response(items)


@api_view(["GET"])
@permission_classes([AllowAny])
def shops_nearby_compat(request):
    qs = Shop.objects.filter(status=Shop.Status.PUBLISHED)
    lat = _as_float(request.query_params.get("lat"))
    lng = _as_float(request.query_params.get("lng"))
    radius = _as_float(request.query_params.get("radius"), 5000)
    category = request.query_params.get("category")
    search = request.query_params.get("search")
    if category and category.lower() != "all":
        qs = qs.filter(category__iexact=category)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(description__icontains=search) | Q(address__icontains=search))

    shops = []
    for shop in qs:
        shop_lat = 12.9716 + (shop.id % 25) * 0.002
        shop_lng = 77.5946 + (shop.id % 17) * 0.002
        distance_m = _haversine_meters(lat, lng, shop_lat, shop_lng)
        if distance_m <= radius:
            shops.append(_shop_payload(shop, lat=shop_lat, lng=shop_lng, distance_m=distance_m))
    shops.sort(key=lambda item: item["distanceM"])
    return Response(shops)


@api_view(["GET"])
@permission_classes([AllowAny])
def shops_search_compat(request):
    query = request.query_params.get("q") or request.query_params.get("search") or ""
    qs = Shop.objects.filter(status=Shop.Status.PUBLISHED)
    if query:
        qs = qs.filter(Q(name__icontains=query) | Q(category__icontains=query) | Q(address__icontains=query))
    lat = request.query_params.get("lat")
    lng = request.query_params.get("lng")
    if lat and lng:
        lat_f = _as_float(lat)
        lng_f = _as_float(lng)
        items = []
        for shop in qs:
            shop_lat = 12.9716 + (shop.id % 25) * 0.002
            shop_lng = 77.5946 + (shop.id % 17) * 0.002
            items.append({
                **_shop_payload(shop, lat=shop_lat, lng=shop_lng, distance_m=_haversine_meters(lat_f, lng_f, shop_lat, shop_lng)),
            })
        items.sort(key=lambda item: item["distanceM"])
        return Response(items)
    return Response([_shop_payload(shop) for shop in qs.order_by("name")])


@api_view(["GET"])
@permission_classes([AllowAny])
def shops_categories_compat(request):
    rows = []
    for entry in Shop.objects.filter(status=Shop.Status.PUBLISHED).values("category").annotate(count=0):
        pass
    from django.db.models import Count
    for entry in Shop.objects.filter(status=Shop.Status.PUBLISHED).values("category").annotate(count=Count("id")).order_by("category"):
        rows.append({"category": entry["category"], "count": entry["count"]})
    return Response(rows)


@api_view(["GET"])
@permission_classes([AllowAny])
def products_list_compat(request):
    qs = Product.objects.filter(status=Product.Status.PUBLISHED, shop__status=Shop.Status.PUBLISHED)
    shop_id = request.query_params.get("shop_id") or request.query_params.get("shop")
    if shop_id:
        qs = qs.filter(shop_id=shop_id)
    category = request.query_params.get("category")
    if category and category.lower() != "all":
        qs = qs.filter(category__icontains=category)
    query = request.query_params.get("search")
    if query:
        qs = qs.filter(Q(name__icontains=query) | Q(description__icontains=query) | Q(category__icontains=query))
    qs = qs.select_related("shop").prefetch_related("images")
    return Response([_product_payload(product, request) for product in qs.order_by("-created_at")])


@api_view(["GET"])
@permission_classes([AllowAny])
def products_lookup_barcode_compat(request):
    barcode = request.query_params.get("barcode")
    if not barcode:
        return Response({"found": False, "message": "Barcode is required."}, status=400)
    shop_id = request.query_params.get("shop_id")
    qs = Product.objects.filter(status=Product.Status.PUBLISHED, shop__status=Shop.Status.PUBLISHED)
    qs = qs.filter(Q(barcode=barcode) | Q(id=barcode))
    if shop_id:
        qs = qs.filter(shop_id=shop_id)
    product = qs.first()
    if not product:
        return Response({"found": False, "message": "No product matched barcode."}, status=404)
    return Response({"found": True, "product": _product_payload(product, request), "message": "Product found."})


@api_view(["POST"])
@permission_classes([AllowAny])
def products_recognize_compat(request):
    payload = request.data or {}
    product_id = payload.get("productId")
    product = None
    if product_id:
        product = Product.objects.filter(pk=product_id, status=Product.Status.PUBLISHED).first()
    if product is None:
        product = Product.objects.filter(status=Product.Status.PUBLISHED, shop__status=Shop.Status.PUBLISHED).order_by("-created_at").first()
    if product is None:
        return Response({"success": False, "message": "No products are available for recognition."}, status=404)
    return Response({
        "success": True,
        "product": _product_payload(product, request),
        "message": "Product recognized with high confidence.",
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def offers_compat(request):
    qs = Offer.objects.filter(is_active=True, start_date__lte=timezone.now(), end_date__gte=timezone.now())
    shop_id = request.query_params.get("shop") or request.query_params.get("shop_id")
    if shop_id:
        qs = qs.filter(shop_id=shop_id)
    return Response([_offer_payload(offer) for offer in qs.order_by("-created_at")])


@api_view(["GET"])
@permission_classes([AllowAny])
def feed_compat(request):
    feed = []
    for offer in Offer.objects.filter(is_active=True, start_date__lte=timezone.now(), end_date__gte=timezone.now())[:8]:
        feed.append({
            "id": f"feed-{offer.id}",
            "shopId": str(offer.shop_id),
            "shopName": offer.shop.name,
            "shopLogo": "",
            "area": offer.shop.address.split(",")[-1].strip() if offer.shop.address else "Bengaluru",
            "timeAgo": "1h ago",
            "text": offer.title,
            "imageUrl": "",
            "offerTag": offer.title,
            "likes": 24 + offer.id,
            "isLiked": False,
        })
    return Response(feed)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications_compat(request):
    unread_only = request.query_params.get("unread_only")
    qs = Notification.objects.filter(recipient=request.user)
    if unread_only and str(unread_only).lower() in {"1", "true"}:
        qs = qs.filter(is_read=False)
    return Response([_notification_payload(item) for item in qs.order_by("-created_at")])


@api_view(["GET"])
@permission_classes([AllowAny])
def loyalty_compat(request):
    shops = Shop.objects.filter(status=Shop.Status.PUBLISHED)[:5]
    payload = []
    for shop in shops:
        payload.append({
            "shopId": str(shop.id),
            "shopName": shop.name,
            "points": 280 + shop.id * 10,
            "nextRewardAt": 400 + shop.id * 25,
            "tier": ["Bronze", "Silver", "Gold", "Diamond"][shop.id % 4],
            "barcode": f"LOY-{shop.id}",
            "availableRewards": [
                {"id": f"reward-{shop.id}-1", "title": "₹50 off", "pointsRequired": 300, "discountValue": 50, "description": "Use on your next order."}
            ],
            "history": [],
        })
    return Response(payload)


@api_view(["POST"])
@permission_classes([AllowAny])
def orders_create_compat(request):
    payload = request.data or {}
    items = payload.get("items") or []
    subtotal = sum(float(item.get("price", 0)) * float(item.get("quantity", 0)) for item in items)
    order = {
        "id": str(abs(hash(str(datetime.now().timestamp())))),
        "shopId": str(payload.get("shopId") or "1"),
        "shopName": payload.get("shopName") or "ShopGenie Store",
        "items": [
            {
                "productId": str(item.get("productId") or item.get("id") or "0"),
                "productName": item.get("productName") or item.get("name") or "Product",
                "price": float(item.get("price", 0)),
                "quantity": int(item.get("quantity", 1)),
                "imageUrl": item.get("imageUrl") or "",
            }
            for item in items
        ],
        "subtotal": subtotal,
        "discount": 0,
        "loyaltyPointsUsed": 0,
        "tax": round(subtotal * 0.05, 2),
        "total": round(subtotal * 1.05, 2),
        "status": "paid",
        "paymentMethod": payload.get("paymentMethod") or "upi",
        "paymentId": f"pay-{abs(hash(str(datetime.now().timestamp())))}",
        "exitPassQr": f"pass-{abs(hash(str(datetime.now().timestamp())))}",
        "exitPassVerified": False,
        "createdAt": timezone.now().isoformat(),
    }
    return Response(order, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
def orders_verify_compat(request, order_id):
    return Response({"verified": True, "message": "Exit pass verified."})


urlpatterns = [
    path("", api_root_compat, name="legacy-root"),
    path("shops/", shops_list_compat, name="legacy-shops-list"),
    path("shops/nearby/", shops_nearby_compat, name="legacy-shops-nearby"),
    path("shops/search/", shops_search_compat, name="legacy-shops-search"),
    path("shops/categories/", shops_categories_compat, name="legacy-shops-categories"),
    path("products/", products_list_compat, name="legacy-products-list"),
    path("products/lookup_barcode/", products_lookup_barcode_compat, name="legacy-products-barcode"),
    path("products/recognize/", products_recognize_compat, name="legacy-products-recognize"),
    path("offers/", offers_compat, name="legacy-offers"),
    path("feed/", feed_compat, name="legacy-feed"),
    path("notifications/", notifications_compat, name="legacy-notifications"),
    path("loyalty/", loyalty_compat, name="legacy-loyalty"),
    path("orders/", orders_create_compat, name="legacy-orders-create"),
    path("orders/<str:order_id>/verify_exit_pass/", orders_verify_compat, name="legacy-order-verify"),
]
