import os
import re
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import CustomUser, Shop
from billing.models import Invoice, InvoiceItem
from products.models import Product


SEED_OWNER_EMAIL = "dev-seed-owner@example.test"
SEED_WORKER_EMAIL = "dev-seed-worker@example.test"
SEED_WORKER_USERNAME = "dev_seed_worker"
SEED_SHOP_NAME = "[DEV SEED] ShopGenie Grocery"
SEED_PRODUCTS = (
    {
        "name": "[DEV SEED] Masala Tea 250g",
        "category": "Beverages",
        "mrp": Decimal("160.00"),
        "selling_price": Decimal("145.00"),
        "cost_price": Decimal("110.00"),
        "stock_quantity": Decimal("38.000"),
        "unit": Product.Unit.PIECE,
    },
    {
        "name": "[DEV SEED] Butter Biscuits",
        "category": "Snacks",
        "mrp": Decimal("12.00"),
        "selling_price": Decimal("10.00"),
        "cost_price": Decimal("8.00"),
        "stock_quantity": Decimal("74.000"),
        "unit": Product.Unit.PIECE,
    },
    {
        "name": "[DEV SEED] Basmati Rice",
        "category": "Staples",
        "mrp": Decimal("75.00"),
        "selling_price": Decimal("68.00"),
        "cost_price": Decimal("52.00"),
        "stock_quantity": Decimal("24.500"),
        "unit": Product.Unit.KG,
    },
    {
        "name": "[DEV SEED] Toned Milk 1L",
        "category": "Dairy",
        "mrp": Decimal("36.00"),
        "selling_price": Decimal("32.00"),
        "cost_price": Decimal("26.00"),
        "stock_quantity": Decimal("29.000"),
        "unit": Product.Unit.LITER,
    },
)
SEED_INVOICES = (
    (
        "dev-seed-invoice-1",
        3,
        (
            ("[DEV SEED] Masala Tea 250g", Decimal("2.000")),
            ("[DEV SEED] Butter Biscuits", Decimal("3.000")),
        ),
    ),
    (
        "dev-seed-invoice-2",
        7,
        (
            ("[DEV SEED] Basmati Rice", Decimal("1.250")),
            ("[DEV SEED] Toned Milk 1L", Decimal("2.000")),
        ),
    ),
    (
        "dev-seed-invoice-3",
        14,
        (
            ("[DEV SEED] Butter Biscuits", Decimal("5.000")),
            ("[DEV SEED] Toned Milk 1L", Decimal("1.000")),
        ),
    ),
)


