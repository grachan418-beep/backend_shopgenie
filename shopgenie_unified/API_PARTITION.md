# ShopGenie API Partition — Shop Owner vs Customer

**Purpose**: Clear separation of backend endpoints by consumer app. Use this as the single reference for Flutter integration.

---

## 1. Authentication (Both Apps)

| App | Endpoint | Method | Request | Response |
|-----|----------|--------|---------|----------|
| **Both** | `/api/auth/login/` | POST | `{username, password}` | `{access, refresh, user: {id, username, email, role}}` |
| **Both** | `/api/auth/refresh/` | POST | `{refresh}` | `{access, refresh}` |
| **Customer** | `/api/auth/register/customer/` | POST | `{username, email, password}` | `{access, refresh, user: {...}}` |
| **Owner** | `/api/auth/register/owner/` | POST | `{username, email, password, shop_name}` | `{access, refresh, user: {...}, shop: {id, name, status}}` |

**Token Storage**: Both apps use `flutter_secure_storage` (encrypted).  
**Auth Header**: `Authorization: Bearer <access_token>` on all protected calls.  
**Auto-refresh**: On 401, retry once with refreshed token.

---

## 2. Shop Owner App — Full API Surface

**Base URL**: `http://<host>:8000/api`  
**Required Role**: `SHOP_OWNER` (enforced by `IsShopOwner` permission)  
**Shop Scope**: All writes scoped to `request.user.owned_shop`

### 2.1 Shop Profile
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/shops/my_shop/` | GET | Owner | — | `ShopOwnerSerializer` |
| `/shops/my_shop/` | PATCH | Owner | `{name, category, description, address, phone, business_hours}` | `ShopOwnerSerializer` |
| `/shops/dashboard/` | GET | Owner | — | `DashboardData` (see below) |

**ShopOwnerSerializer Fields**:
```json
{
  "id": 1,
  "name": "My Store",
  "category": "Grocery",
  "description": "...",
  "address": "...",
  "phone": "+91...",
  "business_hours": "9-21",
  "status": "PUBLISHED",
  "rating": "4.50"
}
```

**DashboardData Fields**:
```json
{
  "shop_id": 1,
  "shop_name": "My Store",
  "shop_status": "PUBLISHED",
  "total_products": 150,
  "available_products": 142,
  "low_stock_products": 5,
  "active_offers": 3,
  "total_invoices": 1200,
  "total_sales": 450000.00,
  "today_invoices": 45,
  "today_sales": 18500.00,
  "active_workers": 3,
  "recent_invoices": [...]
}
```

### 2.2 Products (Owner/Worker)
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/products/` | GET | Owner/Worker | `?page, ?shop, ?category, ?search` | Paginated `ProductOwnerSerializer` |
| `/products/` | POST | Owner/Worker | `ProductWriteSerializer` | `ProductOwnerSerializer` |
| `/products/{id}/` | GET | Owner/Worker | — | `ProductOwnerSerializer` |
| `/products/{id}/` | PATCH | Owner/Worker | `ProductWriteSerializer` (partial) | `ProductOwnerSerializer` |
| `/products/{id}/` | DELETE | Owner/Worker | — | 204 |

**ProductWriteSerializer** (required fields):
```json
{
  "shop": 1,
  "name": "Product",
  "category": "General",
  "brand": "",
  "size": "",
  "description": "",
  "mrp": "100.00",
  "selling_price": "80.00",
  "cost_price": "50.00",
  "stock_quantity": "10",
  "unit": "PIECE",
  "image_url": "",
  "status": "PUBLISHED"
}
```
**Validation**: `mrp >= selling_price >= cost_price`

### 2.3 Inventory
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/inventory/` | GET | Owner/Worker | `?page` | Paginated `StockAdjustmentSerializer` |
| `/inventory/` | POST | Owner/Worker | `{product, delta, reason, note?}` | `StockAdjustmentSerializer` |

**Reasons**: `RESTOCK`, `CORRECTION`, `DAMAGE`, `OTHER`  
**Atomic**: Stock updated with `select_for_update`, negative stock rejected.

### 2.4 Billing (Flutter-Compatible)
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/billing/invoices/` | POST | Owner / Worker(`can_confirm_bills`) | See below | `Invoice` |
| `/billing/invoices/` | GET | Owner / Worker(`can_view_invoices`) | `?page` | Paginated summaries |
| `/billing/invoices/{id}/` | GET | Owner / Worker | — | Full invoice |

