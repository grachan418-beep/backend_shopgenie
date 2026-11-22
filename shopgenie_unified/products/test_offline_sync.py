import uuid
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from accounts.models import Shop
from products.models import Product

User = get_user_model()


class ProductOfflineSyncTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner_sync@test.com",
            username="owner_sync",
            password="pass12345",
            role="SHOP_OWNER",
        )
        self.shop = Shop.objects.create(owner=self.owner, name="Sync Shop", status="PUBLISHED")
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_product_deduplication_by_client_uuid(self):
        c_uuid = str(uuid.uuid4())
        payload = {
            "shop": self.shop.id,
            "name": "Sync Product",
            "mrp": "15.00",
            "selling_price": "12.00",
            "cost_price": "8.00",
            "stock_quantity": "5",
            "unit": "PIECE",
            "status": "PUBLISHED",
            "client_uuid": c_uuid,
        }

        # First creation -> 201 Created
        res1 = self.client.post("/api/products/", payload, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.content)
        self.assertEqual(Product.objects.filter(shop=self.shop).count(), 1)
        self.assertEqual(res1.data["client_uuid"], c_uuid)
        prod_id = res1.data["id"]

        # Second creation with identical client_uuid -> 200 OK, same product returned
        res2 = self.client.post("/api/products/", payload, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK, res2.content)
        self.assertEqual(Product.objects.filter(shop=self.shop).count(), 1)
        self.assertEqual(res2.data["id"], prod_id)
        self.assertEqual(res2.data["client_uuid"], c_uuid)

    def test_product_creation_without_client_uuid(self):
        payload = {
            "shop": self.shop.id,
            "name": "No UUID Product",
            "mrp": "20.00",
            "selling_price": "18.00",
            "cost_price": "10.00",
            "stock_quantity": "2",
            "unit": "PIECE",
            "status": "PUBLISHED",
        }
        res = self.client.post("/api/products/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertIsNone(res.data.get("client_uuid"))
        self.assertEqual(Product.objects.filter(shop=self.shop).count(), 1)
