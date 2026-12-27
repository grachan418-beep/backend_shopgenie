from datetime import datetime, timedelta, time
from io import BytesIO
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageOps
from rest_framework import serializers

from accounts.models import Shop
from products.image_validators import validate_image_file
from .models import ShopStorefrontChangeRequest


SENSITIVE = {"name", "category", "address", "pincode", "latitude", "longitude", "show_location", "landmark"}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def prepare_image(file, size):
    if not file:
        return file
    validate_image_file(file)
    with Image.open(file) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
        image.thumbnail(size, Image.Resampling.LANCZOS)
        clean = Image.new("RGBA", image.size)
        clean.paste(image)
        stream = BytesIO()
        clean.save(stream, "WEBP", quality=85)
    return ContentFile(stream.getvalue(), name=f"{uuid4().hex}.webp")


def validate_timezone(value):
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise serializers.ValidationError("Choose a valid business timezone.")
    return value


def validate_week(value):
    if not isinstance(value, dict) or set(value) - set(DAYS):
        raise serializers.ValidationError("Choose valid weekdays.")
    for period in value.values():
        if not isinstance(period, list) or len(period) != 2:
            raise serializers.ValidationError("Each working day needs opening and closing times.")
        for stamp in period:
            try:
                if datetime.strptime(stamp, "%H:%M").strftime("%H:%M") != stamp:
                    raise ValueError
            except (TypeError, ValueError):
                raise serializers.ValidationError("Use 24-hour times in HH:MM format.")
        if period[0] == period[1]:
            raise serializers.ValidationError("Opening and closing times must differ.")
    return value


def opening_status(shop, now=None):
    now = now or timezone.now()
    if shop.temporarily_closed and (not shop.closed_until or shop.closed_until > now):
        return "Temporarily closed"
    if not shop.weekly_hours:
        return None
    local = now.astimezone(ZoneInfo(shop.business_timezone))
    for offset in (0, 1):
        date = local.date() - timedelta(days=offset)
        period = shop.weekly_hours.get(DAYS[date.weekday()])
        if period:
            start, end = [datetime.combine(date, time.fromisoformat(t), local.tzinfo) for t in period]
            if end <= start:
                end += timedelta(days=1)
            if start <= local < end:
                return "Open"
    return "Closed"


@transaction.atomic
def apply_owner_edits(shop, values):
    shop = Shop.objects.select_for_update().get(pk=shop.pk)
    values = dict(values)
    if shop.status == Shop.Status.PUBLISHED:
        pending = shop.change_requests.filter(status="PENDING").first()
        changes = dict(pending.changes) if pending else {}
        for field in SENSITIVE.intersection(values):
            value = values.pop(field)
            if getattr(shop, field) != value:
                changes[field] = str(value) if field in {"latitude", "longitude"} and value is not None else value
        if changes:
            ShopStorefrontChangeRequest.objects.update_or_create(shop=shop, status="PENDING", defaults={"changes": changes})
    for field, value in values.items():
        setattr(shop, field, value)
    if values:
        shop.save(update_fields=[*values, "updated_at"])
    return shop
