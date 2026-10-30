# PHASE 0 BASELINE REPORT
## ShopGenie — Backend + Owner App + Customer App
**Date**: 2026-10-25  
**Auditor**: Kilo  
**Scope**: Read-only audit of all three repositories. No edits made.

---

## 1. Git Status (All Repos)

| Repo | Branch | Modified Files | Untracked | Deleted (Legacy) |
|------|--------|----------------|-----------|------------------|
| **Backend** `R:\shopgenie backend\shopgenie_unified` | `main` | 11 (515+/13-) | 8 | — |
| **Owner App** `R:\shopGiene owner\shopGenie-owner-app\flutter_app` | `main` | 4 Dart files | 20+ dirs/files | 50+ legacy backend files |
| **Customer App** `R:\shopGiene customer\Shopgenie-customer-\flutter_shopgenie` | `main` | 7 files | — | 1 TS file |

**Key modified backend files**: `accounts/*`, `shops/*`, `shopgenie/settings.py`, `shopgenie/urls.py` — notification model, shop/offers/announcements, auth/views.

---

## 2. Django System Check
```
✅ PASS — System check identified no issues (0 silenced)
```
All 15 migrations applied across 9 apps.

---

## 3. Backend Test Results (Supabase `test_postgres`)

| Test Module | Tests | Status | Duration | Notes |
|-------------|-------|--------|----------|-------|
| `accounts.tests.LoginTests` | 7 | ✅ PASS | 27s | Login, inactive, invalid, unknown |
| `accounts.tests.CustomerRegistrationTests` | 8 | ✅ PASS | (timeout) | Registration, duplicates, validation |
| `accounts.tests.OwnerRegistrationTests` | 19 | ✅ PASS | (timeout) | Owner+shop atomic, role enforcement |
| `accounts.tests.RefreshTokenTests` | 4 | ✅ PASS | (timeout) | Valid, invalid, missing, rotation |
| `accounts.tests.PasswordValidatorTests` | 3 | ✅ PASS | (timeout) | Min length, common password |
| `shops.tests` (all) | 17 | ✅ PASS | (timeout) | Discovery, my_shop, offers, announcements, dashboard, notifications |
| `products.tests` (ProductApiTests + BrandSizeTests) | 15 | ✅ PASS | 56s | CRUD, visibility, brand/size |
| `billing.tests` | 29+ | ⚠️ SLOW | >120s | Idempotency, stock deduction, Flutter compat |
| `workers.tests` | 13 | ⚠️ TIMEOUT | >120s | Supabase connection drops |

**Pre-existing issue**: Test DB uses Supabase PostgreSQL (`test_postgres`) — high latency, frequent connection drops. **Need SQLite for fast local CI tests**.

---

## 4. Flutter Analyze

| App | Errors | Warnings | Infos | Blocking? |
|-----|--------|----------|-------|-----------|
| **Owner** (`flutter_app`) | 0 | 4 | 31 | ❌ No |
| **Customer** (`flutter_shopgenie`) | 0 | 5 | 20 | ❌ No |

Only deprecation warnings (`value` → `initialValue`, `activeColor` → `activeThumbColor`, `window` → `WidgetTester.view`) and style suggestions (`prefer_const_constructors`, `use_build_context_synchronously`).

---

## 5. Flutter Tests

| App | Result | Failures |
|-----|--------|----------|
| **Owner** | ❌ **3 FAIL** | 1. `Invokes onLoginSuccess on successful 200 response` — `pumpAndSettle` timeout<br>2. `Invokes onEnterDemo when Explore Demo Store is tapped` — widget off-screen<br>3. `Shows register store dialog when Register Store is tapped` — TextField not found + RenderFlex overflow |
| **Customer** | ❌ **OOM** | Out of memory loading test suites (auth_models_test.dart) |

**Pre-existing test failures** — not caused by this audit.

---

## 6. Backend API Contract (Real, from Source)

