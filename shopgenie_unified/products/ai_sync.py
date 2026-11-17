import logging
from django.utils import timezone
from .models import Product, ProductImage
from .ai_client import AIServiceError, enroll_product, delete_product

logger = logging.getLogger(__name__)


def sync_product_to_ai(product_id: int) -> None:
    """
    Synchronizes a product's AI reference images with the AI scanning service.
      - Loads product; if status != PUBLISHED or it lacks 1 DISPLAY and at least
        2 AI images, does nothing.
      - Calls ai_client.enroll_product; if images_used > 0 sets
        ai_sync_status=SYNCED and ai_synced_at=now, else FAILED.
      - On AIServiceError sets FAILED and logs the error; NEVER raises.
      - Saves with update_fields only.
    """
    try:
        product = Product.objects.get(pk=product_id)
    except Product.DoesNotExist:
        logger.warning(f"sync_product_to_ai called for nonexistent product {product_id}")
        return

    if product.status != Product.Status.PUBLISHED:
        logger.debug(f"Product {product_id} is not PUBLISHED (status={product.status}); skipping AI sync.")
        return

    has_display = product.images.filter(kind=ProductImage.Kind.DISPLAY).exists()
    ai_count = product.images.filter(kind=ProductImage.Kind.AI).count()
    if not has_display or ai_count < 2:
        logger.debug(
            f"Product {product_id} lacks required images (has_display={has_display}, ai_count={ai_count}); skipping AI sync."
        )
        return

    try:
        res = enroll_product(product_id)
        # res can have enroll_result dict or direct images_used
        enroll_data = res.get("enroll_result", res) if isinstance(res, dict) else {}
        images_used = enroll_data.get("images_used", 0) if isinstance(enroll_data, dict) else 0

        if images_used > 0:
            product.ai_sync_status = Product.AISyncStatus.SYNCED
            product.ai_synced_at = timezone.now()
        else:
            product.ai_sync_status = Product.AISyncStatus.FAILED

        product.save(update_fields=["ai_sync_status", "ai_synced_at"])
    except AIServiceError as exc:
        logger.error(f"AIServiceError syncing product {product_id}: {exc}")
        product.ai_sync_status = Product.AISyncStatus.FAILED
        product.save(update_fields=["ai_sync_status"])
    except Exception as exc:
        logger.error(f"Unexpected error syncing product {product_id}: {exc}")
        product.ai_sync_status = Product.AISyncStatus.FAILED
        product.save(update_fields=["ai_sync_status"])


def remove_product_from_ai(product_id: int) -> None:
    """Calls delete_product; never raises."""
    try:
        delete_product(product_id)
    except Exception as exc:
        logger.error(f"Failed to remove product {product_id} from AI service: {exc}")

