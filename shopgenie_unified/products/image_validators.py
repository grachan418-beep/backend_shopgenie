import os
from PIL import Image
from rest_framework import serializers

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_PIL_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
MIN_DIMENSION = 224
MAX_PIXELS = 20_000_000


def validate_image_file(file, field_name="image"):
    """
    Validates an uploaded image file:
    - Non-empty
    - Size <= 5 MB
    - Extension in {.jpg, .jpeg, .png, .webp}
    - Valid decodable PIL image format in {JPEG, PNG, WEBP}
    - Minimum dimensions of 224 x 224 pixels
    """
    if not file:
        raise serializers.ValidationError(
            {field_name: ["An image file is required."]}
        )

    if file.size > MAX_FILE_SIZE:
        size_mb = round(file.size / (1024 * 1024), 2)
        raise serializers.ValidationError(
            {field_name: [f"File size exceeds 5 MB limit ({size_mb} MB)."]}
        )

    ext = os.path.splitext(file.name or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise serializers.ValidationError(
            {field_name: ["Unsupported file type. Allowed formats: JPG, JPEG, PNG, WEBP."]}
        )

    try:
        file.seek(0)
        img = Image.open(file, formats=tuple(ALLOWED_PIL_FORMATS))
        fmt = (img.format or "").upper()
        if fmt not in ALLOWED_PIL_FORMATS:
            raise serializers.ValidationError(
                {field_name: ["Unsupported image format. Allowed formats: JPEG, PNG, WEBP."]}
            )
        width, height = img.size
        if width * height > MAX_PIXELS or getattr(img, "is_animated", False):
            raise serializers.ValidationError({field_name: ["Use a single still image of at most 20 megapixels."]})
        if width < MIN_DIMENSION or height < MIN_DIMENSION:
            raise serializers.ValidationError(
                {
                    field_name: [
                        f"Image dimensions must be at least {MIN_DIMENSION}x{MIN_DIMENSION} px (got {width}x{height} px)."
                    ]
                }
            )
        img.load()
    except serializers.ValidationError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise serializers.ValidationError(
            {field_name: ["Invalid or unreadable image file."]}
        ) from exc
    finally:
        file.seek(0)

