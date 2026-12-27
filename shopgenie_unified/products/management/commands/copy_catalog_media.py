"""Copy referenced catalog media without changing database rows or local files."""
import hashlib
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from accounts.models import Shop
from products.models import ProductImage
from shops.models import Offer
from shopgenie.storage import MAX_BYTES, PrivateMediaStorage


class Command(BaseCommand):
    help = "Audit local media. Copy only with --copy and the exact approved bucket name."

    def add_arguments(self, parser):
        parser.add_argument("--copy", metavar="APPROVED_BUCKET")

    def handle(self, *args, **options):
        bucket = options["copy"]
        if bucket and bucket != settings.SUPABASE_MEDIA_BUCKET:
            raise CommandError("Bucket does not match configuration.")
        root = Path(settings.MEDIA_ROOT).resolve()
        names = set()
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            for model, field in ((ProductImage, "image"), (Shop, "cover_image"),
                                 (Shop, "logo"), (Offer, "banner")):
                names.update(model.objects.exclude(**{field: ""}).values_list(field, flat=True))
        if not names:
            raise CommandError("No catalog media found.")
        manifest = {}
        for name in sorted(names):
            PrivateMediaStorage._name(name)
            path = (root / name).resolve()
            if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > MAX_BYTES:
                raise CommandError("Missing, unsafe or oversized media. No copy started.")
            data = path.read_bytes()
            manifest[name] = hashlib.sha256(data).digest()
        self.stdout.write(f"Validated {len(manifest)} files.")
        if not bucket:
            self.stdout.write("Dry run. No remote changes.")
            return
        remote = PrivateMediaStorage()
        for name, expected in manifest.items():
            data = (root / name).read_bytes()
            if hashlib.sha256(data).digest() != expected:
                raise CommandError("Local media changed. Recheck the catalog.")
            if not remote.exists(name):
                remote._save(name, ContentFile(data))
            with remote.open(name) as stored:
                if hashlib.sha256(stored.read()).digest() != expected:
                    raise CommandError("Remote object mismatch. Keep local storage active.")
        self.stdout.write(f"Verified {len(manifest)} remote files. Local files retained.")
