import hmac
import mimetypes

from django.conf import settings
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from accounts.models import Shop
from products.models import Product, ProductImage
from shops.models import Offer
from django.utils import timezone


def _serve(image):
    try:
        file = image.open("rb")
    except (OSError, ValueError):
        raise Http404 from None
    response = FileResponse(file, content_type=mimetypes.guess_type(image.name)[0] or "application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_GET
def public_media(request, path):
    if path.startswith("products/"):
        image = ProductImage.objects.filter(
            image=path, kind=ProductImage.Kind.DISPLAY, product__status=Product.Status.PUBLISHED,
            product__shop__status=Shop.Status.PUBLISHED,
        ).first()
        if image:
            return _serve(image.image)
    elif path.startswith("storefront/"):
        shops = Shop.objects.filter(status=Shop.Status.PUBLISHED)
        for field in ("logo", "cover_image"):
            shop = shops.filter(**{field: path}).first()
            if shop:
                return _serve(getattr(shop, field))
        now = timezone.now()
        offer = Offer.objects.filter(
            banner=path, shop__in=shops, is_active=True, draft=False,
            start_date__lte=now, end_date__gte=now, shop__show_location=True,
            shop__latitude__isnull=False, shop__longitude__isnull=False,
        ).first()
        if offer:
            return _serve(offer.banner)
    raise Http404


@require_GET
def scanner_reference(request, product_id, filename):
    key = settings.AI_INTERNAL_KEY
    supplied = request.headers.get("X-Internal-Key", "")
    if not key or not hmac.compare_digest(key.encode(), supplied.encode()):
        raise Http404
    image = ProductImage.objects.filter(
        product_id=product_id, kind=ProductImage.Kind.AI,
        image=f"products/{product_id}/AI/{filename}", product__status=Product.Status.PUBLISHED,
        product__shop__status=Shop.Status.PUBLISHED,
    ).first()
    if image is None:
        raise Http404
    return _serve(image.image)
