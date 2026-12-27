import json
from decimal import Decimal
from django.test import TestCase
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import CustomUser, Shop
from products.models import Product
from shops.models import Offer
from admin_panel.models import AuditLog, AppSettings


class Phase2VerificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # 1. Developer user
        self.dev_user = CustomUser.objects.create_user(
            email="dev_test@shopgenie.internal",
            username="dev_test",
            password="StrongPassword123!",
            role=CustomUser.Role.DEVELOPER,
            is_active=True,
            is_staff=True,
        )

        # 2. Shop owner user + Shop
        self.owner_user = CustomUser.objects.create_user(
            email="owner_test@shopgenie.internal",
            username="owner_test",
            password="StrongPassword123!",
            role=CustomUser.Role.SHOP_OWNER,
            is_active=True,
        )
        self.shop = Shop.objects.create(
            name="Test Verification Mart",
            category="Grocery",
            description="A test store for verification",
            address="123 Test St, City",
            phone="+91 9876543210",
            status=Shop.Status.PUBLISHED,
            owner=self.owner_user,
        )

        # 3. Shop worker user
        self.worker_user = CustomUser.objects.create_user(
            email="worker_test@shopgenie.internal",
            username="worker_test",
            password="StrongPassword123!",
            role=CustomUser.Role.SHOP_WORKER,
            assigned_shop=self.shop,
            worker_name="Test Worker",
            is_active=True,
            is_worker_active=True,
        )

        # 4. Customer user
        self.customer_user = CustomUser.objects.create_user(
            email="customer_test@shopgenie.internal",
            username="customer_test",
            password="StrongPassword123!",
            role=CustomUser.Role.CUSTOMER,
            is_active=True,
        )

        # 5. Sample product & offer
        self.product = Product.objects.create(
            shop=self.shop,
            name="Test Organic Wheat",
            category="Grains",
            mrp=Decimal("100.00"),
            selling_price=Decimal("90.00"),
            cost_price=Decimal("70.00"),
            stock_quantity=Decimal("50.000"),
            unit="kg",
            status=Product.Status.PUBLISHED,
        )

        from django.utils import timezone
        self.offer = Offer.objects.create(
            shop=self.shop,
            title="Weekend 10% Off",
            description="Verified promotional discount",
            discount_type=Offer.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            scope=Offer.Scope.STORE_WIDE,
            end_date=timezone.now() + timezone.timedelta(days=7),
            is_active=True,
        )

        # Pre-seed AppSettings
        AppSettings.objects.get_or_create(app_key="customer_app")
        AppSettings.objects.get_or_create(app_key="owner_app")

        # Tokens
        worker_refresh = RefreshToken.for_user(self.worker_user)
        worker_refresh["worker_code_version"] = str(self.worker_user.worker_code_version)

        self.tokens = {
            "ANON": None,
            "CUSTOMER": str(RefreshToken.for_user(self.customer_user).access_token),
            "OWNER": str(RefreshToken.for_user(self.owner_user).access_token),
            "WORKER": str(worker_refresh.access_token),
            "DEVELOPER": str(RefreshToken.for_user(self.dev_user).access_token),
        }

    def _call(self, method, path, token=None, data=None):
        client = APIClient()
        if token:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        fn = getattr(client, method.lower())
        return fn(path, data=data, format="json" if data is not None else None)

    def test_admin_lists_can_find_records_by_database_id(self):
        records = (
            ("shops", self.shop),
            ("users", self.owner_user),
            ("products", self.product),
            ("offers", self.offer),
        )
        for resource, record in records:
            with self.subTest(resource=resource, record_id=record.pk):
                response = self._call(
                    "GET",
                    f"/api/admin/{resource}/?search={record.pk}",
                    self.tokens["DEVELOPER"],
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(record.pk, [item["id"] for item in response.data["results"]])

    def test_admin_shop_details_include_map_location_for_analysis(self):
        self.shop.latitude = Decimal("12.9716000")
        self.shop.longitude = Decimal("77.5946000")
        self.shop.show_location = True
        self.shop.save(update_fields=["latitude", "longitude", "show_location"])

        response = self._call(
            "GET",
            f"/api/admin/shops/{self.shop.id}/",
            self.tokens["DEVELOPER"],
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(str(response.data["latitude"]), "12.9716000")
        self.assertEqual(str(response.data["longitude"]), "77.5946000")
        self.assertTrue(response.data["show_location"])

        response = self._call(
            "PATCH",
            f"/api/admin/shops/{self.shop.id}/",
            self.tokens["DEVELOPER"],
            {"show_location": False},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.data["show_location"])

    # -------------------------------------------------------------------------
    # Test A & B: All Admin Endpoints Matrix (Anon, Customer, Owner, Worker, Dev)
    # -------------------------------------------------------------------------
    def test_all_admin_endpoints_access_matrix(self):
        endpoints = [
            ("GET", "/api/admin/me/", None),
            ("GET", "/api/admin/dashboard/", None),
            ("GET", "/api/admin/shops/", None),
            ("GET", f"/api/admin/shops/{self.shop.id}/", None),
            ("PATCH", f"/api/admin/shops/{self.shop.id}/", {"phone": "+91 9999999999"}),
            ("POST", f"/api/admin/shops/{self.shop.id}/publish/", None),
            ("POST", f"/api/admin/shops/{self.shop.id}/unpublish/", None),
            ("POST", f"/api/admin/shops/{self.shop.id}/suspend/", None),
            ("GET", "/api/admin/users/", None),
            ("GET", f"/api/admin/users/{self.worker_user.id}/", None),
            ("PATCH", f"/api/admin/users/{self.worker_user.id}/", {"can_view_invoices": True}),
            ("POST", f"/api/admin/users/{self.worker_user.id}/reset-code/", None),
            ("GET", "/api/admin/products/", None),
            ("GET", f"/api/admin/products/{self.product.id}/", None),
            ("PATCH", f"/api/admin/products/{self.product.id}/", {"selling_price": "85.00"}),
            ("GET", "/api/admin/offers/", None),
            ("GET", f"/api/admin/offers/{self.offer.id}/", None),
            ("PATCH", f"/api/admin/offers/{self.offer.id}/", {"description": "Updated"}),
            ("GET", "/api/admin/app-settings/customer_app/", None),
            ("PATCH", "/api/admin/app-settings/customer_app/", {"min_supported_version": "1.0.1"}),
            ("GET", "/api/admin/audit-logs/", None),
            ("GET", "/api/admin/health/", None),
            ("GET", "/api/admin/consistency-check/", None),
        ]

        matrix_results = []

        for method, path, data in endpoints:
            anon_resp = self._call(method, path, None, data)
            cust_resp = self._call(method, path, self.tokens["CUSTOMER"], data)
            owner_resp = self._call(method, path, self.tokens["OWNER"], data)
            worker_resp = self._call(method, path, self.tokens["WORKER"], data)
            dev_resp = self._call(method, path, self.tokens["DEVELOPER"], data)

            row = {
                "method": method,
                "path": path,
                "anon": anon_resp.status_code,
                "customer": cust_resp.status_code,
                "owner": owner_resp.status_code,
                "worker": worker_resp.status_code,
                "developer": dev_resp.status_code,
            }
            matrix_results.append(row)

            # Assertions for ITEM 3a: Non-developers must be rejected with 401 or 403
            self.assertIn(anon_resp.status_code, [401, 403], f"Anon should be 401/403 on {method} {path}")
            self.assertIn(cust_resp.status_code, [401, 403], f"Customer should be 401/403 on {method} {path}")
            self.assertIn(owner_resp.status_code, [401, 403], f"Owner should be 401/403 on {method} {path}")
            self.assertIn(worker_resp.status_code, [401, 403], f"Worker should be 401/403 on {method} {path}")

            # Assertions for ITEM 3b: Developer token must succeed (200 OK)
            self.assertEqual(dev_resp.status_code, 200, f"Developer should be 200 on {method} {path}")

        print("\n=== MATRIX RESULT JSON ===")
        print(json.dumps(matrix_results, indent=2))

    # -------------------------------------------------------------------------
    # Test C: Failed Developer Logins and Audit Logging
    # -------------------------------------------------------------------------
    def test_failed_and_successful_developer_logins_audit(self):
        login_url = "/api/admin/auth/login/"

        # 1. Unknown email
        resp_unknown = self.client.post(
            login_url,
            {"username": "ghost@shopgenie.internal", "password": "WrongPassword123!"},
            format="json",
        )
        self.assertEqual(resp_unknown.status_code, 400)

        # 2. Wrong password for existing developer
        resp_wrong_pw = self.client.post(
            login_url,
            {"username": self.dev_user.email, "password": "BadPassword999!"},
            format="json",
        )
        self.assertEqual(resp_wrong_pw.status_code, 400)

        # 3. Non-developer account (Customer attempting dev login)
        resp_non_dev = self.client.post(
            login_url,
            {"username": self.customer_user.email, "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(resp_non_dev.status_code, 403)
        self.assertIn("Access denied. Developer account required.", resp_non_dev.data.get("detail", ""))

        # 4. Correct developer login
        resp_ok = self.client.post(
            login_url,
            {"username": self.dev_user.email, "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(resp_ok.status_code, 200)
        self.assertIn("access", resp_ok.data)

        # Verify audit logs created
        logs = list(AuditLog.objects.all().values("actor_email", "event_type", "action"))
        print("\n=== LOGIN AUDIT LOG ENTRIES ===")
        for log in logs:
            print(f"- [{log['event_type']}] Actor: {log['actor_email']} | Action: {log['action']}")

        # Ensure we have at least 3 LOGIN_FAIL and 1 LOGIN_OK
        fail_logs = [l for l in logs if l["event_type"] == AuditLog.EventType.LOGIN_FAIL]
        ok_logs = [l for l in logs if l["event_type"] == AuditLog.EventType.LOGIN_OK]
        self.assertGreaterEqual(len(fail_logs), 3)
        self.assertGreaterEqual(len(ok_logs), 1)

    # -------------------------------------------------------------------------
    # Test D: Audit Log Immutability (POST, PUT, PATCH, DELETE rejected)
    # -------------------------------------------------------------------------
    def test_audit_log_immutability(self):
        audit_url = "/api/admin/audit-logs/"
        headers = {"HTTP_AUTHORIZATION": f"Bearer {self.tokens['DEVELOPER']}"}

        # Try POST
        resp_post = self.client.post(audit_url, {"action": "fake"}, format="json", **headers)
        self.assertEqual(resp_post.status_code, 405)

        # Try PUT
        resp_put = self.client.put(audit_url, {"action": "fake"}, format="json", **headers)
        self.assertEqual(resp_put.status_code, 405)

        # Try PATCH
        resp_patch = self.client.patch(audit_url, {"action": "fake"}, format="json", **headers)
        self.assertEqual(resp_patch.status_code, 405)

        # Try DELETE
        resp_del = self.client.delete(audit_url, **headers)
        self.assertEqual(resp_del.status_code, 405)

        print("\n=== AUDIT LOG IMMUTABILITY RESPONSES ===")
        print(f"POST   -> HTTP {resp_post.status_code} ({resp_post.data})")
        print(f"PUT    -> HTTP {resp_put.status_code} ({resp_put.data})")
        print(f"PATCH  -> HTTP {resp_patch.status_code} ({resp_patch.data})")
        print(f"DELETE -> HTTP {resp_del.status_code} ({resp_del.data})")

    # -------------------------------------------------------------------------
    # Test E: Shop Publish / Unpublish / Suspend Lifecycle & Public Visibility
    # -------------------------------------------------------------------------
    def test_shop_publish_lifecycle_visibility(self):
        dev_token = self.tokens["DEVELOPER"]

        # Step 1: Create a DRAFT shop with dedicated owner
        draft_owner = CustomUser.objects.create_user(
            email="draft_owner_test@shopgenie.internal",
            username="draft_owner_test",
            password="StrongPassword123!",
            role=CustomUser.Role.SHOP_OWNER,
        )
        draft_shop = Shop.objects.create(
            name="Lifecycle Fresh Mart",
            category="Supermarket",
            address="789 Market Rd",
            phone="+91 9123456789",
            status=Shop.Status.DRAFT,
            owner=draft_owner,
        )

        public_url = "/api/shops/"
        # Check public customer endpoint: draft shop must NOT appear
        resp_public_1 = self.client.get(public_url)
        self.assertEqual(resp_public_1.status_code, 200)
        results_1 = resp_public_1.data.get("results", [])
        shop_ids_1 = [s["id"] for s in results_1]
        self.assertNotIn(draft_shop.id, shop_ids_1, "Draft shop should NOT be visible to public")

        # Step 2: Publish via admin endpoint
        publish_url = f"/api/admin/shops/{draft_shop.id}/publish/"
        resp_pub = self._call("POST", publish_url, dev_token)
        self.assertEqual(resp_pub.status_code, 200)
        self.assertEqual(resp_pub.data["status"], "PUBLISHED")

        # Check public endpoint: shop MUST now appear
        resp_public_2 = self.client.get(public_url)
        results_2 = resp_public_2.data.get("results", [])
        shop_ids_2 = [s["id"] for s in results_2]
        self.assertIn(draft_shop.id, shop_ids_2, "Published shop MUST be visible to public")

        # Step 3: Unpublish via admin endpoint
        unpublish_url = f"/api/admin/shops/{draft_shop.id}/unpublish/"
        resp_unpub = self._call("POST", unpublish_url, dev_token)
        self.assertEqual(resp_unpub.status_code, 200)
        self.assertEqual(resp_unpub.data["status"], "DRAFT")

        # Check public endpoint: shop must disappear
        resp_public_3 = self.client.get(public_url)
        results_3 = resp_public_3.data.get("results", [])
        shop_ids_3 = [s["id"] for s in results_3]
        self.assertNotIn(draft_shop.id, shop_ids_3, "Unpublished shop must disappear from public")

        # Step 4: Re-publish and then Suspend
        self._call("POST", publish_url, dev_token)
        suspend_url = f"/api/admin/shops/{draft_shop.id}/suspend/"
        resp_susp = self._call("POST", suspend_url, dev_token)
        self.assertEqual(resp_susp.status_code, 200)
        self.assertEqual(resp_susp.data["status"], "SUSPENDED")

        # Check public endpoint: suspended shop must disappear
        resp_public_4 = self.client.get(public_url)
        results_4 = resp_public_4.data.get("results", [])
        shop_ids_4 = [s["id"] for s in results_4]
        self.assertNotIn(draft_shop.id, shop_ids_4, "Suspended shop must NOT be visible to public")

        print("\n=== SHOP LIFECYCLE VERIFIED ===")
        print(f"1. DRAFT state in /api/shops/ -> Not present")
        print(f"2. After /publish/ -> Present in /api/shops/")
        print(f"3. After /unpublish/ -> Disappeared from /api/shops/")
        print(f"4. After /suspend/ -> Disappeared from /api/shops/")

    # -------------------------------------------------------------------------
    # Test F: Developer Login Rate Limiting (Throttle: 5/min)
    # -------------------------------------------------------------------------
    def test_developer_login_throttling(self):
        cache.clear()
        login_url = "/api/admin/auth/login/"
        payload = {"username": self.dev_user.email, "password": "WrongPassword!"}

        statuses = []
        for i in range(1, 7):
            resp = self.client.post(login_url, payload, format="json", REMOTE_ADDR="192.168.1.50")
            statuses.append((i, resp.status_code, getattr(resp, "data", {})))

        print("\n=== THROTTLE ATTEMPTS 1 TO 6 ===")
        for attempt, status_code, data in statuses:
            print(f"Attempt {attempt}: HTTP {status_code} - {data}")

        # Attempts 1 to 5 should be processed (400 Bad Request due to wrong password)
        for i in range(5):
            self.assertEqual(statuses[i][1], 400, f"Attempt {i+1} should be processed (400)")

        # Attempt 6 must be 429 Too Many Requests
        self.assertEqual(statuses[5][1], 429, "6th attempt must be throttled with HTTP 429")

    # -------------------------------------------------------------------------
    # Test G: Immediate Refusal on is_active=False or Role Change
    # -------------------------------------------------------------------------
    def test_developer_token_immediate_invalidation(self):
        token = str(RefreshToken.for_user(self.dev_user).access_token)
        me_url = "/api/admin/me/"

        # 1. Valid active developer succeeds
        resp1 = self._call("GET", me_url, token)
        self.assertEqual(resp1.status_code, 200)

        # 2. Deactivate developer in DB (is_active = False)
        self.dev_user.is_active = False
        self.dev_user.save()

        # Same token must be rejected immediately
        resp2 = self._call("GET", me_url, token)
        self.assertIn(resp2.status_code, [401, 403], "Deactivated developer token must be refused")

        # 3. Re-activate but change role away from DEVELOPER to CUSTOMER
        self.dev_user.is_active = True
        self.dev_user.role = CustomUser.Role.CUSTOMER
        self.dev_user.save()

        # Authentication may reject the role-changed token (401) before the
        # developer permission check (403), but it must never be accepted.
        resp3 = self._call("GET", me_url, token)
        self.assertIn(resp3.status_code, [401, 403], "Role-changed developer token must be refused")

        print("\n=== IMMEDIATE TOKEN INVALIDATION VERIFIED ===")
        print(f"Active DEVELOPER role: HTTP {resp1.status_code}")
        print(f"is_active=False: HTTP {resp2.status_code}")
        print(f"role=CUSTOMER: HTTP {resp3.status_code}")