**POST Request** (`FlutterInvoiceSerializer`):
```json
{
  "idempotency_key": "uuid-v4",
  "payment_mode": "cash",
  "customer_name": "Walk-in",
  "customer_phone": "+91...",
  "items": [
    {"product_id": 1, "quantity": "2"},
    {"product_id": 5, "quantity": "1.5"}
  ]
}
```
**Key Rules**:
- `unit_price` **ignored** — server uses `product.selling_price`
- **Idempotent**: Same `idempotency_key` + same payload → returns existing invoice (200)
- Different payload → 409 Conflict
- **Atomic**: Stock deducted via `StockAdjustment` in same transaction

### 2.5 Offers
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/offers/` | GET | Owner (write) / AllowAny (read) | `?shop, ?page` | Paginated `OfferSerializer` |
| `/offers/` | POST | Owner | `OfferSerializer` (no `shop`, `is_valid`) | `OfferSerializer` |
| `/offers/{id}/` | PATCH | Owner | Partial | `OfferSerializer` |
| `/offers/{id}/` | DELETE | Owner | — | 204 |

**OfferSerializer Write Fields**:
```json
{
  "title": "Summer Sale",
  "description": "20% off all items",
  "discount_type": "PERCENTAGE",
  "discount_value": "20.00",
  "scope": "STORE_WIDE",
  "applicable_product": 1,
  "start_date": "2026-06-01T00:00:00Z",
  "end_date": "2026-08-31T23:59:59Z",
  "is_active": true
}
```
**Public GET** filters: `is_active=True` + `start_date <= now <= end_date`

### 2.6 Announcements
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/announcements/` | GET | Owner (write) / AllowAny (read) | `?shop, ?page` | Paginated `AnnouncementSerializer` |
| `/announcements/` | POST | Owner | `AnnouncementSerializer` (no `shop`, `created_by`) | `AnnouncementSerializer` |
| `/announcements/{id}/` | PATCH | Owner | Partial | `AnnouncementSerializer` |
| `/announcements/{id}/` | DELETE | Owner | — | 204 |

**Public GET** filters: `status=PUBLISHED`

### 2.7 Workers
| Endpoint | Method | Auth | Request | Response |
|----------|--------|------|---------|----------|
| `/workers/` | GET | Owner | — | List `WorkerSerializer` |
| `/workers/` | POST | Owner | `WorkerCreateSerializer` | `WorkerSerializer` |
| `/workers/{id}/` | GET | Owner | — | `WorkerSerializer` |
| `/workers/{id}/` | PATCH | Owner | Allowed: `first_name, last_name, is_worker_active, can_view_invoices, can_confirm_bills` | `WorkerSerializer` |
| `/workers/{id}/` | DELETE | Owner | — | 204 |

**WorkerCreateSerializer**:
```json
{
  "username": "worker1",
  "email": "worker@example.com",
  "password": "secure123",
  "first_name": "John",
  "last_name": "Doe",
  "is_worker_active": true,
  "can_view_invoices": true,
  "can_confirm_bills": false
}
```
**Assigned to owner's shop automatically** (server-side).

### 2.8 Notifications (Backend Only — App Missing)
| Endpoint | Method | Auth | Request |
|----------|--------|------|---------|
| `/notifications/` | GET | Authenticated | `?unread_only=true` |
| `/notifications/` | POST | Authenticated | `{recipient, title, message}` |
| `/notifications/read_all/` | POST | Authenticated | — |

---

## 3. Customer App — Full API Surface

**Base URL**: `http://<host>:8000/api`  
**Auth**: None required for public reads; Customer auth for future features  
**Visibility**: Only `PUBLISHED` shops, `PUBLISHED` products, active offers, published announcements

### 3.1 Shops (Public)
| Endpoint | Method | Auth | Query Params | Response |
|----------|--------|------|--------------|----------|
| `/shops/` | GET | AllowAny | `?page, ?page_size, ?category, ?search` | Paginated `ShopPublicSerializer` |
| `/shops/{id}/` | GET | AllowAny | — | `ShopPublicSerializer` |

**ShopPublicSerializer Fields**:
```json
{
  "id": 1,
  "name": "My Store",
  "category": "Grocery",
  "description": "...",
  "address": "...",
  "phone": "+91...",
  "business_hours": "9-21",
  "hours": "9-21",
  "rating": "4.50",
  "status": "PUBLISHED"
}
```

### 3.2 Products (Public)
| Endpoint | Method | Auth | Query Params | Response |
|----------|--------|------|--------------|----------|
| `/products/` | GET | AllowAny | `?page, ?shop, ?category, ?search` | Paginated `ProductPublicSerializer` |
| `/products/{id}/` | GET | AllowAny | — | `ProductPublicSerializer` |

