import logging
from typing import Any, Dict, Optional
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class AIServiceError(Exception):
    """Raised when communication with the AI scanning service fails."""

    def __init__(self, message: str, status_code: Optional[int] = None, response_data: Any = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.response_data = response_data


def _get_headers() -> Dict[str, str]:
    headers = {}
    key = getattr(settings, "AI_INTERNAL_KEY", "").strip()
    if key:
        headers["X-Internal-Key"] = key
    return headers


def enroll_product(product_id: int) -> Optional[Dict[str, Any]]:
    """Calls POST {AI_SERVICE_URL}/enroll/{product_id}."""
    base_url = getattr(settings, "AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    timeout = getattr(settings, "AI_TIMEOUT_SECONDS", 30)
    url = f"{base_url}/enroll/{product_id}"

    try:
        response = requests.post(url, headers=_get_headers(), timeout=timeout)
        if response.status_code >= 400:
            raise AIServiceError(
                f"AI service error during enroll: {response.text}",
                status_code=response.status_code,
                response_data=response.text,
            )
        try:
            return response.json()
        except Exception:
            return {"status": "ok", "raw": response.text}
    except requests.exceptions.RequestException as exc:
        logger.error(f"Failed to connect to AI service for enroll_product({product_id}): {exc}")
        raise AIServiceError(f"AI service connection failed: {exc}") from exc


def delete_product(product_id: int) -> Optional[Dict[str, Any]]:
    """Calls DELETE {AI_SERVICE_URL}/index/{product_id}."""
    base_url = getattr(settings, "AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    timeout = getattr(settings, "AI_TIMEOUT_SECONDS", 30)
    url = f"{base_url}/index/{product_id}"

    try:
        response = requests.delete(url, headers=_get_headers(), timeout=timeout)
        if response.status_code >= 400:
            raise AIServiceError(
                f"AI service error during delete: {response.text}",
                status_code=response.status_code,
                response_data=response.text,
            )
        try:
            return response.json()
        except Exception:
            return {"status": "ok", "raw": response.text}
    except requests.exceptions.RequestException as exc:
        logger.error(f"Failed to connect to AI service for delete_product({product_id}): {exc}")
        raise AIServiceError(f"AI service connection failed: {exc}") from exc


def scan_image(
    image_bytes: bytes,
    filename: str = "scan.jpg",
    content_type: str = "image/jpeg",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    radius_km: float = 5.0,
    *,
    owner_shop_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Calls POST {AI_SERVICE_URL}/scan multipart."""
    base_url = getattr(settings, "AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    timeout = getattr(settings, "AI_TIMEOUT_SECONDS", 30)
    url = f"{base_url}/scan"

    files = {
        "image": (filename, image_bytes, content_type),
    }
    data: Dict[str, Any] = {
        "radius_km": radius_km,
    }
    if latitude is not None:
        data["latitude"] = latitude
    if longitude is not None:
        data["longitude"] = longitude

    headers = _get_headers()
    request_options = {}
    if owner_shop_id is not None:
        if not headers.get("X-Internal-Key"):
            raise AIServiceError("Owner scanning authentication is unavailable.")
        data.update(scope="owner", shop_id=owner_shop_id)
        request_options["allow_redirects"] = False

    try:
        response = requests.post(
            url, headers=headers, files=files, data=data, timeout=timeout, **request_options
        )
        if owner_shop_id is not None:
            if response.status_code != 200:
                raise AIServiceError("Owner scanning service returned an error.", response.status_code)
            result = response.json()
            if not isinstance(result, dict):
                raise AIServiceError("Invalid owner scanning response.")
            return result
        if response.status_code >= 400:
            raise AIServiceError(
                f"AI service error during scan: {response.text}",
                status_code=response.status_code,
                response_data=response.text,
            )
        return response.json()
    except requests.exceptions.RequestException as exc:
        if owner_shop_id is not None:
            raise AIServiceError("Owner scanning service request failed.") from None
        logger.error(f"Failed to connect to AI service for scan_image: {exc}")
        raise AIServiceError(f"AI service connection failed: {exc}") from exc
    except ValueError:
        if owner_shop_id is not None:
            raise AIServiceError("Invalid owner scanning response.") from None
        raise

