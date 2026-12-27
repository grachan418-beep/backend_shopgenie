import io
from unittest.mock import patch
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import CustomUser, Shop
from products.models import Product, ProductImage


def make_test_image(filename="test.jpg", width=300, height=300, color="red", fmt="JPEG"):
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    img.save(buf, format=fmt)
    buf.seek(0)
    content_type = "image/jpeg" if fmt == "JPEG" else (f"image/{fmt.lower()}")
    return SimpleUploadedFile(filename, buf.read(), content_type=content_type)


class ShopVerificationAndProductPhotosTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import tempfile, shutil
        from django.conf import settings
        cls._temp_media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._temp_media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        import shutil
        cls._media_override.disable()
        shutil.rmtree(cls._temp_media, ignore_errors=True)
        super().tearDownClass()
    def setUp(self):
        # 1. Developer user
        self.dev = CustomUser.objects.create_user(
            username="dev_admin",
            email="dev_admin@shopgenie.internal",
            password="DevPassword123!",
            role=CustomUser.Role.DEVELOPER,
            is_email_verified=True,
        )

        # 2. Shop Owner A
        self.owner_a = CustomUser.objects.create_user(
            username="owner_a",
            email="owner_a@test.com",
            password="OwnerPassword123!",
            role=CustomUser.Role.SHOP_OWNER,
            is_email_verified=True,
        )
        self.shop_a = Shop.objects.create(
            owner=self.owner_a,
            name="Alpha Store",
            category="Grocery",
            status=Shop.Status.PENDING,
        )

        # 3. Shop Owner B
        self.owner_b = CustomUser.objects.create_user(
            username="owner_b",
            email="owner_b@test.com",
            password="OwnerPassword123!",
            role=CustomUser.Role.SHOP_OWNER,
            is_email_verified=True,
        )
        self.shop_b = Shop.objects.create(
            owner=self.owner_b,
            name="Beta Store",
            category="Electronics",
            status=Shop.Status.PUBLISHED,
        )

        # 4. Workers for Shop A
        self.worker_with_perm = CustomUser.objects.create_user(
            username="worker_inv",
            email="worker_inv@test.com",
            password="WorkerPassword123!",
            role=CustomUser.Role.SHOP_WORKER,
            assigned_shop=self.shop_a,
            can_manage_inventory=True,
            can_view_products=True,
            is_worker_active=True,
        )
        self.worker_without_perm = CustomUser.objects.create_user(
            username="worker_no_inv",
            email="worker_no_inv@test.com",
            password="WorkerPassword123!",
            role=CustomUser.Role.SHOP_WORKER,
            assigned_shop=self.shop_a,
            can_manage_inventory=False,
            can_view_products=True,
            is_worker_active=True,
        )

        # 5. Customer
        self.customer = CustomUser.objects.create_user(
            username="customer_user",
            email="customer@test.com",
            password="CustomerPassword123!",
            role=CustomUser.Role.CUSTOMER,
            is_email_verified=True,
        )

        self.client = APIClient()

    # -------------------------------------------------------------------------
    # TASK 1: Shop Status & Verification Tests
    # -------------------------------------------------------------------------
    def test_shop_status_default_is_pending(self):
        new_shop = Shop.objects.create(name="New Fresh Store")
        self.assertEqual(new_shop.status, Shop.Status.PENDING)
        self.assertEqual(new_shop.rejection_reason, "")

    def test_my_shop_exposes_status_and_rejection_reason_read_only(self):
        self.client.force_authenticate(user=self.owner_a)
        res = self.client.get("/api/shops/my_shop/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "PENDING")
        self.assertEqual(res.data["rejection_reason"], "")

        # Try to modify status and rejection_reason via PATCH
        patch_res = self.client.patch(
            "/api/shops/my_shop/",
            {"status": "PUBLISHED", "rejection_reason": "I approve myself"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.shop_a.refresh_from_db()
        self.assertEqual(self.shop_a.status, Shop.Status.PENDING)
        self.assertEqual(self.shop_a.rejection_reason, "")

    def test_admin_approve_and_publish_endpoints(self):
        self.client.force_authenticate(user=self.dev)
        self.shop_a.rejection_reason = "Previously rejected"
        self.shop_a.status = Shop.Status.SUSPENDED
        self.shop_a.save()

        # Call approve
        res = self.client.post(f"/api/admin/shops/{self.shop_a.pk}/approve/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "PUBLISHED")
        self.assertEqual(res.data["rejection_reason"], "")
        self.shop_a.refresh_from_db()
        self.assertEqual(self.shop_a.status, Shop.Status.PUBLISHED)
        self.assertEqual(self.shop_a.rejection_reason, "")

        # Call publish (alias to approve)
        self.shop_a.status = Shop.Status.DRAFT
        self.shop_a.rejection_reason = "Draft notes"
        self.shop_a.save()
        res_pub = self.client.post(f"/api/admin/shops/{self.shop_a.pk}/publish/")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        self.assertEqual(res_pub.data["status"], "PUBLISHED")
        self.assertEqual(res_pub.data["rejection_reason"], "")

    def test_admin_reject_requires_reason(self):
        self.client.force_authenticate(user=self.dev)
        # Empty body
        res = self.client.post(f"/api/admin/shops/{self.shop_a.pk}/reject/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reason", res.data)

        # Blank reason
        res_blank = self.client.post(f"/api/admin/shops/{self.shop_a.pk}/reject/", {"reason": "   "}, format="json")
        self.assertEqual(res_blank.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_reject_success(self):
        self.client.force_authenticate(user=self.dev)
        res = self.client.post(
            f"/api/admin/shops/{self.shop_a.pk}/reject/",
            {"reason": "Invalid business license uploaded."},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "SUSPENDED")
        self.assertEqual(res.data["rejection_reason"], "Invalid business license uploaded.")
        self.shop_a.refresh_from_db()
        self.assertEqual(self.shop_a.status, Shop.Status.SUSPENDED)
        self.assertEqual(self.shop_a.rejection_reason, "Invalid business license uploaded.")

    def test_admin_shops_filter_by_pending(self):
        self.client.force_authenticate(user=self.dev)
        res = self.client.get("/api/admin/shops/?status=PENDING")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data)
        ids = [item["id"] for item in results]
        self.assertIn(self.shop_a.pk, ids)
        self.assertNotIn(self.shop_b.pk, ids)

    def test_customer_shop_list_hides_pending_and_suspended(self):
        # shop_a is PENDING, shop_b is PUBLISHED
        suspended_shop = Shop.objects.create(name="Suspended Shop", status=Shop.Status.SUSPENDED)
        draft_shop = Shop.objects.create(name="Draft Shop", status=Shop.Status.DRAFT)

        res = self.client.get("/api/shops/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data)
        shop_ids = [s["id"] for s in results]
        self.assertIn(self.shop_b.pk, shop_ids)
        self.assertNotIn(self.shop_a.pk, shop_ids)
        self.assertNotIn(suspended_shop.pk, shop_ids)
        self.assertNotIn(draft_shop.pk, shop_ids)

        # Direct detail call for non-published returns 404
        detail_res = self.client.get(f"/api/shops/{self.shop_a.pk}/")
        self.assertEqual(detail_res.status_code, status.HTTP_404_NOT_FOUND)

    # -------------------------------------------------------------------------
    # TASK 2 & 3: Multi-Photo Upload & Validation Tests
    # -------------------------------------------------------------------------
    def test_multipart_create_success(self):
        self.client.force_authenticate(user=self.owner_b)
        disp = make_test_image("display.jpg", 300, 300)
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)

        data = {
            "shop": self.shop_b.pk,
            "name": "Organic Milk",
            "category": "Dairy",
            "mrp": "60.00",
            "selling_price": "55.00",
            "cost_price": "45.00",
            "stock_quantity": "25.000",
            "unit": "LITER",
            "display_image": disp,
            "ai_images": [ai1, ai2],
        }

        res = self.client.post("/api/products/", data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        prod = Product.objects.get(pk=res.data["id"])
        self.assertEqual(prod.images.count(), 3)
        self.assertEqual(prod.images.filter(kind=ProductImage.Kind.DISPLAY).count(), 1)
        self.assertEqual(prod.images.filter(kind=ProductImage.Kind.AI).count(), 2)
        self.assertTrue(prod.image_url.startswith("http"))
        self.assertEqual(res.data["ai_image_count"], 2)
        self.assertEqual(res.data["images_missing"], False)

    @override_settings(AI_INTERNAL_KEY="fixture-only-key")
    def test_media_visibility_and_reference_access(self):
        product = Product.objects.create(
            shop=self.shop_b, name="Tea", mrp=10, cost_price=4, selling_price=8, status="PUBLISHED",
        )
        display = ProductImage.objects.create(product=product, kind="DISPLAY", image=make_test_image())
        ref = ProductImage.objects.create(product=product, kind="AI", image=make_test_image())
        self.assertEqual(self.client.get(display.image.url).status_code, 200)
        self.assertEqual(self.client.get(ref.image.url).status_code, 404)
        path = f"/api/internal/references/{product.pk}/{ref.image.name.split('/')[-1]}"
        self.assertEqual(self.client.get(path).status_code, 404)
        headers = {"HTTP_X_INTERNAL_KEY": "fixture-only-key"}
        self.assertEqual(self.client.get(path, **headers).status_code, 200)
        self.assertEqual(self.client.get(path.replace(f"/{product.pk}/", "/99999/"), **headers).status_code, 404)
        product.status = "ARCHIVED"
        product.save()
        self.assertEqual(self.client.get(path, **headers).status_code, 404)
        self.assertEqual(self.client.get(display.image.url).status_code, 404)

    @override_settings(AI_INTERNAL_KEY="fixture-only-key",
                       SUPABASE_URL="https://storage.example.test",
                       SUPABASE_MEDIA_BUCKET="catalog", SUPABASE_STORAGE_KEY="sb_secret_fixture")
    @patch("products.views.sync_product_to_ai")
    @patch("shopgenie.storage.requests.request")
    def test_private_images_through_authorized_endpoints(self, request, sync):
        from requests import Response
        from shopgenie.storage import PrivateMediaStorage

        objects = {}

        def store(method, url, **kwargs):
            self.assertFalse(kwargs["allow_redirects"])
            self.assertEqual(kwargs["headers"]["apikey"], "sb_secret_fixture")
            response = Response()
            response.status_code = 200
            response._content = b""
            response._content_consumed = True
            if method == "DELETE":
                objects.pop(kwargs["json"]["prefixes"][0])
                return response
            name = url.split("/catalog/")[-1]
            if method == "POST":
                self.assertNotIn(name, objects)
                objects[name] = kwargs["data"]
            elif method == "GET":
                response._content = objects[name]
            elif name not in objects:
                response.status_code = 404
            return response

        request.side_effect = store
        product = Product.objects.create(
            shop=self.shop_b, name="Tea", mrp=10, cost_price=4, selling_price=8, status="PUBLISHED",
        )
        path = f"/api/products/{product.pk}/images/"
        field = ProductImage._meta.get_field("image")
        with patch.object(field, "storage", PrivateMediaStorage()):
            for user in (self.owner_a, self.customer):
                self.client.force_authenticate(user=user)
                denied = self.client.post(path, {"display_image": make_test_image()}, format="multipart")
                self.assertEqual(denied.status_code, 403)
            self.assertFalse(objects)
            self.client.force_authenticate(user=self.owner_b)
            upload = self.client.post(path, {
                "display_image": make_test_image(),
                "ai_images": [make_test_image(f"{c}.jpg", color=c) for c in ("red", "green", "blue")],
            }, format="multipart")
            self.assertIn(upload.status_code, (200, 201), upload.data)
            self.assertEqual(len(objects), 4)
            display = product.images.get(kind="DISPLAY").image
            ref = product.images.filter(kind="AI").first()
            source = ref.image.name
            internal = f"/api/internal/references/{product.pk}/{source.split('/')[-1]}"
            self.client.force_authenticate(user=self.customer)
            self.assertEqual(b"".join(self.client.get(display.url).streaming_content), objects[display.name])
            from customer_legacy_compat import _product_payload
            from django.test import RequestFactory
            public = RequestFactory().get("/", secure=True, HTTP_HOST="testserver")
            product.image_url = "http://127.0.0.1:8000/old.jpg"
            self.assertEqual(_product_payload(product, public)["imageUrls"],
                             ["https://testserver" + display.url])
            self.assertEqual(self.client.get(ref.image.url).status_code, 404)
            self.assertEqual(self.client.get(internal).status_code, 404)
            response = self.client.get(internal, HTTP_X_INTERNAL_KEY="fixture-only-key")
            self.assertEqual(b"".join(response.streaming_content), objects[source])
            for user in (self.customer, self.owner_a):
                self.client.force_authenticate(user=user)
                self.assertEqual(self.client.get(f"{path}{ref.pk}/?signed=1").status_code, 403)
                self.assertEqual(self.client.delete(f"{path}{ref.pk}/").status_code, 403)
            self.client.force_authenticate(user=self.owner_b)
            with patch.object(field.storage, "signed_url", return_value="https://storage.example.test/image") as sign:
                signed = self.client.get(f"{path}{ref.pk}/?signed=1")
                self.assertEqual(signed.status_code, 200)
                self.assertEqual(signed["Cache-Control"], "private, no-store")
                sign.assert_called_once_with(source)
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.client.delete(f"{path}{ref.pk}/").status_code, 200)
            self.assertNotIn(source, objects)
            self.assertEqual(len(objects), 3)

    def test_multipart_create_missing_display_image(self):
        self.client.force_authenticate(user=self.owner_b)
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)

        data = {
            "shop": self.shop_b.pk,
            "name": "Almond Butter",
            "category": "Grocery",
            "mrp": "200.00",
            "selling_price": "180.00",
            "cost_price": "140.00",
            "stock_quantity": "10.000",
            "unit": "PIECE",
            "ai_images": [ai1, ai2],
        }
        res = self.client.post("/api/products/", data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("display_image", res.data)

    def test_multipart_create_invalid_ai_image_counts(self):
        self.client.force_authenticate(user=self.owner_b)
        disp = make_test_image("display.jpg", 300, 300)

        # 0 AI images
        data_0 = {
            "shop": self.shop_b.pk,
            "name": "Item 0",
            "category": "Grocery",
            "mrp": "50.00",
            "selling_price": "40.00",
            "cost_price": "30.00",
            "stock_quantity": "5",
            "unit": "PIECE",
            "display_image": disp,
        }
        res_0 = self.client.post("/api/products/", data_0, format="multipart")
        self.assertEqual(res_0.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ai_images", res_0.data)

        # 1 AI image
        ai1 = make_test_image("ai1.jpg", 300, 300)
        data_1 = dict(data_0, ai_images=[ai1], display_image=make_test_image("d.jpg", 300, 300))
        res_1 = self.client.post("/api/products/", data_1, format="multipart")
        self.assertEqual(res_1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ai_images", res_1.data)

        # 4 AI images
        ai_list_4 = [make_test_image(f"ai{i}.jpg", 300, 300) for i in range(4)]
        data_4 = dict(data_0, ai_images=ai_list_4, display_image=make_test_image("d.jpg", 300, 300))
        res_4 = self.client.post("/api/products/", data_4, format="multipart")
        self.assertEqual(res_4.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ai_images", res_4.data)

    def test_multipart_create_wrong_file_type(self):
        self.client.force_authenticate(user=self.owner_b)
        fake_file = SimpleUploadedFile("fake.txt", b"not an image", content_type="text/plain")
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)

        data = {
            "shop": self.shop_b.pk,
            "name": "Bad File Item",
            "category": "Grocery",
            "mrp": "50.00",
            "selling_price": "40.00",
            "cost_price": "30.00",
            "stock_quantity": "5",
            "unit": "PIECE",
            "display_image": fake_file,
            "ai_images": [ai1, ai2],
        }
        res = self.client.post("/api/products/", data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("display_image", res.data)

    def test_multipart_create_image_too_small(self):
        self.client.force_authenticate(user=self.owner_b)
        small_disp = make_test_image("small.jpg", 100, 100)
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)

        data = {
            "shop": self.shop_b.pk,
            "name": "Small Image Item",
            "category": "Grocery",
            "mrp": "50.00",
            "selling_price": "40.00",
            "cost_price": "30.00",
            "stock_quantity": "5",
            "unit": "PIECE",
            "display_image": small_disp,
            "ai_images": [ai1, ai2],
        }
        res = self.client.post("/api/products/", data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("display_image", res.data)

    def test_legacy_json_create_without_images(self):
        self.client.force_authenticate(user=self.owner_b)
        data = {
            "shop": self.shop_b.pk,
            "name": "Legacy Product",
            "category": "Pantry",
            "mrp": "100.00",
            "selling_price": "90.00",
            "cost_price": "70.00",
            "stock_quantity": "15.000",
            "unit": "PIECE",
        }
        res = self.client.post("/api/products/", data, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.data["ai_sync_status"], "NOT_SYNCED")
        self.assertEqual(res.data["images_missing"], True)
        self.assertEqual(res.data["ai_image_count"], 0)

    def test_add_and_delete_images_on_existing_product(self):
        self.client.force_authenticate(user=self.owner_b)
        product = Product.objects.create(
            shop=self.shop_b,
            name="Target Item",
            category="Snacks",
            mrp=50,
            selling_price=40,
            cost_price=30,
            stock_quantity=10,
        )

        disp = make_test_image("d.jpg", 300, 300)
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)
        ai3 = make_test_image("ai3.jpg", 300, 300)

        # Upload 1 display and 3 AI images
        upload_res = self.client.post(
            f"/api/products/{product.pk}/images/",
            {"display_image": disp, "ai_images": [ai1, ai2, ai3]},
            format="multipart",
        )
        self.assertEqual(upload_res.status_code, status.HTTP_200_OK)
        self.assertEqual(upload_res.data["ai_image_count"], 3)
        self.assertTrue(bool(upload_res.data["display_image_url"]))

        path = f"/api/products/{product.pk}/images/"
        over_limit = self.client.post(
            path, {"ai_images": [make_test_image("extra.jpg")]}, format="multipart",
        )
        self.assertEqual(over_limit.status_code, 400)
        self.assertEqual(product.images.filter(kind=ProductImage.Kind.AI).count(), 3)
        with patch("products.views.sync_product_to_ai") as sync:
            with self.captureOnCommitCallbacks(execute=True):
                retry = self.client.post(path, {"retry": "true"}, format="multipart")
            self.assertEqual(retry.status_code, 202)
            sync.assert_called_once_with(product.pk)

        disp_img = product.images.get(kind=ProductImage.Kind.DISPLAY)
        ai_images = list(product.images.filter(kind=ProductImage.Kind.AI))

        # Try to delete DISPLAY image -> 400
        del_disp_res = self.client.delete(f"/api/products/{product.pk}/images/{disp_img.pk}/")
        self.assertEqual(del_disp_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Delete 1 AI image (down from 3 to 2) -> 200 OK
        del_ai_res = self.client.delete(f"/api/products/{product.pk}/images/{ai_images[0].pk}/")
        self.assertEqual(del_ai_res.status_code, status.HTTP_200_OK)
        self.assertEqual(product.images.filter(kind=ProductImage.Kind.AI).count(), 2)

        # Try to delete another AI image (would drop below 2) -> 400 Bad Request
        del_ai_res2 = self.client.delete(f"/api/products/{product.pk}/images/{ai_images[1].pk}/")
        self.assertEqual(del_ai_res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(product.images.filter(kind=ProductImage.Kind.AI).count(), 2)

    def test_invalid_replacement_preserves_existing_display_and_photos(self):
        self.client.force_authenticate(user=self.owner_b)
        product = Product.objects.create(
            shop=self.shop_b, name="Fixture", mrp=50, selling_price=40, cost_price=30,
        )
        original = ProductImage.objects.create(
            product=product, kind=ProductImage.Kind.DISPLAY, image=make_test_image("old.jpg"),
        )
        path = f"/api/products/{product.id}/images/"
        response = self.client.post(path, {
            "display_image": make_test_image("new.jpg"), "replace_ai": "true",
            "ai_images": [make_test_image("one.jpg")],
        }, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(product.images.values_list("id", flat=True)), [original.id])
        self.assertTrue(original.image.storage.exists(original.image.name))
        self.assertEqual(self.client.get(path).data["images"][0]["id"], original.id)
        preview = self.client.get(f"{path}{original.id}/")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview["Cache-Control"], "private, no-store")
        self.assertTrue(b"".join(preview.streaming_content))

        self.client.force_authenticate(user=self.owner_a)
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get(f"{path}{original.id}/").status_code, 403)
        self.assertEqual(self.client.post(path, {"retry": "true"}, format="multipart").status_code, 403)

    def test_owner_cannot_move_product_to_other_shop(self):
        self.client.force_authenticate(user=self.owner_b)
        product = Product.objects.create(
            shop=self.shop_b, name="Fixture", mrp=50, selling_price=40, cost_price=30,
        )
        response = self.client.patch(
            f"/api/products/{product.id}/", {"shop": self.shop_a.id}, format="json",
        )
        self.assertEqual(response.status_code, 403)
        product.refresh_from_db()
        self.assertEqual(product.shop_id, self.shop_b.id)

    def test_permission_checks_on_product_and_images(self):
        # 1. Anonymous user blocked
        res_anon = self.client.post("/api/products/", {"name": "Test"}, format="json")
        self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Customer user blocked
        self.client.force_authenticate(user=self.customer)
        res_cust = self.client.post(
            "/api/products/",
            {"shop": self.shop_b.pk, "name": "Item", "mrp": 10, "selling_price": 10, "cost_price": 5},
            format="json",
        )
        self.assertEqual(res_cust.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Owner A cannot add product to Shop B
        self.client.force_authenticate(user=self.owner_a)
        res_wrong_owner = self.client.post(
            "/api/products/",
            {"shop": self.shop_b.pk, "name": "Item", "mrp": 10, "selling_price": 10, "cost_price": 5},
            format="json",
        )
        self.assertEqual(res_wrong_owner.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Worker with inventory permission can add product to their assigned shop (Shop A)
        self.client.force_authenticate(user=self.worker_with_perm)
        res_worker_ok = self.client.post(
            "/api/products/",
            {"shop": self.shop_a.pk, "name": "Worker Product", "mrp": 10, "selling_price": 10, "cost_price": 5},
            format="json",
        )
        self.assertEqual(res_worker_ok.status_code, status.HTTP_201_CREATED)

        # 5. Worker without inventory permission blocked
        self.client.force_authenticate(user=self.worker_without_perm)
        res_worker_blocked = self.client.post(
            "/api/products/",
            {"shop": self.shop_a.pk, "name": "Worker Product 2", "mrp": 10, "selling_price": 10, "cost_price": 5},
            format="json",
        )
        self.assertEqual(res_worker_blocked.status_code, status.HTTP_403_FORBIDDEN)

    def test_customer_endpoint_hides_ai_urls(self):
        # Create product with display and AI images
        self.client.force_authenticate(user=self.owner_b)
        disp = make_test_image("d.jpg", 300, 300)
        ai1 = make_test_image("ai1.jpg", 300, 300)
        ai2 = make_test_image("ai2.jpg", 300, 300)

        create_res = self.client.post(
            "/api/products/",
            {
                "shop": self.shop_b.pk,
                "name": "Customer View Item",
                "category": "Pantry",
                "mrp": "100.00",
                "selling_price": "90.00",
                "cost_price": "70.00",
                "stock_quantity": "15.000",
                "unit": "PIECE",
                "status": "PUBLISHED",
                "display_image": disp,
                "ai_images": [ai1, ai2],
            },
            format="multipart",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        prod_id = create_res.data["id"]

        # Request as unauthenticated customer
        self.client.logout()
        res = self.client.get(f"/api/products/{prod_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("display_image_url", res.data)
        self.assertIn("ai_image_count", res.data)
        self.assertEqual(res.data["ai_image_count"], 2)
        # Verify no AI image URLs are leaked
        self.assertNotIn("images", res.data)
        self.assertNotIn("ai_images", res.data)
        self.assertNotIn("ai_image_urls", res.data)

