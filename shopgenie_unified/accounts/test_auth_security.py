from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from accounts.email_verification import is_email_access_allowed
from accounts.models import AuthCodeChallenge, Shop


User = get_user_model()
TEST_PASSWORD = "R4ndom!Test-Passphrase"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="security-test@example.net",
    EMAIL_VERIFICATION_GRACE_UNTIL=None,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "auth-security-tests",
        }
    },
)
class PublicAuthSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        mail.outbox.clear()

    def register(self, role="customer", **overrides):
        data = {
            "username": "securecustomer",
            "email": "securecustomer@example.net",
            "password": TEST_PASSWORD,
            "password_confirm": TEST_PASSWORD,
        }
        if role == "owner":
            data.update(shop_name="Secure Store", phone_number="9876543210")
        data.update(overrides)
        return self.client.post(
            f"/api/auth/register/{role}/",
            data,
            format="json",
        )

    def verification_code_from_last_message(self):
        return mail.outbox[-1].body.split("code is ", 1)[1].split(".", 1)[0]

    def verify_email_from_last_message(self, email):
        return self.client.post(
            "/api/auth/email-verification/confirm/",
            {"email": email, "code": self.verification_code_from_last_message()},
            format="json",
        )

    def test_registration_requires_verification_and_issues_no_tokens(self):
        response = self.register()

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.content)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        user = User.objects.get(email="securecustomer@example.net")
        self.assertFalse(user.is_email_verified)
        self.assertTrue(user.email_verification_required)
        challenge = AuthCodeChallenge.objects.get(
            user=user,
            purpose=AuthCodeChallenge.Purpose.EMAIL_VERIFICATION,
        )
        self.assertNotEqual(
            self.verification_code_from_last_message(),
            challenge.code_hash,
        )

        credentials = {
            "username": user.email,
            "password": TEST_PASSWORD,
            "role": "CUSTOMER",
        }
        login = self.client.post("/api/auth/login/", credentials, format="json")
        self.assertEqual(login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(login.data["code"], "email_verification_required")

        verification = self.verify_email_from_last_message(user.email)
        self.assertEqual(verification.status_code, status.HTTP_200_OK, verification.content)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)
        self.assertFalse(user.email_verification_required)

        login = self.client.post("/api/auth/login/", credentials, format="json")
        self.assertEqual(login.status_code, status.HTTP_200_OK, login.content)
        self.assertIn("access", login.data)

    def test_existing_unverified_account_is_grandfathered(self):
        user = User.objects.create_user(
            username="legacyowner",
            email="legacyowner@example.net",
            password=TEST_PASSWORD,
            role=User.Role.SHOP_OWNER,
        )
        self.assertFalse(user.is_email_verified)
        self.assertFalse(user.email_verification_required)
        self.assertTrue(is_email_access_allowed(user))

        response = self.client.post(
            "/api/auth/login/",
            {
                "username": user.email,
                "password": TEST_PASSWORD,
                "role": "SHOP_OWNER",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)

    def test_owner_registration_saves_phone_to_shop(self):
        response = self.register(
            role="owner",
            username="secureowner",
            email="secureowner@example.net",
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.content)
        owner = User.objects.get(email="secureowner@example.net")
        shop = Shop.objects.get(owner=owner)
        self.assertEqual(shop.status, Shop.Status.PENDING)
        self.assertEqual(shop.phone, "+919876543210")

    def test_registration_conflicts_have_generic_response(self):
        first = self.register()
        conflict = self.register(
            username="anothercustomer",
            email="securecustomer@example.net",
        )
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(conflict.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(conflict.data, first.data)
        self.assertNotIn("email", str(conflict.data).lower())
        self.assertNotIn("username", str(conflict.data).lower())

    def test_registration_uses_email_verification(self):
        response = self.register(
            username="verifiedsignup",
            email="verifiedsignup@example.net",
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertTrue(User.objects.filter(email="verifiedsignup@example.net").exists())

    def test_password_confirmation_and_policy_are_enforced(self):
        missing_confirmation = self.register(
            username="missingconfirmation",
            email="missing@example.net",
            password_confirm=None,
        )
        mismatch = self.register(password_confirm="Different!Test-Passphrase")
        weak_password = self.register(
            username="weakpassword",
            email="weak@example.net",
            password="1234567890",
            password_confirm="1234567890",
        )
        self.assertEqual(missing_confirmation.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(weak_password.status_code, status.HTTP_400_BAD_REQUEST)

    def test_password_reset_is_generic_and_uses_hashed_six_digit_code(self):
        self.register()
        user = User.objects.get(email="securecustomer@example.net")
        reset_payload = {
            "email": user.email,
        }
        response = self.client.post(
            "/api/auth/password-reset/request/",
            reset_payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        challenge = AuthCodeChallenge.objects.get(
            user=user,
            purpose=AuthCodeChallenge.Purpose.PASSWORD_RESET,
        )
        code = self.verification_code_from_last_message()
        self.assertRegex(code, r"^[0-9]{6}$")
        self.assertNotEqual(code, challenge.code_hash)

        reset = self.client.post(
            "/api/auth/password-reset/confirm/",
            {
                "email": user.email,
                "code": code,
                "new_password": "N3w!Secure-Passphrase",
                "password_confirm": "N3w!Secure-Passphrase",
            },
            format="json",
        )
        self.assertEqual(reset.status_code, status.HTTP_200_OK, reset.content)
        user.refresh_from_db()
        self.assertTrue(user.check_password("N3w!Secure-Passphrase"))

    def test_password_reset_request_response_does_not_disclose_account_existence(self):
        self.register()
        eligible = self.client.post(
            "/api/auth/password-reset/request/",
            {"email": "securecustomer@example.net"},
            format="json",
        )
        unknown = self.client.post(
            "/api/auth/password-reset/request/",
            {"email": "absent@example.net"},
            format="json",
        )
        self.assertEqual(eligible.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(unknown.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(unknown.data, eligible.data)

    def test_password_reset_code_expires_after_five_failed_attempts(self):
        self.register()
        user = User.objects.get(email="securecustomer@example.net")
        self.client.post(
            "/api/auth/password-reset/request/",
            {"email": user.email},
            format="json",
        )
        challenge = AuthCodeChallenge.objects.get(
            user=user,
            purpose=AuthCodeChallenge.Purpose.PASSWORD_RESET,
        )
        code = self.verification_code_from_last_message()
        wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
        payload = {
            "email": user.email,
            "code": wrong_code,
            "new_password": "N3w!Secure-Passphrase",
            "password_confirm": "N3w!Secure-Passphrase",
        }
        for _ in range(5):
            response = self.client.post(
                "/api/auth/password-reset/confirm/",
                payload,
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 5)
        self.assertIsNotNone(challenge.invalidated_at)

    def test_login_errors_are_generic_for_invalid_credentials(self):
        self.register()
        payload = {
            "username": "securecustomer@example.net",
            "password": "incorrect",
            "role": "CUSTOMER",
        }
        wrong_password = self.client.post("/api/auth/login/", payload, format="json")
        unknown = self.client.post(
            "/api/auth/login/",
            {
                "username": "unknown@example.net",
                "password": "incorrect",
                "role": "CUSTOMER",
            },
            format="json",
        )
        self.assertEqual(wrong_password.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(unknown.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_password.data, unknown.data)