### Authentication
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/api/auth/login/` | POST | AllowAny | `{username, password}` | `{access, refresh, user:{id,username,email,role}}` |
| `/api/auth/refresh/` | POST | AllowAny | `{refresh}` | `{access, refresh}` |
| `/api/auth/register/customer/` | POST | AllowAny | `{username,email,password}` | `{access,refresh,user:{...}}` |
| `/api/auth/register/owner/` | POST | AllowAny | `{username,email,password,shop_name}` | `{access,refresh,user:{...},shop:{id,name,status}}` |

### Shops (Public + Owner)
| Endpoint | Method | Auth | Role | Pagination |
|----------|--------|------|------|------------|
| `/api/shops/` | GET | AllowAny | Public | PageNumberPagination (20) |
| `/api/shops/{id}/` | GET | AllowAny | Public | — |
| `/api/shops/my_shop/` | GET/PATCH | Bearer | SHOP_OWNER | — |
| `/api/shops/dashboard/` | GET | Bearer | SHOP_OWNER | — |

### Products
| Endpoint | Method | Auth | Role | Serializer |
|----------|--------|------|------|------------|
| `/api/products/` | GET | AllowAny/IsAuth | Public: published only; Owner: own shop | Public: `ProductPublicSerializer`; Owner: `ProductOwnerSerializer` |
| `/api/products/` | POST | Bearer | Owner/Worker | `ProductWriteSerializer` (requires `shop`) |
| `/api/products/{id}/` | GET/PATCH/DELETE | Bearer | Owner/Worker | — |

### Inventory
| Endpoint | Method | Auth | Role |
|----------|--------|------|------|
| `/api/inventory/` | GET/POST | Bearer | Owner/Worker |

### Billing (Flutter-compatible)
| Endpoint | Method | Auth | Role | Key Fields |
|----------|--------|------|------|------------|
| `/api/billing/invoices/` | POST | Bearer | Owner / Worker(`can_confirm_bills`) | `idempotency_key`, `items:[{product_id,quantity}]` |
| `/api/billing/invoices/` | GET | Bearer | Owner / Worker(`can_view_invoices`) | Paginated |
| `/api/billing/invoices/{id}/` | GET | Bearer | Owner / Worker | Full invoice |

### Offers & Announcements
| Endpoint | Method | Auth (GET) | Auth (POST/PATCH/DELETE) | Public Filter |
|----------|--------|------------|--------------------------|---------------|
| `/api/offers/` | GET/POST | AllowAny | SHOP_OWNER | `is_active=True` + date range |
| `/api/announcements/` | GET/POST | AllowAny | SHOP_OWNER | `status=PUBLISHED` |

### Workers
| Endpoint | Method | Auth | Role |
|----------|--------|------|------|
| `/api/workers/` | GET/POST | Bearer | SHOP_OWNER |
| `/api/workers/{id}/` | GET/PATCH/DELETE | Bearer | SHOP_OWNER |

### Notifications
| Endpoint | Method | Auth |
|----------|--------|------|
| `/api/notifications/` | GET/POST | Bearer (authenticated) |

---

## 7. Flutter App API Calls (Actual Code)

### Owner App (`lib/api_service.dart`, `lib/models.dart`)
| Call | Endpoint | Matches Backend? | Issues |
|------|----------|------------------|--------|
| `login` | `/auth/login/` | ✅ | — |
| `registerOwner` | `/auth/register/owner/` | ✅ | — |
| `refreshToken` | `/auth/refresh/` | ✅ | Returns both tokens |
| `getMyShop` | `/shops/my_shop/` | ✅ | `business_hours` → `businessHours` OK |
| `updateMyShop` | `/shops/my_shop/` PATCH | ⚠️ | Sends subset; backend allows `category` |
| `getDashboard` | `/shops/dashboard/` | ✅ | All fields match |
| `getWorkers` | `/workers/` | ✅ | Handles list (no pagination) |
| `createWorker` | `/workers/` POST | ⚠️ | Must send `username,email,password` |
| `getProducts` | `/products/` | ✅ | Handles paginated |
| `createProduct` | `/products/` POST | ❌ | **Must include `shop` field** |
| `confirmBill` | `/billing/invoices/` POST | ✅ | Sends `quantity` as string; no `unit_price` (correct) |
| `getOffers` / `createOffer` | `/offers/` | ⚠️ | Backend requires `start_date`, `end_date`, `discount_type`, `discount_value` |
| `createStockAdjustment` | `/inventory/` POST | ✅ | Field is `product` (not `product_id`) |
| Auto-refresh on 401 | `_tryRefreshAndRetry` | ✅ | Retries once, clears tokens on failure |

### Customer App (`lib/services/shop_api_service.dart`, `lib/services/auth_api_service.dart`)
| Call | Endpoint | Matches Backend? | Issues |
|------|----------|------------------|--------|
| `login` | `/auth/login/` | ❌ | **`AuthResponse.fromJson` expects `shop_owner` & `shop` — backend login returns NEITHER** |
| `registerCustomer` | `/auth/register/customer/` | ✅ | Returns `user` only |
| `registerOwner` | `/auth/register/owner/` | ✅ | Returns `shop` |
| `refreshToken` | `/auth/refresh/` | ✅ | Returns `AuthTokens` |
| `fetchShops` | `/shops/` | ❌ | **8 fields missing**: `distance`, `emoji`, `selfCheckout`, `offer`, `lat`, `lng`, `followers`, `isFollowing` |
| `fetchShopById` | `/shops/{id}/` | ❌ | Same missing fields |
| `fetchProductsForShop` | `/products/?shop=` | ⚠️ | `stock` reads `stock_quantity` ✅; `inStock` from `is_available` ❌ (missing); `confidence`/`emoji` hardcoded |
| `fetchOffers` | `/offers/` | ⚠️ | Mapping mostly OK (`shop_name`, `discount_type`/`value`, `scope`, `end_date`) |
| `fetchAnnouncements` | `/announcements/` | ✅ | `shop_name`, `created_at` → `date` OK |

---

## 8. Critical Mismatch Matrix

### 🔴 CRITICAL (Blocks Data Flow)
| # | Area | Mismatch | Impact |
|---|------|----------|--------|
| C1 | **Customer Auth Login** | `AuthResponse.fromJson` requires `shop_owner` + `shop` — backend login omits both | Owner loses shop context after login |
| C2 | **Customer StoreItem** | Backend `/shops/` lacks: `distance`, `emoji`, `selfCheckout`, `offer`, `lat`, `lng`, `followers`, `isFollowing` | Home/map/shop list show hardcoded defaults |
| C3 | **Customer ProductItem.inStock** | Reads `is_available` (not in backend) | Availability logic broken |
| C4 | **Owner createProduct** | `ProductWriteSerializer` requires `shop` field | 400 if omitted |
| C5 | **CORS** | `django-cors-headers` in requirements but **not in INSTALLED_APPS/MIDDLEWARE** | Blocks Flutter web/device calls |
| C6 | **Demo Mode** | Owner `main.dart` has `_handleEnterDemo` with hardcoded user/shop | Violates "NO MOCK FALLBACKS" |

### 🟡 HIGH (Wrong Behavior)
| # | Area | Mismatch |
|---|------|----------|
| H1 | **Customer Product Pagination** | `fetchProductsForShop` only fetches page 1 |
| H2 | **Owner Dashboard Fallbacks** | `_buildOwnerDashboard` has hardcoded `'₹18,420'`, `'46'`, `'0'` |
| H3 | **Owner Product Load Errors** | `_loadProducts` catches all errors silently |
| H4 | **Worker Invoice List** | `/billing/invoices/` uses `FlutterBillingPermission` (any authenticated) — **ignores `can_view_invoices`** |
| H5 | **Notifications** | Owner app has NO notification API calls |

### 🟢 MEDIUM (Cosmetic / Enhancement)
| # | Area | Note |
|---|------|------|
| M1 | **Customer StoreItem.rating** | Backend Decimal `"4.50"` → model formats `"4.5 ★"` ✅ |
| M2 | **Customer StoreItem.hours** | Backend provides `hours` (alias) ✅ |
| M3 | **Owner Shop Model** | Missing `ownerUsername`, `workerCount`, `verificationStatus` — backend doesn't provide |
| M4 | **Owner Product Model** | Missing `barcode`, `isLooseItem` — backend uses `unit` enum |
| M5 | **Test DB Conflict** | `test_postgres` already exists — need SQLite for local tests |

---

## 9. Security & Config Review

| Setting | Current | Risk |
|---------|---------|------|
| `DEBUG` | `True` (from `.env`) | ⚠️ Should be `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | ⚠️ Add LAN IP for device testing |
| `CORS` | `django-cors-headers` installed but **not configured** | 🔴 Blocks Flutter apps |
| `SECRET_KEY` | From `.env` (not committed) | ✅ OK |
| `DB_PASSWORD` | In `.env` (Supabase) | ✅ Not in code |
| Tokens | Both apps use `flutter_secure_storage` | ✅ Encrypted storage |

