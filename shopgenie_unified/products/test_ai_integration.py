import base64
import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from PIL import Image
from requests import ConnectionError, ConnectTimeout, Timeout

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework import status
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import CustomUser, Shop
from billing.models import Invoice
from inventory.models import StockAdjustment
from products.models import Product, ProductImage
from products.ai_client import AIServiceError
from products.scan_views import MAX_OWNER_REQUEST_BYTES, MAX_SCAN_SIZE_BYTES


def make_test_image(filename="test.jpg", width=300, height=300, color="red", fmt="JPEG"):
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    img.save(buf, format=fmt)
    buf.seek(0)
    content_type = "image/jpeg" if fmt.upper() in ("JPEG", "JPG") else f"image/{fmt.lower()}"
    return SimpleUploadedFile(filename, buf.read(), content_type=content_type)


class AIIntegrationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from django.conf import settings
        cls._temp_media = tempfile.mkdtemp()
        settings.MEDIA_ROOT = cls._temp_media

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._temp_media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="owner_ai",
            email="owner_ai@test.com",
            password="Password123!",
            role=CustomUser.Role.SHOP_OWNER,
            is_email_verified=True,
        )
        self.shop = Shop.objects.create(
            owner=self.owner,
            name="AI Test Shop",
            status=Shop.Status.PUBLISHED,
        )

        self.other_owner = CustomUser.objects.create_user(
            username="other_ai",
            email="other_ai@test.com",
            password="Password123!",
            role=CustomUser.Role.SHOP_OWNER,
            is_email_verified=True,
        )
        self.other_shop = Shop.objects.create(
            owner=self.other_owner,
            name="Other AI Shop",
            status=Shop.Status.PUBLISHED,
        )

        self.client = APIClient()

    # Case 1: multipart create with valid photos -> product PUBLISHED and enroll called once;
    # status SYNCED when mock returns images_used 2
    @override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1)
    @patch("products.ai_sync.enroll_product")
    def test_multipart_create_success_syncs_ai(self, mock_enroll):
        mock_enroll.return_value = {"product_id": 1, "images_used": 2, "vectors_added": 4}
        self.client.force_authenticate(user=self.owner)

        payload = {
            "shop": self.shop.id,
            "name": "Tea Pack 250g",
            "category": "Beverages",
            "mrp": "150.00",
            "selling_price": "140.00",
            "cost_price": "100.00",
            "stock_quantity": "20",
            "unit": "PIECE",
            "display_image": make_test_image("disp.jpg", color="blue"),
            "ai_images": [
                make_test_image("ai1.jpg", color="green"),
                make_test_image("ai2.jpg", color="yellow"),
            ],
        }

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post("/api/products/", payload, format="multipart")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        prod_id = resp.data["id"]
        product = Product.objects.get(pk=prod_id)

        self.assertEqual(product.status, Product.Status.PUBLISHED)
        mock_enroll.assert_called_once_with(product.id)
        self.assertEqual(product.ai_sync_status, Product.AISyncStatus.SYNCED)
        self.assertIsNotNone(product.ai_synced_at)

    # Case 2: enroll raises AIServiceError -> product still created (201), status FAILED
    @patch("products.ai_sync.enroll_product")
    def test_multipart_create_ai_service_down_still_creates_product(self, mock_enroll):
        mock_enroll.side_effect = AIServiceError("Connection refused")
        self.client.force_authenticate(user=self.owner)

        payload = {
            "shop": self.shop.id,
            "name": "Biscuits 100g",
            "category": "Snacks",
            "mrp": "30.00",
            "selling_price": "28.00",
            "cost_price": "20.00",
            "stock_quantity": "50",
            "unit": "PIECE",
            "display_image": make_test_image("disp.jpg", color="red"),
            "ai_images": [
                make_test_image("ai1.jpg", color="purple"),
                make_test_image("ai2.jpg", color="orange"),
            ],
        }

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post("/api/products/", payload, format="multipart")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        prod_id = resp.data["id"]
        product = Product.objects.get(pk=prod_id)

        self.assertEqual(product.status, Product.Status.PUBLISHED)
        mock_enroll.assert_called_once_with(product.id)
        self.assertEqual(product.ai_sync_status, Product.AISyncStatus.FAILED)

    # Case 3: scan: no image -> 400; bad latitude -> 400; unauthenticated -> 401
    def test_scan_validation_and_auth(self):
        # Unauthenticated -> 401
        resp = self.client.post("/api/products/scan/", {}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # Authenticate
        self.client.force_authenticate(user=self.owner)

        # No image -> 400
        resp = self.client.post("/api/products/scan/", {}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", resp.data)

        # Bad latitude -> 400
        img = make_test_image("test_scan.jpg")
        resp = self.client.post(
            "/api/products/scan/",
            {"image": img, "latitude": "150.0"},
            format="multipart",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("latitude", resp.data)

        # Corrupt image -> 400
        bad_file = SimpleUploadedFile("fake.jpg", b"not-a-real-image", content_type="image/jpeg")
        resp = self.client.post("/api/products/scan/", {"image": bad_file}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", resp.data)

    # Case 4: scan with mock result -> 200, product image replaced by backend display_image_url
    @patch("products.scan_views.scan_image")
    def test_scan_success_replaces_image_with_backend_display_url(self, mock_scan):
        self.client.force_authenticate(user=self.owner)

        # Create a product with a DISPLAY image in database
        product = Product.objects.create(
            shop=self.shop,
            name="Tata Tea Gold 250g",
            mrp=Decimal("150.00"),
            selling_price=Decimal("140.00"),
            cost_price=Decimal("100.00"),
            stock_quantity=Decimal("10"),
            status=Product.Status.PUBLISHED,
        )
        disp_img_file = make_test_image("display_real.jpg", color="green")
        disp_obj = ProductImage.objects.create(
            product=product,
            kind=ProductImage.Kind.DISPLAY,
            image=disp_img_file,
            order=0,
        )

        mock_scan.return_value = {
            "found": True,
            "has_stock_nearby": True,
            "confidence": 0.92,
            "product": {
                "id": str(product.id),
                "name": "Tata Tea Gold 250g",
                "image": "http://ai-service-internal/old_image.jpg",
                "price": 140.0,
            },
            "all_matching_products": [
                {
                    "id": str(product.id),
                    "name": "Tata Tea Gold 250g",
                    "image": "http://ai-service-internal/old_image.jpg",
                    "price": 140.0,
                }
            ],
            "shops": [],
        }

        scan_file = make_test_image("customer_camera.jpg")
        resp = self.client.post("/api/products/scan/", {"image": scan_file}, format="multipart")

        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        mock_scan.assert_called_once()
        self.assertTrue(resp.data["found"])

        # Check image URL was replaced with backend display image URL
        prod_data = resp.data["product"]
        self.assertIn("/media/products/", prod_data["image"])
        self.assertTrue(prod_data["image"].startswith("http"))

        matching_item = resp.data["all_matching_products"][0]
        self.assertIn("/media/products/", matching_item["image"])

    # Case 5: scan with AIServiceError -> 503
    @patch("products.scan_views.scan_image")
    def test_scan_service_unavailable_returns_503(self, mock_scan):
        self.client.force_authenticate(user=self.owner)
        mock_scan.side_effect = AIServiceError("AI Service unreachable")

        scan_file = make_test_image("camera.jpg")
        resp = self.client.post("/api/products/scan/", {"image": scan_file}, format="multipart")

        self.assertEqual(resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(resp.data["detail"], "Product scanning is temporarily unavailable.")

    # Case 6: scan with shop_id of another owner's shop -> shop_product is null
    @patch("products.scan_views.scan_image")
    def test_scan_rejects_another_owners_shop_before_calling_ai(self, mock_scan):
        # Authenticate as owner
        self.client.force_authenticate(user=self.owner)

        product = Product.objects.create(
            shop=self.other_shop,
            name="Secret Brand Product",
            mrp=Decimal("50.00"),
            selling_price=Decimal("45.00"),
            cost_price=Decimal("30.00"),
            stock_quantity=Decimal("5"),
            status=Product.Status.PUBLISHED,
        )

        mock_scan.return_value = {
            "found": True,
            "confidence": 0.88,
            "product": {
                "id": str(product.id),
                "name": product.name,
                "price": 45.0,
            },
            "shops": [],
        }

        # A shop supplied by the client cannot override the authenticated shop.
        scan_file = make_test_image("camera.jpg")
        resp = self.client.post(
            "/api/products/scan/",
            {"image": scan_file, "shop_id": str(self.other_shop.id)},
            format="multipart",
        )

        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        mock_scan.assert_not_called()

        # A returned product ID from another shop cannot fall back to a same-name match.
        own_product = Product.objects.create(
            shop=self.shop,
            name="Secret Brand Product",
            mrp=Decimal("50.00"),
            selling_price=Decimal("42.00"),
            cost_price=Decimal("25.00"),
            stock_quantity=Decimal("15"),
            unit="PIECE",
            status=Product.Status.PUBLISHED,
        )

        foreign = self.client.post("/api/products/scan/", {"image": make_test_image()}, format="multipart")
        self.assertFalse(foreign.data["found"])
        self.assertIsNone(foreign.data["shop_product"])
        mock_scan.return_value["product"]["id"] = str(own_product.pk)
        scan_file2 = make_test_image("camera2.jpg")
        resp2 = self.client.post(
            "/api/products/scan/",
            {"image": scan_file2, "shop_id": str(self.shop.id)},
            format="multipart",
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_scan.call_args.kwargs["owner_shop_id"], self.shop.pk)
        shop_prod = resp2.data.get("shop_product")
        self.assertIsNotNone(shop_prod)
        self.assertEqual(shop_prod["id"], own_product.id)
        self.assertEqual(shop_prod["selling_price"], 42.0)
        self.assertEqual(shop_prod["stock_quantity"], 15.0)

    @patch("products.scan_views.scan_image")
    def test_customer_scan_excludes_unpublished_shops_and_products(self, ai_scan):
        self.client.force_authenticate(user=CustomUser.objects.create_user(
            username="customer_scan", email="customer_scan@example.test",
        ))
        self.other_shop.status = Shop.Status.SUSPENDED
        self.other_shop.save(update_fields=["status"])
        def product(shop, product_status):
            return Product.objects.create(
                shop=shop, name="Tea", mrp=10, selling_price=9, cost_price=7,
                status=product_status, stock_quantity=1,
            )

        live = product(self.shop, Product.Status.PUBLISHED)
        draft = product(self.shop, Product.Status.DRAFT)
        suspended = product(self.other_shop, Product.Status.PUBLISHED)
        result = {
            "found": True,
            "confidence": 0.9,
            "product": {"id": str(live.pk)},
            "all_matching_products": [{"id": str(live.pk)}, {"id": str(suspended.pk)}],
            "shops": [{"shop_id": self.shop.pk}, {"shop_id": self.other_shop.pk}],
            "suggestions": [{"id": str(draft.pk)}, {"id": str(suspended.pk)}, {"id": "999999"}],
        }
        ai_scan.return_value = result
        response = self.client.post(
            "/api/products/scan/", {"image": make_test_image()}, format="multipart",
        )
        self.assertTrue(response.data["found"])
        self.assertEqual([row["id"] for row in response.data["all_matching_products"]], [str(live.pk)])
        self.assertEqual([row["shop_id"] for row in response.data["shops"]], [self.shop.pk])
        self.assertEqual(response.data["suggestions"], [])
        self.assertNotIn("owner_shop_id", ai_scan.call_args.kwargs)

        ai_scan.return_value = {"found": True, "product": {"id": str(suspended.pk)}}
        response = self.client.post(
            "/api/products/scan/", {"image": make_test_image()}, format="multipart",
        )
        self.assertFalse(response.data["found"])
        self.assertIsNone(response.data["product"])


@override_settings(AI_INTERNAL_KEY="isolated-test-key", AI_SERVICE_URL="http://ai.example.test")
@override_settings(CACHES={
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "owner-match-tests",
    },
})
class OwnerMatchTests(TestCase):
    url = "/api/products/match/"

    @classmethod
    def setUpTestData(cls):
        cls.owner = cls.make_user("owner", CustomUser.Role.SHOP_OWNER)
        other_owner = cls.make_user("other", CustomUser.Role.SHOP_OWNER)
        cls.shop = Shop.objects.create(owner=cls.owner, name="Authorized shop", status=Shop.Status.PUBLISHED)
        cls.other_shop = Shop.objects.create(owner=other_owner, name="Other shop", status=Shop.Status.PUBLISHED)
        cls.worker = cls.make_user(
            "worker", CustomUser.Role.SHOP_WORKER, assigned_shop=cls.shop,
            is_worker_active=True, can_confirm_bills=True,
        )
        cls.customer = cls.make_user("customer", CustomUser.Role.CUSTOMER)
        cls.product = cls.make_product(cls.shop)
        cls.other_product = cls.make_product(cls.other_shop)
        cls.draft = cls.make_product(cls.shop, Product.Status.DRAFT)

    @staticmethod
    def make_user(name, role, **kwargs):
        return CustomUser.objects.create_user(
            username=name, email=f"{name}@example.test", role=role, **kwargs,
        )

    @staticmethod
    def make_product(shop, product_status=Product.Status.PUBLISHED):
        return Product.objects.create(
            shop=shop, name="Tea", mrp=10, selling_price="8.75", cost_price=7,
            stock_quantity="3.125", status=product_status, unit=Product.Unit.KG,
        )

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = APIClient()
        self.image = make_test_image().read()
        self.payload = {
            "image_base64": base64.b64encode(self.image).decode("ascii"),
            "similarity_threshold": 0.78,
        }

    def scan(self, **overrides):
        return self.client.post(self.url, self.payload | overrides, format="json")

    def match(self, product):
        return {
            "found": True, "confidence": 0.91,
            "product": {"id": str(product.pk), "price": 99, "stock_quantity": 400},
        }

    def worker_token(self):
        refresh = RefreshToken.for_user(self.worker)
        refresh["worker_code_version"] = self.worker.worker_code_version
        return str(refresh.access_token)

    @patch("products.ai_client.requests.post")
    def test_owner_request_scope_header_and_authoritative_response(self, post):
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = self.match(self.product)
        self.client.force_authenticate(self.owner)
        response = self.scan(shop_id=self.other_shop.pk, scope="customer")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["match_type"], "PRODUCT")
        self.assertEqual(response.data["similarity"], 0.91)
        self.assertEqual(response.data["matched_product"], {
            "product_id": self.product.pk, "name": "Tea", "category": "General",
            "brand": "", "size": "", "barcode": "", "shop_id": self.shop.pk,
            "selling_type": "KG", "cost_price": 7.0, "price_per_unit": 8.75,
            "quantity": 3.125, "unit": "KG",
        })
        self.assertEqual(post.call_args.args, ("http://ai.example.test/scan",))
        outbound = post.call_args.kwargs
        self.assertEqual(outbound["headers"], {"X-Internal-Key": "isolated-test-key"})
        self.assertEqual(outbound["data"]["scope"], "owner")
        self.assertEqual(outbound["data"]["shop_id"], self.shop.pk)
        self.assertEqual(outbound["files"]["image"], ("scan.jpg", self.image, "image/jpeg"))
        self.assertFalse(outbound["allow_redirects"])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("3.125"))
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(StockAdjustment.objects.exists())

    @patch("products.scan_views.scan_image")
    def test_worker_permissions_and_revocation(self, scan_image):
        scan_image.return_value = self.match(self.product)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.worker_token()}")
        response = self.scan()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["matched_product"]["product_id"], self.product.pk)
        self.assertEqual(scan_image.call_args.kwargs["owner_shop_id"], self.shop.pk)

        for changes in (
            {"can_confirm_bills": False}, {"assigned_shop": None},
            {"is_worker_active": False}, {"worker_code_version": self.worker.worker_code_version + 1},
        ):
            with self.subTest(changes=changes):
                scan_image.reset_mock()
                CustomUser.objects.filter(pk=self.worker.pk).update(**changes)
                self.assertIn(self.scan().status_code, (401, 403))
                scan_image.assert_not_called()
                self.worker.save(update_fields=list(changes))

    @patch("products.scan_views.scan_image")
    def test_customer_and_anonymous_denied(self, scan_image):
        self.assertIn(self.scan().status_code, (401, 403))
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.scan().status_code, 403)
        scan_image.assert_not_called()

    @patch("products.scan_views.scan_image")
    def test_no_match_contract_and_rejected_candidates(self, scan_image):
        self.client.force_authenticate(self.owner)
        results = [
            self.match(self.other_product), self.match(self.draft), {"found": False},
            {"found": True, "confidence": .99, "product": {"id": "999999"}},
            {"found": True, "confidence": .99, "product": {
                "id": self.product.pk, "store_id": self.other_shop.pk,
            }},
            self.match(self.product) | {"confidence": .77},
        ]
        for result in results:
            with self.subTest(result=result):
                scan_image.return_value = result | {"suggestions": [{"id": self.other_product.pk}]}
                response = self.scan()
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data, {
                    "match_type": "UNKNOWN", "matched_product": None, "candidates": [],
                    "message": "No matching product. Select a product manually.",
                })

    @patch("products.scan_views.scan_image")
    def test_invalid_and_oversized_images_are_rejected_before_ai(self, scan_image):
        self.client.force_authenticate(self.owner)
        unsupported = make_test_image(fmt="GIF").read()
        for raw in ("", "%%%%", base64.b64encode(b"not an image").decode(),
                    base64.b64encode(unsupported).decode()):
            with self.subTest(raw=raw[:20]):
                self.assertEqual(self.scan(image_base64=raw).status_code, 400)
        self.assertEqual(self.scan(capture_from_esp32=True, esp32_cam_url="http://camera.invalid").status_code, 400)
        self.assertEqual(self.client.post(self.url, "{", content_type="application/json").status_code, 400)
        self.assertEqual(self.scan(image_base64=base64.b64encode(b"x" * (MAX_SCAN_SIZE_BYTES + 1)).decode()).status_code, 413)
        self.assertEqual(self.client.post(
            self.url, b" " * (MAX_OWNER_REQUEST_BYTES + 1), content_type="application/json",
        ).status_code, 413)
        with patch("products.scan_views.MAX_OWNER_IMAGE_PIXELS", 100):
            self.assertEqual(self.scan().status_code, 413)
        for threshold in (True, "0.78", -1, 2):
            self.assertEqual(self.scan(similarity_threshold=threshold).status_code, 400)
        scan_image.assert_not_called()

    @patch("products.ai_client.requests.post")
    def test_scan_retries_only_connection_timeout(self, post):
        self.client.force_authenticate(self.owner)
        response = Mock(status_code=200)
        response.json.return_value = self.match(self.product)
        post.side_effect = [ConnectTimeout(), response]
        self.assertEqual(self.scan().status_code, 200)
        self.assertEqual(post.call_count, 2)
        post.reset_mock()
        post.side_effect = Timeout()
        self.assertEqual(self.scan().status_code, 503)
        self.assertEqual(post.call_count, 1)

    @patch("products.ai_client.requests.post")
    def test_timeout_http_error_bad_json_and_invalid_response_are_sanitized(self, post):
        self.client.force_authenticate(self.owner)
        for failure in (
            Timeout("internal detail"), ConnectionError("internal detail"),
            Mock(status_code=302), Mock(status_code=503),
            Mock(status_code=200, **{"json.side_effect": ValueError("internal detail")}),
            Mock(status_code=200, **{"json.return_value": ["internal detail"]}),
            Mock(status_code=200, **{"json.return_value": {"found": True}}),
        ):
            with self.subTest(failure=type(failure).__name__):
                post.side_effect = [failure]
                response = self.scan()
                self.assertEqual(response.status_code, 503, response.data)
                self.assertEqual(response.data, {"detail": "Product scanning is temporarily unavailable."})
        with override_settings(AI_INTERNAL_KEY=""):
            post.reset_mock()
            self.assertEqual(self.scan().status_code, 503)
            post.assert_not_called()