**ProductPublicSerializer Fields**:
```json
{
  "id": 1,
  "shop": 1,
  "store_id": "1",
  "store_name": "My Store",
  "name": "Product",
  "category": "General",
  "brand": "Brand",
  "size": "500g",
  "description": "...",
  "mrp": "100.00",
  "selling_price": "80.00",
  "price": "80.00",
  "stock_quantity": "10.000",
  "unit": "PIECE",
  "image_url": ""
}
```
**Note**: No `cost_price`, no `status` (only published returned)

### 3.3 Offers (Public)
| Endpoint | Method | Auth | Query Params | Response |
|----------|--------|------|--------------|----------|
| `/offers/` | GET | AllowAny | `?shop, ?page` | Paginated `OfferSerializer` (filtered active) |

### 3.4 Announcements (Public)
| Endpoint | Method | Auth | Query Params | Response |
|----------|--------|------|--------------|----------|
| `/announcements/` | GET | AllowAny | `?shop, ?page` | Paginated `AnnouncementSerializer` (filtered published) |

### 3.5 Search
| Endpoint | Method | Auth | Query Params |
|----------|--------|------|--------------|
| `/products/` | GET | AllowAny | `?search=query&category=X&shop=Y` |

---

## 4. Shared / Utility Endpoints

| Endpoint | Used By | Description |
|----------|---------|-------------|
| `/api/invoices/` | Owner (alt) | Standard invoice list/create (non-Flutter) |
| `/api/invoices/{id}/` | Owner (alt) | Standard invoice detail |

---

## 5. Permission Matrix

| Role | Shops | Products | Inventory | Billing | Offers | Announcements | Workers | Notifications |
|------|-------|----------|-----------|---------|--------|---------------|---------|---------------|
| **CUSTOMER** | Read (published) | Read (published) | — | — | Read (active) | Read (published) | — | Own only |
| **SHOP_WORKER** | Read (own) | CRUD (own shop) | CRUD (own shop) | Create (`can_confirm_bills`), List (`can_view_invoices`) | Read (own shop) | Read (own shop) | — | Own only |
| **SHOP_OWNER** | CRUD (own) | CRUD (own shop) | CRUD (own shop) | Full access | CRUD (own shop) | CRUD (own shop) | CRUD (own shop) | Own + send |

---

## 6. Error Response Format (All Endpoints)

```json
// 400 Validation Error
{
  "field_name": ["Error message"]
}

// 401 Unauthorized
{"detail": "Authentication credentials were not provided."}

// 403 Forbidden
{"detail": "You do not have permission to perform this action."}

// 404 Not Found
{"detail": "Not found."}

// 409 Conflict (Idempotency)
{
  "detail": "Idempotency key reused with a different request payload",
  "id": 123
}

// 500 Server Error
{"detail": "Internal server error"}
```

---

## 7. Pagination Format (DRF PageNumberPagination)

```json
{
  "count": 150,
  "next": "http://host/api/products/?page=2",
  "previous": null,
  "results": [...]
}
```
**Default page_size**: 20 (configurable via `?page_size=`)

---

## 8. Quick Integration Checklist

### Shop Owner App
- [x] Login → tokens → secure storage
- [x] Register owner + shop
- [x] GET/PATCH `/shops/my_shop/`
- [x] GET `/shops/dashboard/`
- [x] Products CRUD
- [x] Stock adjustments
- [x] Billing with idempotency key
- [x] Offers CRUD
- [x] Announcements CRUD
- [x] Workers CRUD
- [ ] **Notifications** (add calls)

### Customer App
- [x] Register customer
- [x] Login
- [x] Shop list/detail (public)
- [x] Product list/detail (public)
- [x] Offers/Announcements (public)
- [x] Search products
- [ ] **Auth flow** (login screen, token refresh)

---

## 9. Base URL Configuration

| Environment | Owner App | Customer App |
|-------------|-----------|--------------|
| Android Emulator | `http://10.0.2.2:8000/api` | `http://10.0.2.2:8000/api` |
| iOS Simulator | `http://localhost:8000/api` | `http://localhost:8000/api` |
| Physical Device (LAN) | `http://<LAN_IP>:8000/api` | `http://<LAN_IP>:8000/api` |
| Production | `https://api.shopgenie.com/api` | `https://api.shopgenie.com/api` |

---

## 10. Backend Running Commands

```bash
# Development (all interfaces)
cd R:\shopgenie backend\shopgenie_unified
python manage.py runserver 0.0.0.0:8000

# Run tests (SQLite for speed)
$env:DB_ENGINE="django.db.backends.sqlite3"; $env:DB_NAME="test.db"
python manage.py test --keepdb

# System check
python manage.py check
```

---

**This document is the single source of truth for API integration.** Update it when endpoints change.