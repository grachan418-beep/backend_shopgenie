from unittest.mock import patch

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings
from requests import Response

from shopgenie.storage import PrivateMediaStorage


@override_settings(SUPABASE_URL="https://storage.example.test", SUPABASE_MEDIA_BUCKET="catalog",
                   SUPABASE_STORAGE_KEY="sb_secret_fixture")
class StorageContractTests(SimpleTestCase):
    @patch("shopgenie.storage.requests.request")
    def test_signed_url_bound_to_object_and_short_expiry(self, request):
        storage = PrivateMediaStorage()
        name = "products/42/AI/ref.jpg"
        path = "/object/sign/catalog/" + name
        request.return_value.status_code = 200
        request.return_value.__enter__.return_value = request.return_value
        request.return_value.json.return_value = {"signedURL": path + "?token=fixture"}
        self.assertEqual(storage.signed_url(name), "https://storage.example.test/storage/v1" + path + "?token=fixture")
        self.assertEqual(request.call_args.kwargs["json"], {"expiresIn": 60})
        for invalid in ("https://other.test" + path, path.replace("42", "43"), path):
            request.return_value.json.return_value = {"signedURL": invalid}
            with self.assertRaises(OSError):
                storage.signed_url(name)
        with self.assertRaises(ValueError):
            storage.signed_url(name, 301)

    @patch("shopgenie.storage.requests.request")
    def test_private_roundtrip_and_no_overwrite(self, request):
        objects = {}

        def service(method, url, **kwargs):
            self.assertFalse(kwargs["allow_redirects"])
            self.assertEqual(kwargs["headers"]["apikey"], "sb_secret_fixture")
            response = Response()
            response.status_code = 200
            response._content = b""
            response._content_consumed = True
            name = url.split("/catalog/")[-1]
            if method == "POST":
                self.assertEqual(kwargs["headers"]["x-upsert"], "false")
                if name in objects:
                    response.status_code = 409
                else:
                    objects[name] = kwargs["data"]
            elif method == "DELETE":
                objects.pop(kwargs["json"]["prefixes"][0])
            elif name not in objects:
                response.status_code = 404
            else:
                response._content = objects[name]
            return response

        request.side_effect = service
        storage = PrivateMediaStorage()
        name = "products/42/AI/ref.jpg"
        self.assertFalse(storage.exists(name))
        storage.save(name, ContentFile(b"fixture"))
        reader = PrivateMediaStorage()
        self.assertEqual(reader.open(name).read(), b"fixture")
        self.assertEqual(reader.url(name), "/media/" + name)
        with self.assertRaises(OSError):
            reader._save(name, ContentFile(b"other"))
        with self.assertRaises(SuspiciousFileOperation):
            reader.delete("products/42/AI/../../43/AI/other.jpg")
        reader.delete(name)
        self.assertFalse(reader.exists(name))
