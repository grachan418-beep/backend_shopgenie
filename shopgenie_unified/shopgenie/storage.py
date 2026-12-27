"""Private Supabase bucket adapter. Only Django holds the storage credential."""
import io
import mimetypes
import re
from urllib.parse import parse_qs, quote, urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.urls import reverse

MAX_BYTES = 5 * 1024 * 1024


class PrivateMediaStorage(Storage):
    def __init__(self):
        origin = urlsplit(settings.SUPABASE_URL)
        bucket = settings.SUPABASE_MEDIA_BUCKET
        key = settings.SUPABASE_STORAGE_KEY
        if (origin.scheme != "https" or not origin.hostname or origin.username
                or origin.path or origin.query or origin.fragment
                or not re.fullmatch(r"[a-z0-9-]{3,63}", bucket) or not key):
            raise ImproperlyConfigured("Configure the private media bucket and server credential.")
        self.endpoint = f"{settings.SUPABASE_URL}/storage/v1/object"
        self.bucket = bucket
        self.headers = {"apikey": key}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {key}"

    @staticmethod
    def _name(name):
        if not re.fullmatch(r"(?:products/[1-9][0-9]*/(?:DISPLAY|AI)|storefront/(?:offers|covers|logos))/[\w.-]+", name):
            raise SuspiciousFileOperation("Invalid media path.")
        return quote(name, safe="/")

    def _request(self, method, path, **kwargs):
        try:
            response = requests.request(method, f"{self.endpoint}/{path}",
                                        headers={**self.headers, **kwargs.pop("headers", {})},
                                        timeout=(5, 15), allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise OSError("Media storage unavailable.") from None
        if response.status_code == 404:
            response.close()
            raise FileNotFoundError("Media unavailable.")
        if response.status_code not in (200, 201, 204):
            response.close()
            raise OSError("Media storage request failed.")
        return response

    def _open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Binary read only.")
        path = f"authenticated/{self.bucket}/{self._name(name)}"
        data = io.BytesIO()
        try:
            with self._request("GET", path, stream=True) as r:
                for chunk in r.iter_content(65536):
                    if data.tell() + len(chunk) > MAX_BYTES:
                        raise OSError("Media exceeds size limit.")
                    data.write(chunk)
        except requests.RequestException:
            raise OSError("Media download failed.") from None
        return ContentFile(data.getvalue(), name=name)

    def exists(self, name):
        try:
            with self._request("HEAD", f"authenticated/{self.bucket}/{self._name(name)}"):
                return True
        except FileNotFoundError:
            return False

    def _save(self, name, content):
        path = f"{self.bucket}/{self._name(name)}"
        payload = content.read(MAX_BYTES + 1)
        mime = mimetypes.guess_type(name)[0]
        if not payload or len(payload) > MAX_BYTES or mime not in ("image/jpeg", "image/png", "image/webp"):
            raise ValueError("Unsupported media.")
        with self._request("POST", path, data=payload, headers={"Content-Type": mime, "x-upsert": "false"}):
            return name

    def delete(self, name):
        self._name(name)
        with self._request("DELETE", self.bucket, json={"prefixes": [name]}):
            pass

    def signed_url(self, name, expires_in=60):
        """Call only after authorising the exact image against its shop."""
        if type(expires_in) is not int or not 1 <= expires_in <= 300:
            raise ValueError("Use an expiry of 1 to 300 seconds.")
        path = f"{self.bucket}/{self._name(name)}"
        with self._request("POST", f"sign/{path}", json={"expiresIn": expires_in}) as response:
            try:
                signed = urlsplit(response.json()["signedURL"])
                token = parse_qs(signed.query).get("token")
            except (ValueError, KeyError, TypeError, AttributeError):
                raise OSError("Invalid signed image response.") from None
        if (signed.scheme or signed.netloc or signed.fragment or not token or len(token) != 1
                or signed.path != f"/object/sign/{path}"):
            raise OSError("Invalid signed image path.")
        return f"{settings.SUPABASE_URL}/storage/v1{signed.geturl()}"

    def url(self, name):
        self._name(name)
        return reverse("catalog-media", kwargs={"path": name})