@override_settings(CACHES={
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "customer-scan-auth-tests",
    },
})
class CustomerScanAuthenticationTests(TestCase):
    password = "Synthetic-customer-passphrase-82!"
    scan_url = "/api/products/scan/"

    @classmethod
    def setUpTestData(cls):
        cls.customer = CustomUser.objects.create_user(
            username="scan_customer", email="scan_customer@example.test",
            password=cls.password, role=CustomUser.Role.CUSTOMER,
            is_email_verified=True, email_verification_required=True,
        )
        cls.shops = []
        cls.products = []
        for name, shop_status, price, stock in (
            ("First shop", Shop.Status.PUBLISHED, 21, 5),
            ("Second shop", Shop.Status.PUBLISHED, 19, 8),
            ("Suspended shop", Shop.Status.SUSPENDED, 10, 20),
        ):
            owner = CustomUser.objects.create_user(
                username=name.split()[0], email=f"{name.split()[0]}@example.test",
                role=CustomUser.Role.SHOP_OWNER, is_email_verified=True,
            )
            shop = Shop.objects.create(owner=owner, name=name, status=shop_status,
                                       latitude=12.97, longitude=77.59, show_location=True)
            cls.shops.append(shop)
            cls.products.append(Product.objects.create(
                shop=shop, name="Tea", mrp=25, cost_price=12, selling_price=price,
                stock_quantity=stock, status=Product.Status.PUBLISHED,
            ))

    def setUp(self):
        self.client = APIClient()

    def login(self):
        response = self.client.post(
            "/api/auth/login/",
            {"username": self.customer.email, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["user"]["role"], "CUSTOMER")
        return response.data["access"], response.data["refresh"]

    def scan(self, token):
        return self.client.post(
            self.scan_url,
            {"image": make_test_image(), "latitude": "12.97", "longitude": "77.59", "radius_km": "3"},
            format="multipart", HTTP_AUTHORIZATION=f"Bearer {token}",
        )

    @patch("products.scan_views.scan_image")
    def test_issued_customer_token_returns_public_prices_and_stock(self, ai_scan):
        access, _ = self.login()
        active = self.products[:2]
        products = [{"id": str(p.pk), "store_id": str(p.shop_id)} for p in self.products]
        shops = [{
            "shop_id": p.shop_id, "name": p.shop.name, "price": float(p.selling_price),
            "stock_quantity": float(p.stock_quantity), "distance_km": 1.2,
        } for p in self.products]
        ai_scan.return_value = {
            "found": True, "has_stock_nearby": True, "confidence": .91,
            "product": dict(products[0]), "all_matching_products": [dict(p) for p in products],
            "shops": [dict(s) for s in shops], "suggestions": [dict(products[-1])],
        }
        ai_scan.return_value["product"].update(cost_price=123, price=1000, image="http://internal/secret")
        ai_scan.return_value["shops"][1].update(stock_quantity=500, price=1000)
        response = self.scan(access)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["found"])
        self.assertTrue(response.data["has_stock_nearby"])
        self.assertEqual(response.data["product"]["id"], str(active[1].pk))
        self.assertEqual([row["product_id"] for row in response.data["shops"]], [p.pk for p in reversed(active)])
        self.assertEqual([row["price"] for row in response.data["shops"]], [19, 21])
        self.assertEqual([row["stock_quantity"] for row in response.data["shops"]], [8, 5])
        self.assertNotIn("cost_price", response.data["product"])
        self.assertNotIn("cost_price", response.data["all_matching_products"][1])
        self.assertIsNone(response.data["all_matching_products"][1]["image"])
        self.assertEqual(response.data["suggestions"], [])
        self.assertIsNone(response.data["shop_product"])
        self.assertEqual(ai_scan.call_args.kwargs["latitude"], 12.97)
        self.assertEqual(ai_scan.call_args.kwargs["longitude"], 77.59)
        self.assertEqual(ai_scan.call_args.kwargs["radius_km"], 3)
        self.assertNotIn("owner_shop_id", ai_scan.call_args.kwargs)

    @patch("products.scan_views.scan_image")
    def test_invalid_expired_tampered_and_refresh_tokens_denied(self, ai_scan):
        access, refresh = self.login()
        expired = AccessToken.for_user(self.customer)
        expired.set_exp(lifetime=timedelta(seconds=-30))
        unsigned, signature = access.rsplit(".", 1)
        wrong_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
        for label, token in (
            ("invalid", "invalid"), ("expired", str(expired)),
            ("tampered", f"{unsigned}.{wrong_signature}"), ("refresh", refresh),
        ):
            with self.subTest(label=label):
                self.assertEqual(self.scan(token).status_code, 401)
        ai_scan.assert_not_called()

    @patch("products.scan_views.scan_image")
    def test_activity_email_eligibility_and_account_existence_checked_after_login(self, ai_scan):
        access, _ = self.login()
        account = CustomUser.objects.filter(pk=self.customer.pk)
        account.update(is_active=False)
        self.assertEqual(self.scan(access).status_code, 401)
        account.update(is_active=True, is_email_verified=False)
        response = self.scan(access)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "email_verification_required")
        account.delete()
        self.assertEqual(self.scan(access).status_code, 401)
        ai_scan.assert_not_called()

    @patch("products.scan_views.scan_image")
    def test_customer_cannot_match_bill_or_access_admin_even_with_role_claim(self, ai_scan):
        access, _ = self.login()
        claimed = AccessToken.for_user(self.customer)
        claimed["role"] = "SHOP_OWNER"
        for token in (access, str(claimed)):
            with self.subTest(claimed=token != access):
                header = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
                match = self.client.post(
                    "/api/products/match/",
                    {"shop_id": self.shops[0].pk, "role": "SHOP_WORKER"},
                    format="json", **header,
                )
                self.assertEqual(match.status_code, 403)
                billing = self.client.post(
                    "/api/billing/invoices/", {}, format="json", **header,
                )
                self.assertEqual(billing.status_code, 403)
                self.assertEqual(self.client.get("/api/admin/me/", **header).status_code, 403)
        ai_scan.assert_not_called()

    @patch("products.scan_views.scan_image")
    def test_owner_django_jwt_still_requires_supabase(self, ai_scan):
        owner_token = str(AccessToken.for_user(self.shops[0].owner))
        self.assertEqual(self.scan(owner_token).status_code, 401)
        ai_scan.assert_not_called()