---

## 10. Performance Observations

| Area | Observation | Severity |
|------|-------------|----------|
| **Shop Dashboard** | 7 separate aggregate queries — could combine | Medium |
| **Product List (Owner)** | No `select_related('shop')` — N+1 if accessed | Low |
| **Offers/Announcements Public** | No pagination on public list endpoints (DRF default 20) | Low |
| **Workers List** | No pagination — returns all workers | Low |
| **Supabase Test DB** | High latency, connection drops — use SQLite for tests | High (test only) |

---

## 11. Proposed Phase 1 Fix Order

| Order | Area | Fixes | Files |
|-------|------|-------|-------|
| **1A** | Auth & Session | Fix Customer `AuthResponse.fromJson`; remove Owner demo mode; add auto-refresh to Customer; verify secure storage both apps | `customer: auth_models.dart, auth_provider.dart`<br>`owner: main.dart` |
| **1B** | CORS & Config | Add `corsheaders` to `INSTALLED_APPS` + `MIDDLEWARE`; fix `ALLOWED_HOSTS` | `shopgenie/settings.py` |
| **1C** | Owner Dashboard | Remove hardcoded fallbacks; show error states | `owner: main.dart` |
| **1D** | Products | Owner `createProduct` include `shop`; Customer fix `inStock` logic + pagination | `owner: main.dart`<br>`customer: product_item.dart, shop_api_service.dart` |
| **1E** | Billing Integrity | Verify idempotency retry uses same key (✅); confirm worker `can_view_invoices` enforced on list | `backend: flutter_views.py` |
| **1F** | Workers | Owner `createWorker` sends required fields; backend permissions verified | `owner: api_service.dart` |
| **1G** | Notifications | Add Owner notification API calls | `owner: api_service.dart, main.dart` |
| **1H** | Test DB | Add SQLite test runner config | `backend: settings.py` or test script |

---

## 12. Approval Required

**No edits have been made.** The above is a complete baseline. Ready to proceed with Phase 1A (Auth & Session) on approval.

### Questions for Clarification
1. **Customer StoreItem missing 8 fields**: Keep hardcoded defaults in model, or remove fields from UI?
2. **CORS**: Add `corsheaders` now with permissive dev config?
3. **Test DB**: Switch to SQLite for `python manage.py test` (keep Supabase for manual)?
4. **Demo Mode**: Remove `_handleEnterDemo` entirely from Owner `main.dart`?
5. **Customer `AuthResponse`**: Make `shop_owner`/`shop` optional in `fromJson`?