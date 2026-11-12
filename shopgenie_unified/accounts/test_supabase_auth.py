from datetime import datetime, timedelta, timezone
from uuid import uuid4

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
