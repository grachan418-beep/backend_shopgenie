from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Notification
from customer_activity.models import NotificationPreference, PlatformAnnouncement


class Command(BaseCommand):
    help = "Publish an important platform announcement to opted-in Customer inboxes."

    def add_arguments(self, parser):
        parser.add_argument("publication_key")
        parser.add_argument("title")
        parser.add_argument("message")

    @transaction.atomic
    def handle(self, *args, **options):
        announcement = PlatformAnnouncement(
            publication_key=options["publication_key"],
            title=options["title"].strip(),
            message=options["message"].strip(),
        )
        try:
            announcement.full_clean(validate_unique=False)
        except ValidationError as exc:
            raise CommandError(str(exc)) from exc
        existing, created = PlatformAnnouncement.objects.get_or_create(
            publication_key=announcement.publication_key,
            defaults={"title": announcement.title, "message": announcement.message},
        )
        if not created:
            if existing.title != announcement.title or existing.message != announcement.message:
                raise CommandError("That publication key is already used for another announcement.")
            self.stdout.write("Announcement already published.")
            return
        recipients = NotificationPreference.objects.filter(
            platform_announcements=True, account__is_active=True,
            account__is_email_verified=True,
        ).values_list("account_id", flat=True)
        last_id = count = 0
        while True:
            batch = list(recipients.filter(account_id__gt=last_id).order_by("account_id")[:500])
            if not batch:
                break
            Notification.objects.bulk_create([
                Notification(recipient_id=account_id, title=announcement.title,
                             message=announcement.message, notification_type="CUSTOMER_PLATFORM")
                for account_id in batch
            ])
            count += len(batch)
            last_id = batch[-1]
        self.stdout.write(f"Published announcement to {count} customer inboxes.")
