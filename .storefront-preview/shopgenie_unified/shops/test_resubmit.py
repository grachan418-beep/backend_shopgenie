from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from accounts.models import Shop

User = get_user_model()

def make_owner(email, username):
    return User.objects.create_user(email=email, username=username, password="pass12345", role="SHOP_OWNER")

def make_customer(email, username):
    return User.objects.create_user(email=email, username=username, password="pass12345", role="CUSTOMER")

class ShopResubmitTests(TestCase):
    def setUp(self):
        # owner with a shop (default will be overridden in each test as needed)
        self.owner = make_owner("owner@x.com", "owner")
        self.shop = Shop.objects.create(
            owner=self.owner,
            name="My Shop",
            category="Grocery",
            status="PUBLISHED",
            address="123 Main St",
            phone="555-0000",
            business_hours="9-5",
            rating="4.50",
        )
        self.customer = make_customer("cust@x.com", "cust")
        self.client = APIClient()

    def _auth_owner(self):
        c = APIClient()
        c.force_authenticate(user=self.owner)
        return c

    def _auth_customer(self):
        c = APIClient()
        c.force_authenticate(user=self.customer)
        return c

    def test_resubmit_suspended_with_reason_success(self):
        # set shop to SUSPENDED with a rejection reason
        self.shop.status = "SUSPENDED"
        self.shop.rejection_reason = "Not compliant"
        self.shop.save(update_fields=["status", "rejection_reason"])
        c = self._auth_owner()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, "PENDING")
        self.assertEqual(self.shop.rejection_reason, "Not compliant")

    def test_resubmit_published_fails(self):
        # shop is PUBLISHED
        self.shop.status = "PUBLISHED"
        self.shop.save(update_fields=["status"])
        c = self._auth_owner()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content)

    def test_resubmit_pending_fails(self):
        self.shop.status = "PENDING"
        self.shop.save(update_fields=["status"])
        c = self._auth_owner()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content)

    def test_resubmit_suspended_empty_reason_fails(self):
        self.shop.status = "SUSPENDED"
        self.shop.rejection_reason = ""
        self.shop.save(update_fields=["status", "rejection_reason"])
        c = self._auth_owner()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content)

    def test_resubmit_customer_forbidden(self):
        c = self._auth_customer()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        # permission may be 403 or 401 depending on view implementation
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, resp.content)

    def test_resubmit_anonymous_unauthenticated(self):
        c = APIClient()
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, resp.content)

        # owner without a shop
        User.objects.filter(id=self.owner.id).delete()
        owner_no_shop = make_owner("noshop@x.com", "noshop")
        c = APIClient()
        c.force_authenticate(user=owner_no_shop)
        resp = c.post("/api/shops/my_shop/resubmit/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND, resp.content)

    def test_patch_status_not_changed(self):
        # set shop to PENDING
        self.shop.status = "PENDING"
        self.shop.save(update_fields=["status"])
        c = self._auth_owner()
        resp = c.patch("/api/shops/my_shop/", {"status": "PUBLISHED"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, "PENDING")

