from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Greatest

from accounts.models import Notification, Shop
from products.models import Product
from shops.models import Announcement

from customer_activity.models import (
    FollowedAnnouncementReceipt, FollowedShop, NotificationPreference, SavedProduct,
)


class Command(BaseCommand):
    help = "Add opted-in Customer inbox notifications for observed catalog changes. Schedule separately."

    def handle(self, *args, **options):
        count = 0
        account_ids = NotificationPreference.objects.order_by("account_id").values_list("account_id", flat=True)
        for account_id in account_ids.iterator():
            count += self.sync_account(account_id)
        self.stdout.write(f"Created {count} customer notifications.")

    @transaction.atomic
    def sync_account(self, account_id):
        preferences = NotificationPreference.objects.select_for_update().filter(account_id=account_id).first()
        if preferences is None:
            return 0
        count = 0
        rows = SavedProduct.objects.select_for_update(of=("self",)).select_related("product", "product__shop")
        for row in rows.filter(account_id=account_id):
            product = row.product
            public = product.status == Product.Status.PUBLISHED and product.shop.status == Shop.Status.PUBLISHED
            price = product.selling_price if public else None
            available = public and product.stock_quantity > 0
            if preferences.price_changes and price is not None and row.observed_price not in (None, price):
                Notification.objects.create(
                    recipient_id=account_id, title="Saved product price changed",
                    message=f"{product.name}: {row.observed_price} to {price}.",
                    notification_type="CUSTOMER_PRICE_CHANGED",
                )
                count += 1
            if preferences.availability_updates and row.observed_available is not None and row.observed_available != available:
                Notification.objects.create(
                    recipient_id=account_id, title="Saved product availability changed",
                    message=(f"{product.name} is back in stock." if available
                             else "One of your saved products is no longer available."),
                    notification_type="CUSTOMER_AVAILABILITY_CHANGED",
                )
                count += 1
            if row.observed_price != price or row.observed_available != available:
                row.observed_price = price
                row.observed_available = available
                row.save(update_fields=["observed_price", "observed_available"])
        if preferences.followed_shop_updates and preferences.followed_updates_since:
            followed = FollowedShop.objects.filter(
                account_id=account_id, shop__status=Shop.Status.PUBLISHED,
            ).annotate(since=Greatest(F("created_at"), preferences.followed_updates_since))
            for follow in followed:
                posts = Announcement.objects.filter(
                    shop_id=follow.shop_id, status=Announcement.Status.PUBLISHED,
                    created_at__gte=follow.since,
                ).exclude(followedannouncementreceipt__account_id=account_id)
                for post in posts:
                    _, created = FollowedAnnouncementReceipt.objects.get_or_create(
                        account_id=account_id, announcement=post,
                    )
                    if created:
                        Notification.objects.create(
                            recipient_id=account_id, title=post.title,
                            message=post.content, notification_type="CUSTOMER_FOLLOWED_SHOP_UPDATE",
                        )
                        count += 1
        return count
