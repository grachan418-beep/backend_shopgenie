import io
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch
from PIL import Image

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import CustomUser, Shop
from products.models import Product, ProductImage
from products.ai_client import AIServiceError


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
    def test_scan_shop_id_of_another_owner_shop_product_is_null(self, mock_scan):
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

        # Passing other_shop.id which caller does NOT own
        scan_file = make_test_image("camera.jpg")
        resp = self.client.post(
            "/api/products/scan/",
            {"image": scan_file, "shop_id": str(self.other_shop.id)},
            format="multipart",
        )

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(resp.data.get("shop_product"))

        # Now pass own shop.id -> shop_product should be found if it exists in own shop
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

        scan_file2 = make_test_image("camera2.jpg")
        resp2 = self.client.post(
            "/api/products/scan/",
            {"image": scan_file2, "shop_id": str(self.shop.id)},
            format="multipart",
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        shop_prod = resp2.data.get("shop_product")
        self.assertIsNotNone(shop_prod)
        self.assertEqual(shop_prod["id"], own_product.id)
        self.assertEqual(shop_prod["selling_price"], 42.0)
        self.assertEqual(shop_prod["stock_quantity"], 15.0)