class Command(BaseCommand):
    help = "Create development-only owner, shop, products, invoices, and worker accounts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Remove this command's marked records before recreating them.",
        )
        parser.add_argument(
            "--owner-only",
            action="store_true",
            help="Skip creating or updating the development worker.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG or os.getenv("ENVIRONMENT", "").strip().lower() == "production":
            raise CommandError(
                "seed_dev is development-only and requires DEBUG=True with "
                "ENVIRONMENT other than production."
            )

        owner_login = os.getenv("DEV_OWNER_LOGIN", "dev_seed_owner").strip()
        owner_password = os.getenv("DEV_OWNER_PASSWORD", "DevOnlyOwner2026!")
        worker_name = os.getenv("DEV_WORKER_NAME", "Dev Worker").strip()
        worker_code = os.getenv("DEV_WORKER_CODE", "DevWorker2026").strip()
        self._validate_configuration(
            owner_login, owner_password, worker_name, worker_code, options["owner_only"]
        )

        try:
            with transaction.atomic():
                if options["reset"]:
                    self._reset_seed_records()
                owner = self._get_or_create_owner(owner_login, owner_password)
                shop = self._get_or_create_shop(owner)
                products = self._seed_products(shop)
                self._seed_invoices(shop, owner, products)
                if not options["owner_only"]:
                    self._seed_worker(shop, worker_name, worker_code)
        except IntegrityError as exc:
            raise CommandError(
                "A configured development login conflicts with existing data. "
                "Use dedicated DEV_OWNER_LOGIN and DEV_WORKER_NAME values."
            ) from exc

        self._print_credentials(
            owner_login, owner_password, worker_name, worker_code, options["owner_only"]
        )
        self.stdout.write(
            self.style.WARNING(
                "Customer records were skipped because this backend has no customer profile model."
            )
        )

    def _validate_configuration(
        self, owner_login, owner_password, worker_name, worker_code, owner_only
    ):
        if not owner_login or len(owner_login) > 150:
            raise CommandError("DEV_OWNER_LOGIN must contain 1 to 150 characters.")
        if not owner_password:
            raise CommandError("DEV_OWNER_PASSWORD must not be empty.")
        if not owner_only:
            if not worker_name or len(worker_name) > 150:
                raise CommandError("DEV_WORKER_NAME must contain 1 to 150 characters.")
            if not re.fullmatch(r"[A-Za-z0-9]{8,64}", worker_code):
                raise CommandError(
                    "DEV_WORKER_CODE must contain 8 to 64 ASCII letters or digits."
                )

    def _get_or_create_owner(self, owner_login, owner_password):
        user_model = get_user_model()
        owner = user_model.objects.filter(email=SEED_OWNER_EMAIL).first()
        if owner is None:
            if user_model.objects.filter(username=owner_login).exists():
                raise CommandError(
                    "DEV_OWNER_LOGIN belongs to a different account; choose a dedicated login."
                )
            owner = user_model.objects.create_user(
                email=SEED_OWNER_EMAIL,
                username=owner_login,
                password=owner_password,
                role=CustomUser.Role.SHOP_OWNER,
                is_active=True,
                is_staff=False,
                is_superuser=False,
            )
        elif owner.role != CustomUser.Role.SHOP_OWNER:
            raise CommandError("The marked development owner account has an unexpected role.")

        if user_model.objects.filter(username=owner_login).exclude(pk=owner.pk).exists():
            raise CommandError(
                "DEV_OWNER_LOGIN belongs to a different account; choose a dedicated login."
            )
        owner.username = owner_login
        owner.role = CustomUser.Role.SHOP_OWNER
        owner.is_active = True
        owner.is_staff = False
        owner.is_superuser = False
        owner.set_password(owner_password)
        owner.save(
            update_fields=[
                "username",
                "role",
                "is_active",
                "is_staff",
                "is_superuser",
                "password",
            ]
        )
        return owner

    def _get_or_create_shop(self, owner):
        shop, _ = Shop.objects.update_or_create(
            owner=owner,
            defaults={
                "name": SEED_SHOP_NAME,
                "category": "Grocery",
                "description": "Development test shop created by seed_dev.",
                "address": "Development-only sample address",
                "status": Shop.Status.PUBLISHED,
            },
        )
        return shop

    def _seed_products(self, shop):
        products = {}
        for values in SEED_PRODUCTS:
            product, _ = Product.objects.update_or_create(
                shop=shop,
                name=values["name"],
                defaults={
                    **{key: value for key, value in values.items() if key != "name"},
                    "status": Product.Status.PUBLISHED,
                    "description": "Development-only inventory record created by seed_dev.",
                },
            )
            products[product.name] = product
        return products

    def _seed_invoices(self, shop, owner, products):
        now = timezone.now()
        for key, days_ago, lines in SEED_INVOICES:
            invoice, _ = Invoice.objects.update_or_create(
                shop=shop,
                idempotency_key=key,
                defaults={
                    "created_by": owner,
                    "request_signature": "seed_dev",
                    "status": Invoice.Status.COMPLETED,
                    "total_amount": Decimal("0.00"),
                },
            )
            Invoice.objects.filter(pk=invoice.pk).update(
                created_at=now - timedelta(days=days_ago)
            )

            total = Decimal("0.00")
            for product_name, quantity in lines:
                product = products[product_name]
                line_total = quantity * product.selling_price
                total += line_total
                InvoiceItem.objects.update_or_create(
                    invoice=invoice,
                    product=product,
                    defaults={
                        "product_name": product.name,
                        "quantity": quantity,
                        "unit_price": product.selling_price,
                        "line_total": line_total,
                    },
                )
            Invoice.objects.filter(pk=invoice.pk).update(total_amount=total)

    def _seed_worker(self, shop, worker_name, worker_code):
        user_model = get_user_model()
        worker = user_model.objects.filter(email=SEED_WORKER_EMAIL).first()
        if worker is None:
            if user_model.objects.filter(username=SEED_WORKER_USERNAME).exists():
                raise CommandError("The reserved development worker username is already in use.")
            worker = user_model.objects.create_user(
                email=SEED_WORKER_EMAIL,
                username=SEED_WORKER_USERNAME,
                password=None,
                role=CustomUser.Role.SHOP_WORKER,
            )
        elif worker.role != CustomUser.Role.SHOP_WORKER:
            raise CommandError("The marked development worker account has an unexpected role.")

        worker.username = SEED_WORKER_USERNAME
        worker.role = CustomUser.Role.SHOP_WORKER
        worker.assigned_shop = shop
        worker.worker_name = worker_name
        worker.worker_phone = ""
        if not check_password(worker_code, worker.worker_code_hash):
            if worker.worker_code_hash:
                worker.worker_code_version += 1
            worker.worker_code_hash = make_password(worker_code)
        worker.worker_code_version = max(worker.worker_code_version, 1)
        worker.worker_failed_attempts = 0
        worker.worker_locked_until = None
        worker.worker_last_login_at = None
        worker.is_active = True
        worker.is_worker_active = True
        worker.can_view_products = True
        worker.can_manage_inventory = True
        worker.can_confirm_bills = True
        worker.can_view_invoices = True
        worker.set_unusable_password()
        worker.save()

    def _reset_seed_records(self):
        owner = get_user_model().objects.filter(email=SEED_OWNER_EMAIL).first()
        shop = Shop.objects.filter(owner=owner).first() if owner else None
        if shop:
            Invoice.objects.filter(
                shop=shop,
                idempotency_key__in=[row[0] for row in SEED_INVOICES],
            ).delete()
            Product.objects.filter(
                shop=shop,
                name__in=[row["name"] for row in SEED_PRODUCTS],
            ).filter(invoice_items__isnull=True).delete()
        get_user_model().objects.filter(email=SEED_WORKER_EMAIL).delete()

    def _print_credentials(self, owner_login, owner_password, worker_name, worker_code, owner_only):
        rows = [
            ("Owner login (username)", owner_login),
            ("Owner password", owner_password),
        ]
        if not owner_only:
            rows.extend(
                [
                    ("Shopkeeper name", worker_name),
                    ("Shopkeeper code", worker_code),
                ]
            )
        rows.append(("Shop", SEED_SHOP_NAME))
        account_width = max(len("Account"), *(len(label) for label, _ in rows))
        value_width = max(len("Credential"), *(len(value) for _, value in rows))
        separator = f"+-{'-' * account_width}-+-{'-' * value_width}-+"
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Development test credentials"))
        self.stdout.write(separator)
        self.stdout.write(f"| {'Account':<{account_width}} | {'Credential':<{value_width}} |")
        self.stdout.write(separator)
        for label, value in rows:
            self.stdout.write(f"| {label:<{account_width}} | {value:<{value_width}} |")
        self.stdout.write(separator)
