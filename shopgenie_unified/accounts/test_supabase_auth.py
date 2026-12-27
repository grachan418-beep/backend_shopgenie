from datetime import datetime, timedelta, timezone
from uuid import uuid4
from unittest.mock import patch

import jwt
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import CustomUser, Profile, Shop


@override_settings(
    SUPABASE_URL="https://project.supabase.co",
    SUPABASE_JWT_SECRET="a-test-only-jwt-secret-with-enough-entropy",
    SUPABASE_JWKS_URL="",
)
class SupabaseProfileAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user_id = uuid4()
        self.token = self.make_token()

    def make_token(self, **overrides):
        now = datetime.now(timezone.utc)
        claims = {
            "iss": "https://project.supabase.co/auth/v1",
            "aud": "authenticated",
            "sub": str(self.user_id),
            "email": "owner@example.com",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
            "user_metadata": {
                "full_name": "Avery Owner",
                "shop_name": "Avery's Market",
                "phone_number": "555-0101",
            },
        }
        claims.update(overrides)
        return jwt.encode(
            claims,
            "a-test-only-jwt-secret-with-enough-entropy",
            algorithm="HS256",
        )

    def test_profile_get_creates_supabase_linked_owner(self):
        response = self.client.get(
            "/api/profile/",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["supabase_user_id"], str(self.user_id))
        self.assertEqual(response.data["name"], "Avery Owner")
        self.assertEqual(response.data["shop_name"], "Avery's Market")

        user = CustomUser.objects.get(email="owner@example.com")
        self.assertEqual(user.supabase_user_id, self.user_id)
        self.assertEqual(Profile.objects.get(user=user).supabase_user_id, self.user_id)
        self.assertTrue(Shop.objects.filter(owner=user).exists())

    def test_profile_put_updates_owner_and_shop_fields(self):
        self.client.get(
            "/api/profile/",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        response = self.client.put(
            "/api/profile/",
            {
                "full_name": "Avery Smith",
                "shop_name": "Smith Market",
                "phone_number": "555-0102",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["name"], "Avery Smith")
        self.assertEqual(response.data["shop_name"], "Smith Market")
        user = CustomUser.objects.get(supabase_user_id=self.user_id)
        self.assertEqual((user.first_name, user.last_name), ("Avery", "Smith"))
        self.assertEqual(user.owned_shop.phone, "555-0102")

    def test_invalid_supabase_signature_is_rejected(self):
        invalid_token = jwt.encode(
            {
                "iss": "https://project.supabase.co/auth/v1",
                "aud": "authenticated",
                "sub": str(self.user_id),
                "email": "owner@example.com",
                "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
            },
            "wrong-test-secret",
            algorithm="HS256",
        )
        response = self.client.get(
            "/api/profile/",
            HTTP_AUTHORIZATION=f"Bearer {invalid_token}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(CustomUser.objects.exists())

    def test_profile_rejects_missing_bearer_token(self):
        response = self.client.get("/api/profile/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def google_headers(self):
        token = self.make_token(app_metadata={"provider": "google"})
        return {"HTTP_AUTHORIZATION": f"Bearer {token}"}

    def google_registration(self, **overrides):
        return {
            "full_name": "Avery Owner",
            "shop_name": "Avery Market",
            "phone_number": "9876543210",
            **overrides,
        }

    def test_google_login_alone_does_not_provision_an_owner(self):
        response = self.client.get("/api/profile/", **self.google_headers())
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.data["code"], "google_owner_registration_required")
        self.assertFalse(CustomUser.objects.exists())
        self.assertFalse(Shop.objects.exists())

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=True)
    def test_linked_customer_must_explicitly_register_as_owner(self, confirmed):
        from customer_activity.authentication import customer_session
        from customer_activity.models import CustomerPresentationProfile, FollowedShop

        user = CustomUser.objects.create_user(
            email="owner@example.com", username="customer", role=CustomUser.Role.CUSTOMER,
            supabase_user_id=self.user_id, is_email_verified=True,
            first_name="Customer", last_name="Name", phone_number="+919876543211",
        )
        customer = APIClient()
        customer.credentials(HTTP_AUTHORIZATION=f"Customer {customer_session(user)}")
        followed = Shop.objects.create(name="Followed", status=Shop.Status.PUBLISHED)
        FollowedShop.objects.create(account=user, shop=followed)
        response = self.client.get("/api/profile/", **self.google_headers())
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "google_owner_registration_required")
        user.refresh_from_db()
        self.assertEqual(user.role, CustomUser.Role.CUSTOMER)
        self.assertFalse(Shop.objects.filter(owner=user).exists())
        for expected in (201, 200):
            response = self.client.post(
                "/api/profile/", self.google_registration(), format="json", **self.google_headers(),
            )
            self.assertEqual(response.status_code, expected)
        user.refresh_from_db()
        self.assertEqual(user.role, CustomUser.Role.SHOP_OWNER)
        self.assertEqual(user.owned_shop.status, Shop.Status.PENDING)
        self.assertEqual(CustomUser.objects.count(), 1)
        self.assertEqual(Shop.objects.filter(owner=user).count(), 1)
        self.assertEqual(CustomerPresentationProfile.objects.get(account=user).phone_number, "+919876543211")
        self.assertEqual(customer.get("/api/customer/session/").json()["full_name"], "Customer Name")
        self.assertEqual(len(customer.get("/api/customer/followed-shops/").json()), 1)
        self.assertEqual(self.client.get("/api/billing/", **self.google_headers()).status_code, 403)
        self.assertEqual(self.client.get("/api/shops/my_shop/", **self.google_headers()).status_code, 200)
        self.assertEqual(customer.get("/api/shops/my_shop/").status_code, 401)
        user.owned_shop.status = Shop.Status.PUBLISHED
        user.owned_shop.save()
        self.assertEqual(self.client.get("/api/billing/", **self.google_headers()).status_code, 200)
        self.assertEqual(self.client.get("/api/customer/session/", **self.google_headers()).status_code, 401)

    def test_supabase_password_token_cannot_claim_existing_owner_by_email(self):
        owner = CustomUser.objects.create_user(
            email="owner@example.com", username="legacy", role=CustomUser.Role.SHOP_OWNER,
            password="Fixture-password-123",
        )
        response = self.client.get("/api/profile/", HTTP_AUTHORIZATION=f"Bearer {self.token}")
        self.assertEqual(response.status_code, 401)
        owner.refresh_from_db()
        self.assertIsNone(owner.supabase_user_id)
        self.assertFalse(Profile.objects.exists())

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=True)
    def test_google_registration_rejects_normalized_duplicate_owner_phone(self, confirmed):
        CustomUser.objects.create_user(
            email="existing@example.com", username="existing", role=CustomUser.Role.SHOP_OWNER,
            phone_number="+919876543210",
        )
        response = self.client.post(
            "/api/profile/", self.google_registration(), format="json", **self.google_headers()
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("already registered", response.data["phone_number"][0])
        self.assertFalse(CustomUser.objects.filter(supabase_user_id=self.user_id).exists())
        self.assertFalse(Profile.objects.exists())
        self.assertFalse(Shop.objects.exists())

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=True)
    def test_google_registration_is_explicit_pending_and_retry_safe(self, confirmed):
        headers = self.google_headers()
        data = self.google_registration(role="DEVELOPER", shop_status="PUBLISHED")
        response = self.client.post("/api/profile/", data, format="json", **headers)
        self.assertEqual(response.status_code, 201, response.data)
        confirmed.assert_called_once_with(self.user_id, "owner@example.com")
        user = CustomUser.objects.get(supabase_user_id=self.user_id)
        self.assertEqual(user.role, CustomUser.Role.SHOP_OWNER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.owned_shop.status, Shop.Status.PENDING)
        self.assertEqual(self.client.get("/api/profile/", **headers).status_code, 200)
        response = self.client.post("/api/profile/", data, format="json", **headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(CustomUser.objects.count(), 1)
        self.assertEqual(Shop.objects.count(), 1)

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=True)
    def test_google_registration_cannot_claim_an_existing_email(self, confirmed):
        for role in (CustomUser.Role.SHOP_OWNER, CustomUser.Role.CUSTOMER,
                     CustomUser.Role.SHOP_WORKER, CustomUser.Role.DEVELOPER):
            with self.subTest(role=role):
                user = CustomUser.objects.create_user(
                    email="owner@example.com", username=f"existing_{role}", role=role,
                )
                response = self.client.post(
                    "/api/profile/", self.google_registration(), format="json", **self.google_headers(),
                )
                self.assertEqual(response.status_code, 403, response.data)
                user.refresh_from_db()
                self.assertEqual(user.role, role)
                self.assertIsNone(user.supabase_user_id)
                self.assertFalse(Shop.objects.exists())
                user.delete()

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=False)
    def test_google_registration_rejects_unconfirmed_email_and_missing_fields(self, confirmed):
        response = self.client.post(
            "/api/profile/", self.google_registration(), format="json", **self.google_headers(),
        )
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post(
            "/api/profile/", {"shop_name": "Avery Market"}, format="json", **self.google_headers(),
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(CustomUser.objects.exists())

    def test_google_provider_cannot_be_spoofed_with_user_metadata(self):
        token = self.make_token(user_metadata={"provider": "google", "email_verified": True})
        response = self.client.post(
            "/api/profile/", self.google_registration(), format="json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(CustomUser.objects.exists())

    @patch("accounts.views.SupabaseProfileView._google_email_confirmed", return_value=True)
    def test_google_legacy_owner_links_only_with_existing_password(self, confirmed):
        owner = CustomUser.objects.create_user(
            email="owner@example.com", username="legacy_owner", password="Fixture-password-123",
            role=CustomUser.Role.SHOP_OWNER, first_name="Existing", last_name="Owner",
            phone_number="+919876543211",
        )
        shop = Shop.objects.create(owner=owner, name="Existing Shop", status=Shop.Status.PUBLISHED)
        check = self.client.get("/api/profile/", **self.google_headers())
        self.assertEqual(check.data["code"], "existing_owner_confirmation_required")
        for password in (None, "incorrect"):
            response = self.client.post(
                "/api/profile/", self.google_registration(existing_password=password),
                format="json", **self.google_headers(),
            )
            self.assertEqual(response.status_code, 403, response.data)
            self.assertEqual(response.data["code"], "existing_owner_confirmation_required")
            owner.refresh_from_db()
            self.assertIsNone(owner.supabase_user_id)
            self.assertFalse(owner.is_email_verified)
            self.assertFalse(Profile.objects.exists())

        for _ in range(2):
            response = self.client.post(
                "/api/profile/", {"existing_password": "Fixture-password-123"},
                format="json", **self.google_headers(),
            )
            self.assertEqual(response.status_code, 200, response.data)
        owner.refresh_from_db()
        shop.refresh_from_db()
        self.assertEqual(owner.supabase_user_id, self.user_id)
        self.assertTrue(owner.is_email_verified)
        self.assertEqual(owner.first_name, "Existing")
        self.assertEqual(owner.phone_number, "+919876543211")
        self.assertEqual((shop.name, shop.status), ("Existing Shop", Shop.Status.PUBLISHED))
        self.assertEqual(Profile.objects.count(), 1)
        self.assertEqual(CustomUser.objects.count(), 1)
        self.assertEqual(Shop.objects.count(), 1)
        self.assertEqual(self.client.get("/api/profile/", **self.google_headers()).status_code, 200)
