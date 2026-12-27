from unittest.mock import patch
from uuid import uuid4
import jwt
from django.utils import timezone

from django.core.management import call_command
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import CustomUser, Notification, Shop
from products.models import Product
from shops.models import Announcement

from .authentication import customer_session
from .models import FollowedShop, SavedProduct, ShoppingListItem


class CustomerActivityTests(TestCase):
    client_class = APIClient

    def setUp(self):
        cache.clear()
        self.customer = self.make_user("alpha")
        self.other = self.make_user("beta")
        self.shop = Shop.objects.create(name="Open Shop", status=Shop.Status.PUBLISHED)
        self.product = Product.objects.create(
            shop=self.shop, name="Oats", mrp=30, selling_price=25,
            cost_price=10, stock_quantity=8, status=Product.Status.PUBLISHED,
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(self.customer)}")

    @staticmethod
    def make_user(label, role=CustomUser.Role.CUSTOMER):
        return CustomUser.objects.create_user(
            username=label, email=f"{label}@example.test", role=role,
            supabase_user_id=uuid4(), is_email_verified=True,
        )

    def test_saved_products_are_idempotent_current_and_private(self):
        target = f"/api/customer/saved-products/{self.product.pk}/"
        self.assertEqual(self.client.put(target).status_code, 201)
        self.assertEqual(self.client.put(target).status_code, 204)
        self.assertEqual(SavedProduct.objects.count(), 1)
        self.product.selling_price = 21
        self.product.stock_quantity = 0
        self.product.save()
        response = self.client.get("/api/customer/saved-products/")
        self.assertEqual(response.json()[0]["selling_price"], "21.00")
        self.assertEqual(response.json()[0]["stock_quantity"], "0.000")
        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(self.other)}")
        self.assertEqual(other.get("/api/customer/saved-products/").json(), [])
        other.delete(target)
        self.assertEqual(SavedProduct.objects.count(), 1)
        self.shop.status = Shop.Status.SUSPENDED
        self.shop.save()
        self.assertEqual(self.client.get("/api/customer/saved-products/").json(), [])
        self.assertEqual(self.client.put(target).status_code, 404)
        self.assertEqual(self.client.delete(target).status_code, 204)

    def test_followed_shop_publications_and_products(self):
        target = f"/api/customer/followed-shops/{self.shop.pk}/"
        self.assertEqual(self.client.put(target).status_code, 201)
        self.assertEqual(self.client.put(target).status_code, 204)
        self.assertEqual(FollowedShop.objects.count(), 1)
        self.assertEqual(self.client.get(f"{target}products/").json()["count"], 1)
        self.product.status = Product.Status.DRAFT
        self.product.save()
        self.assertEqual(self.client.get(f"{target}products/").json()["count"], 0)
        self.shop.status = Shop.Status.SUSPENDED
        self.shop.save()
        self.assertEqual(self.client.get("/api/customer/followed-shops/").json(), [])
        self.assertEqual(self.client.get(f"{target}products/").status_code, 404)
        self.assertEqual(self.client.delete(target).status_code, 204)

    def test_locations_validate_scope_edit_delete_and_prefer(self):
        url = "/api/customer/locations/"
        fields = {"kind": "HOME", "label": "Home", "address": "Example address", "latitude": "12.9", "longitude": "77.6"}
        invalid = self.client.post(url, {**fields, "latitude": "90.1"}, format="json")
        self.assertEqual(invalid.status_code, 400)
        first = self.client.post(url, fields, format="json").json()
        second = self.client.post(url, {**fields, "kind": "WORK", "label": "Work"}, format="json").json()
        for row in (first, second):
            self.assertEqual(self.client.put(f'{url}{row["id"]}/prefer/').status_code, 200)
        self.assertEqual(
            [row["id"] for row in self.client.get(url).json()["results"] if row["preferred"]],
            [second["id"]],
        )
        self.shop.latitude, self.shop.longitude, self.shop.show_location = "12.9", "77.6", True
        self.shop.save()
        self.assertEqual(self.client.get("/api/customer/nearby-shops/").json()[0]["distance_km"], 0)
        target = f'{url}{first["id"]}/'
        self.assertEqual(self.client.patch(target, {"label": "New name"}, format="json").json()["label"], "New name")
        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(self.other)}")
        self.assertEqual(other.patch(target, {"label": "Other"}, format="json").status_code, 404)
        self.assertEqual(other.delete(target).status_code, 404)
        self.assertEqual(self.client.delete(target).status_code, 204)

    def test_shopping_list_uses_live_price_without_inventory_writes(self):
        url = "/api/customer/shopping-list/"
        target = f"{url}{self.product.pk}/"
        self.assertEqual(self.client.put(target, {"quantity": 0}, format="json").status_code, 400)
        self.assertEqual(self.client.put(target, {"quantity": 2}, format="json").status_code, 204)
        self.assertEqual(self.client.put(target, {"quantity": 3}, format="json").status_code, 204)
        self.assertEqual(ShoppingListItem.objects.count(), 1)
        self.assertEqual(self.client.get(url).json()["estimated_total"], "75.00")
        self.assertEqual(self.client.post(target, {"quantity": 1}, format="json").status_code, 204)
        self.assertEqual(self.client.get(url).json()["estimated_total"], "100.00")
        self.assertEqual(self.client.patch(target).status_code, 204)
        self.assertEqual(self.client.get(url).json()["estimated_total"], "75.00")
        self.product.selling_price = 20
        self.product.save()
        self.assertEqual(self.client.get(url).json()["estimated_total"], "60.00")
        self.product.status = Product.Status.ARCHIVED
        self.product.save()
        self.assertEqual(self.client.get(url).json()["hidden_item_count"], 1)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)

    def test_notifications_respect_opt_in_and_are_idempotent(self):
        self.client.put(f"/api/customer/saved-products/{self.product.pk}/")
        self.client.put(f"/api/customer/followed-shops/{self.shop.pk}/")
        preferences = "/api/customer/notification-preferences/"
        self.assertFalse(self.client.get(preferences).json()["price_changes"])
        self.client.patch(preferences, {
            "price_changes": True, "availability_updates": True, "followed_shop_updates": True,
        }, format="json")
        self.product.selling_price, self.product.stock_quantity = 22, 0
        self.product.save()
        Announcement.objects.create(shop=self.shop, title="New hours", content="Open early.")
        call_command("sync_customer_notifications", verbosity=0)
        call_command("sync_customer_notifications", verbosity=0)
        self.assertEqual(Notification.objects.filter(recipient=self.customer).count(), 3)
        self.assertEqual(self.client.get("/api/customer/notifications/").json()["count"], 3)
        self.client.patch(preferences, {"price_changes": False}, format="json")
        self.product.selling_price = 20
        self.product.save()
        call_command("sync_customer_notifications", verbosity=0)
        self.assertEqual(Notification.objects.filter(recipient=self.customer).count(), 3)

    def test_customer_token_cannot_authenticate_owner_routes(self):
        owner = self.make_user("owner", CustomUser.Role.SHOP_OWNER)
        self.client.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(owner)}")
        self.assertEqual(self.client.get("/api/customer/session/").status_code, 200)
        self.assertIn(self.client.get("/api/shops/my_shop/").status_code, (401, 403))
        self.assertEqual(owner.role, CustomUser.Role.SHOP_OWNER)
        self.assertEqual(APIClient().get("/api/customer/shopping-list/").status_code, 401)

    @override_settings(SUPABASE_URL="https://auth.example.test", CUSTOMER_OAUTH_SUPABASE_KEY="fixture",
                       SUPABASE_JWT_SECRET="isolated-test-signing-key-for-google-callback")
    @patch("customer_activity.authentication.confirmed_google_identity", return_value=True)
    @patch("customer_activity.authentication.requests.post")
    def test_google_callback_decodes_real_bearer_header(self, post, confirm):
        owner = self.make_user("linked", CustomUser.Role.SHOP_OWNER)
        claims = {
            "iss": "https://auth.example.test/auth/v1", "aud": "authenticated",
            "sub": str(owner.supabase_user_id), "email": owner.email,
            "exp": int(timezone.now().timestamp()) + 60,
            "app_metadata": {"provider": "google"},
        }
        post.return_value.json.return_value = {"access_token": jwt.encode(
            claims, "isolated-test-signing-key-for-google-callback", algorithm="HS256"
        )}
        response = APIClient().post("/api/customer/session/google/", {
            "code": "c" * 32, "verifier": "v" * 64,
        }, format="json")
        self.assertEqual(response.status_code, 200)
        confirm.assert_called_once_with(owner.supabase_user_id, owner.email)
        self.assertEqual(response.data["user"]["id"], owner.pk)
        owner.refresh_from_db()
        self.assertTrue(owner.is_owner)

    @patch("customer_activity.authentication.CustomerGoogleSessionView._exchange_code")
    @patch("customer_activity.authentication.confirmed_google_identity", return_value=True)
    @patch("customer_activity.authentication.SupabaseJWTAuthentication.verified_identity")
    def test_google_creates_customer_and_preserves_linked_owner(self, identity, _, _exchange):
        identity.return_value = (uuid4(), "new@example.test", {"app_metadata": {"provider": "google"}})
        url = "/api/customer/session/google/"
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(CustomUser.objects.filter(email="new@example.test").count(), 1)
        owner = self.make_user("owner", CustomUser.Role.SHOP_OWNER)
        identity.return_value = (owner.supabase_user_id, owner.email, {"app_metadata": {"provider": "google"}})
        self.assertEqual(self.client.post(url).status_code, 200)
        owner.refresh_from_db()
        self.assertEqual(owner.role, CustomUser.Role.SHOP_OWNER)
        identity.return_value = (uuid4(), owner.email, {"app_metadata": {"provider": "google"}})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("code", response.json())

        owner.supabase_user_id = None
        owner.set_password("isolated-existing-owner-password")
        owner.save(update_fields=["supabase_user_id", "password"])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "existing_owner_link_required")
        owner.refresh_from_db()
        self.assertIsNone(owner.supabase_user_id)
        self.assertEqual(owner.role, CustomUser.Role.SHOP_OWNER)

    @override_settings(SUPABASE_URL="https://auth.example.test", CUSTOMER_OAUTH_SUPABASE_KEY="fixture",
                       CUSTOMER_OAUTH_REDIRECTS=("http://127.0.0.1:8766/",))
    def test_oauth_start_only_accepts_configured_redirects(self):
        url = "/api/customer/session/google/start/"
        self.assertEqual(self.client.post(url, {"redirect": "https://example.test/"}).status_code, 400)
        response = self.client.post(url, {"redirect": "http://127.0.0.1:8766/"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("code_challenge_method=s256", response.json()["url"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_guest_scan_allows_public_validation_but_refuses_owner_scope(self):
        guest = APIClient()
        self.assertEqual(guest.post("/api/products/guest-scan/").status_code, 400)
        response = guest.post("/api/products/guest-scan/", {"shop_id": self.shop.pk})
        self.assertEqual(response.status_code, 400)
        self.assertIn("shop_id", response.json())
        self.assertIn(guest.post("/api/products/scan/").status_code, (401, 403))
    def test_platform_announcements_notify_only_opted_in_accounts_once(self):
        response = self.client.patch("/api/customer/notification-preferences/", {"platform_announcements": True}, format="json")
        self.assertTrue(response.json()["platform_announcements"])
        for _ in range(2):
            call_command("publish_customer_announcement", "fixture-notice", "Fixture title", "Fixture message")
        self.assertEqual(Notification.objects.filter(recipient=self.customer, notification_type="CUSTOMER_PLATFORM").count(), 1)
        self.assertFalse(Notification.objects.filter(recipient=self.other).exists())

    def test_customer_profile_is_private_and_persists(self):
        uri = "/api/customer/session/"
        self.assertEqual(self.client.patch(uri, {"email": "change@example.test"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(uri, {"id": self.other.pk, "full_name": "Other Name"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(uri, {"phone_number": "123"}, format="json").status_code, 400)
        saved = self.client.patch(uri, {"full_name": "Riya Rao", "phone_number": "9876543210"}, format="json")
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["phone_number"], "+919876543210")
        self.assertEqual(saved.json()["email"], self.customer.email)
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.first_name, self.customer.last_name), ("Riya", "Rao"))
        self.assertEqual(self.client.get(uri).json()["full_name"], "Riya Rao")
        self.assertEqual(self.client.patch(uri, {"phone_number": ""}, format="json").json()["phone_number"], "")
        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(self.other)}")
        self.assertEqual(other.get(uri).json()["full_name"], "")
        self.assertEqual(APIClient().patch(uri, {"full_name": "Unauthenticated"}, format="json").status_code, 401)

    @patch("customer_activity.authentication.CustomerGoogleSessionView._exchange_code")
    @patch("customer_activity.authentication.confirmed_google_identity", return_value=True)
    @patch("customer_activity.authentication.SupabaseJWTAuthentication.verified_identity")
    def test_secure_customer_link_requires_google_proof_and_password(self, identity, _, _exchange):
        owner = CustomUser.objects.create_user(
            username="legacy", email="legacy@example.test", role=CustomUser.Role.SHOP_OWNER,
            password="Fixture-password-123",
        )
        subject = uuid4()
        identity.return_value = (subject, owner.email, {"app_metadata": {"provider": "google"}})
        url = "/api/customer/session/google/"
        client = APIClient()
        challenge = client.post(url, secure=True).json()["link_challenge"]
        body = {"link_challenge": challenge, "existing_password": "Fixture-password-123"}
        self.assertEqual(client.post(url, body, format="json").status_code, 403)
        for update in ({"existing_password": "wrong"}, {"link_challenge": challenge + "x"}):
            self.assertEqual(client.post(url, {**body, **update}, secure=True, format="json").status_code, 403)
        owner.refresh_from_db()
        self.assertIsNone(owner.supabase_user_id)
        result = client.post(url, body, secure=True, format="json")
        self.assertEqual(result.status_code, 200)
        owner.refresh_from_db()
        self.assertEqual(owner.supabase_user_id, subject)
        self.assertTrue(owner.is_owner)
        self.assertEqual(client.post(url, body, secure=True, format="json").status_code, 403)
        # The identity mock only applies to the Google exchange.
        identity.return_value = None
        client.credentials(HTTP_AUTHORIZATION=f"Customer {result.json()['access']}")
        self.assertEqual(client.get("/api/customer/session/").status_code, 200)
        self.assertEqual(client.get("/api/profile/").status_code, 401)

    @patch("customer_activity.authentication.CustomerGoogleSessionView._exchange_code")
    @patch("customer_activity.authentication.confirmed_google_identity", return_value=True)
    @patch("customer_activity.authentication.SupabaseJWTAuthentication.verified_identity")
    def test_google_initializes_display_name_once(self, identity, _, _exchange):
        uri = "/api/customer/session/google/"
        claims = {"app_metadata": {"provider": "google"}, "user_metadata": {"full_name": "Google Name"}}
        identity.return_value = (self.customer.supabase_user_id, self.customer.email, claims)
        self.assertEqual(self.client.post(uri).json()["user"]["full_name"], "Google Name")
        self.client.patch("/api/customer/session/", {"full_name": "Customer Name"}, format="json")
        self.assertEqual(self.client.post(uri).json()["user"]["full_name"], "Customer Name")

    def test_linked_owner_edit_does_not_change_owner_records(self):
        from accounts.models import Profile

        owner = self.make_user("customer_owner", CustomUser.Role.SHOP_OWNER)
        owner.first_name, owner.last_name, owner.phone_number = "Owner", "Name", "+919111111111"
        owner.save()
        profile = Profile.objects.create(
            user=owner, supabase_user_id=owner.supabase_user_id, full_name="Owner Profile",
            phone_number="+919111111111",
        )
        shop = Shop.objects.create(owner=owner, name="Owner Store", phone="+919222222222")
        self.client.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(owner)}")
        response = self.client.patch("/api/customer/session/", {
            "full_name": "Customer Name", "phone_number": "9876543210",
        }, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/customer/session/").json()["full_name"], "Customer Name")
        owner.refresh_from_db()
        profile.refresh_from_db()
        shop.refresh_from_db()
        self.assertEqual((owner.first_name, owner.last_name, owner.phone_number, owner.role),
                         ("Owner", "Name", "+919111111111", CustomUser.Role.SHOP_OWNER))
        self.assertEqual((profile.full_name, profile.phone_number), ("Owner Profile", "+919111111111"))
        self.assertEqual(shop.phone, "+919222222222")
        self.assertIn(self.client.get("/api/shops/my_shop/").status_code, (401, 403))
