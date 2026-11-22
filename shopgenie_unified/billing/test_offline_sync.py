from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from accounts.models import Shop
from products.models import Product
from billing.models import Invoice

User = get_user_model()


def make_owner(email, username, shop_name):
    u = User.objects.create_user(email=email, username=username, password="pass12345", role="SHOP_OWNER")
    s = Shop.objects.create(owner=u, name=shop_name, status="PUBLISHED")
    return u, s


def make_product(shop, name, stock, price="10.00", status="PUBLISHED"):
    return Product.objects.create(
        shop=shop,
        name=name,
        mrp=Decimal("15"),
        selling_price=Decimal(price),
        cost_price=Decimal("6"),
        stock_quantity=Decimal(stock),
        status=status,
    )


class BillingOfflineSyncTests(TestCase):
    def setUp(self):
        self.owner, self.shop = make_owner("owner_sync@billing.com", "sync_owner", "Billing Shop")
        self.product = make_product(self.shop, "Offline Item", Decimal("10"), "10.00")
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_invoice_idempotency_same_payload_returns_200(self):
        key = "offline-key-1"
        payload = {
            "idempotency_key": key,
            "items": [{"product": self.product.id, "quantity": "2"}],
        }

        # First call -> 201 Created
        r1 = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.content)
        self.assertEqual(Invoice.objects.filter(shop=self.shop).count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("8"))

        # Second call with same key and payload -> 200 OK, stock not double-deducted
        r2 = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(r2.status_code, status.HTTP_200_OK, r2.content)
        self.assertEqual(r2.data["id"], r1.data["id"])
        self.assertEqual(Invoice.objects.filter(shop=self.shop).count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("8"))

    def test_invoice_client_created_at_stored_and_returned(self):
        now = timezone.now()
        past_time = now - timedelta(hours=2)
        key = "offline-key-time"
        payload = {
            "idempotency_key": key,
            "client_created_at": past_time.isoformat(),
            "items": [{"product": self.product.id, "quantity": "1"}],
        }

        # Create
        res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        inv_id = res.data["id"]
        self.assertIsNotNone(res.data.get("client_created_at"))

        # Retrieve
        detail_res = self.client.get(f"/api/invoices/{inv_id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK, detail_res.content)
        self.assertIsNotNone(detail_res.data.get("client_created_at"))

        # List
        list_res = self.client.get("/api/invoices/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK, list_res.content)
        self.assertTrue(any(inv["id"] == inv_id and inv.get("client_created_at") is not None for inv in list_res.data))

        # Repeat (idempotent 200)
        repeat_res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(repeat_res.status_code, status.HTTP_200_OK, repeat_res.content)
        self.assertIsNotNone(repeat_res.data.get("client_created_at"))

    def test_future_client_created_at_rejected(self):
        future_time = timezone.now() + timedelta(minutes=10)
        payload = {
            "idempotency_key": "offline-key-future",
            "client_created_at": future_time.isoformat(),
            "items": [{"product": self.product.id, "quantity": "1"}],
        }
        res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn("client_created_at", str(res.data))

    def test_insufficient_stock_error_format(self):
        payload = {
            "idempotency_key": "offline-key-stock-fail",
            "items": [{"product": self.product.id, "quantity": "50"}],
        }
        res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn("detail", res.data)
        self.assertIn("Offline Item", res.data["detail"])
        self.assertIn("items", res.data)
        items_err = res.data["items"]
        self.assertIsInstance(items_err, list)
        self.assertEqual(len(items_err), 1)
        self.assertEqual(int(items_err[0]["product_id"]), self.product.id)
        self.assertEqual(float(items_err[0]["available"]), 10.0)

    def test_flutter_invoice_offline_sync(self):
        past_time = timezone.now() - timedelta(minutes=15)
        payload = {
            "idempotency_key": "flutter-offline-1",
            "client_created_at": past_time.isoformat(),
            "items": [{"product_id": self.product.id, "quantity": "3"}],
        }
        # First call -> 201
        r1 = self.client.post("/api/billing/invoices/", payload, format="json")
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.content)
        self.assertIsNotNone(r1.data.get("client_created_at"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("7"))

        # Second call -> 200
        r2 = self.client.post("/api/billing/invoices/", payload, format="json")
        self.assertEqual(r2.status_code, status.HTTP_200_OK, r2.content)
        self.assertEqual(r2.data["id"], r1.data["id"])
        self.assertIsNotNone(r2.data.get("client_created_at"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("7"))

        # Future client_created_at -> 400
        future_payload = {
            "idempotency_key": "flutter-offline-future",
            "client_created_at": (timezone.now() + timedelta(minutes=10)).isoformat(),
            "items": [{"product_id": self.product.id, "quantity": "1"}],
        }
        rfuture = self.client.post("/api/billing/invoices/", future_payload, format="json")
        self.assertEqual(rfuture.status_code, status.HTTP_400_BAD_REQUEST, rfuture.content)

        # Insufficient stock error format
        fail_payload = {
            "idempotency_key": "flutter-offline-stock-fail",
            "items": [{"product_id": self.product.id, "quantity": "999"}],
        }
        rfail = self.client.post("/api/billing/invoices/", fail_payload, format="json")
        self.assertEqual(rfail.status_code, status.HTTP_400_BAD_REQUEST, rfail.content)
        self.assertIn("detail", rfail.data)
        self.assertIn("Offline Item", rfail.data["detail"])
        self.assertIn("items", rfail.data)
        self.assertEqual(int(rfail.data["items"][0]["product_id"]), self.product.id)
        self.assertEqual(float(rfail.data["items"][0]["available"]), 7.0)
