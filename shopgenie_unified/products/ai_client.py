from typing import Any, Dict, Optional
import requests
from django.conf import settings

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


def scanner_health():
    """Only return the fields used by the authenticated developer console."""
    try:
        response = requests.get(f"{settings.AI_SERVICE_URL}/health", timeout=(2, 3),
                                allow_redirects=False, headers=_get_headers())
        if response.status_code != 200:
            return None
        data = response.json()
        models = data["models_loaded"]
        if data.get("service") != "ShopGenie AI Scanning Service":
            return None
        return {
            "status": "healthy" if data["status"] == "healthy" else "degraded",
            "models_loaded": {key: models.get(key) is True for key in ("detector", "embedder", "ocr")},
            "index_vectors": int(data["index_vectors"]),
            "products_indexed": int(data["products_indexed"]),
        }
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return None


def enroll_product(product_id: int) -> Optional[Dict[str, Any]]:
    """Calls POST {AI_SERVICE_URL}/enroll/{product_id}."""
    base_url = settings.AI_SERVICE_URL
    timeout = getattr(settings, "AI_TIMEOUT_SECONDS", 30)
    url = f"{base_url}/enroll/{product_id}"

    try:
        response = requests.post(url, headers=_get_headers(), timeout=(min(3, timeout), timeout), allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise AIServiceError(
                "AI service error during enrollment.",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError:
            raise AIServiceError("Invalid enrollment response.") from None
    except requests.exceptions.RequestException as exc:
        raise AIServiceError("AI enrollment connection failed.") from exc


def delete_product(product_id: int) -> Optional[Dict[str, Any]]:
    """Calls DELETE {AI_SERVICE_URL}/index/{product_id}."""
    base_url = settings.AI_SERVICE_URL
    timeout = getattr(settings, "AI_TIMEOUT_SECONDS", 30)
    url = f"{base_url}/index/{product_id}"

    try:
        response = requests.delete(url, headers=_get_headers(), timeout=(min(3, timeout), timeout), allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise AIServiceError(
                "AI service error during removal.",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError:
            raise AIServiceError("Invalid removal response.") from None
    except requests.exceptions.RequestException as exc:
        raise AIServiceError("AI removal connection failed.") from exc


def scan_image(
    image_bytes: bytes,
    filename: str = "scan.jpg",
    content_type: str = "image/jpeg",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    radius_km: float = 5.0,
    *,
    owner_shop_id: Optional[int] = None,
    customer_shop_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Calls POST {AI_SERVICE_URL}/scan multipart."""
    base_url = settings.AI_SERVICE_URL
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
    if not headers.get("X-Internal-Key"):
        raise AIServiceError("Product scanning authentication is unavailable.")
    if customer_shop_id is not None:
        if owner_shop_id is not None:
            raise AIServiceError("Invalid scan scope.")
        data["customer_shop_id"] = customer_shop_id
    request_options = {"allow_redirects": False}
    if owner_shop_id is not None:
        data.update(scope="owner", shop_id=owner_shop_id)

    try:
        # Retry only a connection timeout before the read-only scan is sent.
        for attempt in range(2):
            try:
                response = requests.post(
                    url, headers=headers, files=files, data=data,
                    timeout=(min(timeout, 3), timeout), **request_options
                )
                break
            except requests.ConnectTimeout:
                if attempt:
                    raise
        if response.status_code != 200:
            raise AIServiceError("Product scanning service returned an error.", response.status_code)
        result = response.json()
        if not isinstance(result, dict) or type(result.get("found")) is not bool:
            raise AIServiceError("Invalid product scanning response.")
        return result
    except (requests.exceptions.RequestException, ValueError):
        raise AIServiceError("Product scanning service request failed.") from None

