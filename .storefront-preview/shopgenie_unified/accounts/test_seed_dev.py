import os
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import CustomUser, Shop
from billing.models import Invoice
from products.models import Product
from accounts.management.commands.seed_dev import (
    SEED_INVOICES,
    SEED_OWNER_EMAIL,
    SEED_PRODUCTS,
    SEED_SHOP_NAME,
    SEED_WORKER_EMAIL,
)


class SeedDevCommandTests(TestCase):
    seed_environment = {
        "DEV_OWNER_LOGIN": "dev_seed_owner_test",
        "DEV_OWNER_PASSWORD": "SeedOwnerPass-2026!",
        "DEV_WORKER_NAME": "Seed Test Worker",
        "DEV_WORKER_CODE": "SeedWorker2026",
        "ENVIRONMENT": "development",
    }

    def run_seed(self, *args):
        with patch.dict(os.environ, self.seed_environment, clear=False):
            call_command("seed_dev", *args, stdout=None)

    @override_settings(DEBUG=False)
    def test_refuses_to_run_when_debug_is_false(self):
        with patch.dict(os.environ, self.seed_environment, clear=False):
            with self.assertRaisesMessage(CommandError, "requires DEBUG=True"):
                call_command("seed_dev")
        self.assertFalse(CustomUser.objects.filter(email=SEED_OWNER_EMAIL).exists())

    @override_settings(DEBUG=True)
    def test_refuses_to_run_in_production_environment(self):
        with patch.dict(
            os.environ,
            {**self.seed_environment, "ENVIRONMENT": "production"},
            clear=False,
        ):
            with self.assertRaisesMessage(CommandError, "development-only"):
                call_command("seed_dev")

    @override_settings(DEBUG=True)
    def test_seed_is_idempotent_and_real_login_endpoints_issue_tokens(self):
        self.run_seed()
        self.run_seed()

        owner = CustomUser.objects.get(email=SEED_OWNER_EMAIL)
        shop = Shop.objects.get(owner=owner)
        worker = CustomUser.objects.get(email=SEED_WORKER_EMAIL)
        self.assertEqual(shop.name, SEED_SHOP_NAME)
        self.assertEqual(Product.objects.filter(shop=shop).count(), len(SEED_PRODUCTS))
        self.assertEqual(
            Invoice.objects.filter(shop=shop).count(),
            len(SEED_INVOICES),
        )
        self.assertEqual(
            CustomUser.objects.filter(email=SEED_OWNER_EMAIL).count(),
            1,
        )

        client = APIClient()
        owner_response = client.post(
            "/api/auth/login/",
            {
                "username": self.seed_environment["DEV_OWNER_LOGIN"],
                "password": self.seed_environment["DEV_OWNER_PASSWORD"],
            },
            format="json",
        )
        self.assertEqual(owner_response.status_code, 200, owner_response.data)
        self.assertTrue(owner_response.data.get("access"))
        self.assertEqual(owner_response.data["user"]["role"], CustomUser.Role.SHOP_OWNER)

        worker_response = client.post(
            "/api/auth/worker-login/",
            {
                "name": self.seed_environment["DEV_WORKER_NAME"],
                "code": self.seed_environment["DEV_WORKER_CODE"],
            },
            format="json",
        )
        self.assertEqual(worker_response.status_code, 200, worker_response.data)
        self.assertTrue(worker_response.data.get("access"))
        self.assertEqual(worker_response.data["user"]["role"], CustomUser.Role.SHOP_WORKER)
        self.assertEqual(worker.assigned_shop, shop)

    @override_settings(DEBUG=True)
    def test_reset_only_recreates_seed_records_and_preserves_unmarked_product(self):
        self.run_seed()
        owner = CustomUser.objects.get(email=SEED_OWNER_EMAIL)
        shop = Shop.objects.get(owner=owner)
        unrelated_product = Product.objects.create(
            shop=shop,
            name="Unmarked real product",
            category="Other",
            mrp="5.00",
            selling_price="4.00",
            cost_price="2.00",
            stock_quantity="1.000",
            status=Product.Status.PUBLISHED,
        )

        self.run_seed("--reset")

        owner.refresh_from_db()
        self.assertTrue(owner.is_active)
        self.assertTrue(Product.objects.filter(pk=unrelated_product.pk).exists())
        self.assertEqual(Product.objects.filter(shop=shop).count(), len(SEED_PRODUCTS) + 1)
        self.assertEqual(Invoice.objects.filter(shop=shop).count(), len(SEED_INVOICES))
        self.assertTrue(CustomUser.objects.filter(email=SEED_WORKER_EMAIL).exists())

    @override_settings(DEBUG=True)
    def test_changing_seeded_worker_code_invalidates_old_code(self):
        self.run_seed()
        worker = CustomUser.objects.get(email=SEED_WORKER_EMAIL)
        original_version = worker.worker_code_version

        updated_environment = {
            **self.seed_environment,
            "DEV_WORKER_CODE": "UpdatedWorker2026",
        }
        with patch.dict(os.environ, updated_environment, clear=False):
            call_command("seed_dev")

        worker.refresh_from_db()
        self.assertEqual(worker.worker_code_version, original_version + 1)

        client = APIClient()
        old_code_response = client.post(
            "/api/auth/worker-login/",
            {
                "name": self.seed_environment["DEV_WORKER_NAME"],
                "code": self.seed_environment["DEV_WORKER_CODE"],
            },
            format="json",
        )
        self.assertEqual(old_code_response.status_code, 401)
        new_code_response = client.post(
            "/api/auth/worker-login/",
            {
                "name": self.seed_environment["DEV_WORKER_NAME"],
                "code": updated_environment["DEV_WORKER_CODE"],
            },
            format="json",
        )
        self.assertEqual(new_code_response.status_code, 200, new_code_response.data)
