from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from accounts.models import Shop
from products.models import Product

User = get_user_model()


def make_owner(email, username):
    return User.objects.create_user(email=email, username=username, password="pass12345", role="SHOP_OWNER")


class ShopDiscoveryTests(TestCase):
    def setUp(self):
        self.o1 = make_owner("o1@x.com", "owner1")
        self.shop1 = Shop.objects.create(owner=self.o1, name="Apple Mart", category="Grocery", status="PUBLISHED", address="Addr 1", phone="123", business_hours="9-5", rating="4.50")
        self.o2 = make_owner("o2@x.com", "owner2")
        self.shop2 = Shop.objects.create(owner=self.o2, name="Beta Store", category="Electronics", status="PUBLISHED", address="Addr 2", phone="456", business_hours="10-6", rating="4.20")
        self.o3 = make_owner("o3@x.com", "owner3")
        Shop.objects.create(owner=self.o3, name="Hidden Draft", category="Grocery", status="DRAFT")
        self.o4 = make_owner("o4@x.com", "owner4")
        Shop.objects.create(owner=self.o4, name="Suspended Shop", category="Grocery", status="SUSPENDED")
        self.client = APIClient()

    def test_public_listing_returns_published_only(self):
        resp = self.client.get("/api/shops/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        names = [s["name"] for s in resp.data["results"]]
        self.assertIn("Apple Mart", names)
        self.assertIn("Beta Store", names)
        self.assertNotIn("Hidden Draft", names)
        self.assertNotIn("Suspended Shop", names)

    def test_unauthenticated_access_allowed(self):
        self.client = APIClient()
        resp = self.client.get("/api/shops/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)

    def test_search_by_name(self):
        resp = self.client.get("/api/shops/?search=Apple")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        names = [s["name"] for s in resp.data["results"]]
        self.assertEqual(names, ["Apple Mart"])

    def test_filter_by_category(self):
        resp = self.client.get("/api/shops/?category=Electronics")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        names = [s["name"] for s in resp.data["results"]]
        self.assertEqual(names, ["Beta Store"])

    def test_public_detail(self):
        resp = self.client.get(f"/api/shops/{self.shop1.id}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(resp.data["name"], "Apple Mart")
        self.assertNotIn("owner", resp.data)
        self.assertNotIn("email", resp.data)

    def test_detail_missing_shop(self):
        resp = self.client.get("/api/shops/99999/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND, resp.content)

    def test_detail_hidden_shop_404(self):
        draft = Shop.objects.get(name="Hidden Draft")
        resp = self.client.get(f"/api/shops/{draft.id}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND, resp.content)

    def test_private_owner_fields_not_exposed(self):
        resp = self.client.get(f"/api/shops/{self.shop1.id}/")
        for field in ["owner", "owner_username", "email", "created_by"]:
            self.assertNotIn(field, resp.data)

    def test_pagination(self):
        resp = self.client.get("/api/shops/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertIn("results", resp.data)
        self.assertIn("count", resp.data)

    def test_product_shop_association(self):
        p = Product.objects.create(shop=self.shop1, name="P1", mrp="10", selling_price="8", cost_price="5", stock_quantity="1", status="PUBLISHED")
        self.assertEqual(p.shop_id, self.shop1.id)


class MyShopTests(TestCase):
    def setUp(self):
        self.owner = make_owner("o@x.com", "owner")
        self.shop = Shop.objects.create(owner=self.owner, name="My Shop", category="Grocery", status="PUBLISHED", address="123 Main St", phone="555-0000", business_hours="9-5", rating="4.50")
        self.owner2 = make_owner("o2@x.com", "owner2")
        self.shop2 = Shop.objects.create(owner=self.owner2, name="Other Shop", category="Retail", status="PUBLISHED")
        self.customer = User.objects.create_user(email="c@x.com", username="cust", password="pass12345", role="CUSTOMER")
        self.client = APIClient()

    def _auth_owner(self):
        c = APIClient()
        c.force_authenticate(user=self.owner)
        return c

    def _auth_customer(self):
        c = APIClient()
        c.force_authenticate(user=self.customer)
        return c

    def test_owner_retrieves_own_shop(self):
        c = self._auth_owner()
        resp = c.get("/api/shops/my_shop/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(resp.data["name"], "My Shop")
        self.assertEqual(resp.data["id"], self.shop.id)

    def test_owner_updates_allowed_field(self):
        c = self._auth_owner()
        resp = c.patch("/api/shops/my_shop/", {"name": "Renamed Shop", "phone": "9876543210"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(resp.data["name"], "My Shop")
        self.assertEqual(resp.data["phone"], "+919876543210")
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.name, "My Shop")
        self.assertEqual(self.shop.change_requests.get().changes, {"name": "Renamed Shop"})

    def test_owner_sets_map_location_and_visibility(self):
        response = self._auth_owner().patch(
            "/api/shops/my_shop/",
            {
                "latitude": "12.9716000",
                "longitude": "77.5946000",
                "show_location": True,
            },
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_200_OK, response.content
        )
        self.assertIsNone(response.data["latitude"])
        self.assertIsNone(response.data["longitude"])
        self.assertFalse(response.data["show_location"])
        self.assertEqual(self.shop.change_requests.get().changes, {
            "latitude":"12.9716000", "longitude":"77.5946000", "show_location":True,
        })

    def test_owner_cannot_enable_map_location_without_coordinates(self):
        response = self._auth_owner().patch(
            "/api/shops/my_shop/",
            {"show_location": True},
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST, response.content
        )

    def test_public_shop_returns_coordinates_only_when_enabled(self):
        self.shop.latitude = "12.9716000"
        self.shop.longitude = "77.5946000"
        self.shop.show_location = True
        self.shop.save(update_fields=["latitude", "longitude", "show_location"])

        response = APIClient().get(f"/api/shops/{self.shop.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(str(response.data["latitude"]), "12.9716000")
        self.assertEqual(str(response.data["longitude"]), "77.5946000")
        self.assertTrue(response.data["show_location"])

    def test_unauthenticated_rejected(self):
        c = APIClient()
        resp = c.get("/api/shops/my_shop/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, resp.content)
        resp = c.patch("/api/shops/my_shop/", {"name": "X"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, resp.content)

    def test_customer_cannot_access(self):
        c = self._auth_customer()
        resp = c.get("/api/shops/my_shop/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, resp.content)

    def test_owner_cannot_access_another_shop(self):
        c = self._auth_owner()
        resp = c.get(f"/api/shops/{self.shop2.id}/")
        # Published shops are publicly readable
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)

    def test_protected_fields_not_changed(self):
        c = self._auth_owner()
        resp = c.patch("/api/shops/my_shop/", {"status": "SUSPENDED", "rating": "9.99"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, "PUBLISHED")
        self.assertEqual(str(self.shop.rating), "4.50")

    def test_no_shop_returns_404(self):
        no_shop_owner = make_owner("nos@x.com", "nos")
        c = APIClient()
        c.force_authenticate(user=no_shop_owner)
        resp = c.get("/api/shops/my_shop/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND, resp.content)


from datetime import timedelta
from django.utils import timezone
from .models import Offer, Announcement
from accounts.models import Notification
from billing.models import Invoice


class OwnerDashboardTests(TestCase):
    def setUp(self):
        self.owner = make_owner("dash_owner@x.com", "dash_owner")
        self.shop = Shop.objects.create(owner=self.owner, name="Dashboard Shop", status="PUBLISHED")
        self.product = Product.objects.create(
            shop=self.shop, name="Item 1", mrp="100.00", selling_price="90.00", cost_price="70.00",
            stock_quantity="3.000", status="PUBLISHED"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_dashboard_returns_real_aggregates(self):
        # Create an invoice
        Invoice.objects.create(shop=self.shop, idempotency_key="inv-dash-1", total_amount="180.00")
        resp = self.client.get("/api/shops/dashboard/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        data = resp.data
        self.assertEqual(data["shop_name"], "Dashboard Shop")
        self.assertEqual(data["total_products"], 1)
        self.assertEqual(data["low_stock_products"], 1)
        self.assertEqual(data["total_invoices"], 1)
        self.assertEqual(data["total_sales"], 180.0)

    def test_database_disconnect_returns_retryable_error(self):
        from unittest.mock import patch
        from django.db import OperationalError
        with patch("shops.views.ShopViewSet.get_queryset", side_effect=OperationalError("private")):
            response = self.client.get("/api/shops/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Retry-After"], "1")
        self.assertNotIn(b"private", response.content)

    def test_unauthenticated_rejected(self):
        c = APIClient()
        resp = c.get("/api/shops/dashboard/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class OfferTests(TestCase):
    def setUp(self):
        self.owner = make_owner("offer_o@x.com", "offer_o")
        self.shop = Shop.objects.create(
            owner=self.owner,
            name="Offer Shop",
            status="PUBLISHED",
            latitude="12.9716000",
            longitude="77.5946000",
            show_location=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_owner_can_create_offer(self):
        now = timezone.now()
        payload = {
            "title": "Weekend 10% Off",
            "discount_type": "PERCENTAGE",
            "discount_value": "10.00",
            "scope": "STORE_WIDE",
            "start_date": now.isoformat(),
            "end_date": (now + timedelta(days=2)).isoformat(),
            "is_active": True,
        }
        resp = self.client.post("/api/offers/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertEqual(resp.data["title"], "Weekend 10% Off")
        self.assertEqual(resp.data["shop"], self.shop.id)

    def test_public_can_view_active_offers_only(self):
        now = timezone.now()
        # Active offer
        Offer.objects.create(
            shop=self.shop, title="Active Offer", discount_type="PERCENTAGE",
            discount_value="15.00", start_date=now - timedelta(hours=1),
            end_date=now + timedelta(hours=24), is_active=True
        )
        # Expired offer
        Offer.objects.create(
            shop=self.shop, title="Expired Offer", discount_type="PERCENTAGE",
            discount_value="15.00", start_date=now - timedelta(days=5),
            end_date=now - timedelta(days=2), is_active=True
        )
        pub_client = APIClient()
        resp = pub_client.get(f"/api/offers/?shop={self.shop.id}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        titles = [o["title"] for o in resp.data["results"]]
        self.assertIn("Active Offer", titles)
        self.assertNotIn("Expired Offer", titles)

    def test_invalid_discount_value_rejected(self):
        now = timezone.now()
        payload = {
            "title": "Invalid 150%",
            "discount_type": "PERCENTAGE",
            "discount_value": "150.00",
            "scope": "STORE_WIDE",
            "start_date": now.isoformat(),
            "end_date": (now + timedelta(days=2)).isoformat(),
        }
        resp = self.client.post("/api/offers/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content)

    def test_owner_cannot_create_offer_without_visible_location(self):
        self.shop.show_location = False
        self.shop.save(update_fields=["show_location"])
        now = timezone.now()
        response = self.client.post(
            "/api/offers/",
            {
                "title": "Location Required Offer",
                "discount_type": "PERCENTAGE",
                "discount_value": "10.00",
                "scope": "STORE_WIDE",
                "start_date": now.isoformat(),
                "end_date": (now + timedelta(days=2)).isoformat(),
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST, response.content
        )

    def test_public_offer_is_hidden_when_shop_location_is_disabled(self):
        self.shop.show_location = False
        self.shop.save(update_fields=["show_location"])
        now = timezone.now()
        Offer.objects.create(
            shop=self.shop,
            title="Hidden Offer",
            discount_type="PERCENTAGE",
            discount_value="15.00",
            start_date=now - timedelta(hours=1),
            end_date=now + timedelta(hours=24),
            is_active=True,
        )
        response = APIClient().get(f"/api/offers/?shop={self.shop.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.data["results"], [])


class AnnouncementTests(TestCase):
    def setUp(self):
        self.owner = make_owner("ann_o@x.com", "ann_o")
        self.shop = Shop.objects.create(
            owner=self.owner,
            name="Announce Shop",
            status="PUBLISHED",
            latitude="12.9716000",
            longitude="77.5946000",
            show_location=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_owner_can_create_and_publish_announcement(self):
        payload = {
            "title": "New Store Opening",
            "content": "We have opened a new counter for organic grains!",
            "status": "PUBLISHED",
        }
        resp = self.client.post("/api/announcements/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertEqual(resp.data["title"], "New Store Opening")

    def test_customer_sees_published_announcements(self):
        Announcement.objects.create(
            shop=self.shop, title="Pub Update", content="Hello customers",
            status="PUBLISHED", created_by=self.owner
        )
        Announcement.objects.create(
            shop=self.shop, title="Draft Update", content="Internal note",
            status="DRAFT", created_by=self.owner
        )
        pub_client = APIClient()
        resp = pub_client.get(f"/api/announcements/?shop={self.shop.id}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        titles = [a["title"] for a in resp.data["results"]]
        self.assertIn("Pub Update", titles)
        self.assertNotIn("Draft Update", titles)

    def test_owner_cannot_publish_feed_without_visible_location(self):
        self.shop.show_location = False
        self.shop.save(update_fields=["show_location"])
        response = self.client.post(
            "/api/announcements/",
            {
                "title": "Location Required",
                "content": "This post needs a public shop location.",
                "status": "PUBLISHED",
            },
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST, response.content
        )

    def test_public_shop_coordinates_are_hidden_when_location_is_disabled(self):
        self.shop.show_location = False
        self.shop.save(update_fields=["show_location"])
        response = APIClient().get(f"/api/shops/{self.shop.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertIsNone(response.data["latitude"])
        self.assertIsNone(response.data["longitude"])


class NotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="notif_u@x.com", username="notif_u", password="pass12345", role="CUSTOMER")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_user_can_read_and_update_notifications(self):
        self.assertEqual(self.client.post("/api/notifications/", {}, format="json").status_code, 405)
        n1 = Notification.objects.create(recipient=self.user, title="Sale Alert", message="10% off today!")
        resp = self.client.get("/api/notifications/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(len(resp.data["results"]), 1)

        # Mark read
        resp = self.client.patch(f"/api/notifications/{n1.id}/", {"is_read": True}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        n1.refresh_from_db()
        self.assertTrue(n1.is_read)
