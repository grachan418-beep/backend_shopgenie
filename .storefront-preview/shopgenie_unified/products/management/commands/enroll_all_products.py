from django.core.management.base import BaseCommand
from products.models import Product, ProductImage
from products.ai_sync import sync_product_to_ai


class Command(BaseCommand):
    help = "Enrolls all PUBLISHED products with 1 DISPLAY and >= 2 AI images into the AI service."

    def handle(self, *args, **options):
        self.stdout.write("Scanning products eligible for AI enrollment...")
        qs = Product.objects.filter(status=Product.Status.PUBLISHED)

        synced_count = 0
        failed_count = 0
        skipped_count = 0

        for product in qs:
            has_display = product.images.filter(kind=ProductImage.Kind.DISPLAY).exists()
            ai_count = product.images.filter(kind=ProductImage.Kind.AI).count()

            if not has_display or ai_count < 2:
                skipped_count += 1
                continue

            sync_product_to_ai(product.id)
            product.refresh_from_db(fields=["ai_sync_status"])

            if product.ai_sync_status == Product.AISyncStatus.SYNCED:
                synced_count += 1
                self.stdout.write(self.style.SUCCESS(f"Product {product.id} ({product.name}): SYNCED"))
            else:
                failed_count += 1
                self.stdout.write(self.style.WARNING(f"Product {product.id} ({product.name}): FAILED"))

        self.stdout.write(
            self.style.SUCCESS(
                f"\nEnrollment finished. SYNCED: {synced_count}, FAILED: {failed_count}, SKIPPED: {skipped_count}"
            )
        )

