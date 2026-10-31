# AGENTS.md — Unified Django REST Backend (`shopgenie_unified`)

## 1. Purpose & Architecture
ShopGenie Unified Backend is the single authoritative Django REST Framework service for the entire ShopGenie ecosystem.
It owns:
- Customer & Shop Owner Authentication (`accounts.CustomUser`, SimpleJWT).
- Single-Shop Profile & Publication Lifecycle (`accounts.Shop`, `shops.urls`).
- Product Catalog, Pricing, and Masked Views (`products.Product`, `products.urls`).
- Inventory Adjustments (`inventory.StockAdjustment`, `inventory.urls`).
- Worker RBAC & Scoped Permissions (`workers.urls`).
- POS Invoicing with Atomic Stock Deduction & Idempotency (`billing.Invoice`, `billing.InvoiceItem`).
- Offers, Announcements, Notifications, and Dashboard metrics.

## 2. Folder Structure
```
shopgenie_unified/
├── accounts/    # CustomUser, Shop model, Auth serializers & viewsets
├── billing/     # Invoices, POS checkout, idempotency logic
├── inventory/   # StockAdjustment audit logs
├── products/    # Product catalog, MRP, cost/selling prices
├── shops/       # Public shop discovery & owner my_shop endpoints
├── workers/     # Worker management & RBAC enforcement
├── shopgenie/   # Settings, root URLs, WSGI/ASGI
└── manage.py
```

## 3. Commands to Run & Test
```powershell
# System checks
python manage.py check

# Run automated tests (fast isolated SQLite mode)
$env:DB_ENGINE="django.db.backends.sqlite3"
$env:DB_NAME="test_db.sqlite3"
python manage.py test -v 2

# Run against Supabase PostgreSQL
python manage.py test --keepdb -v 2

# Run local development server
.\run_lan.ps1

# If the configured PostgreSQL service is temporarily unreachable, use a
# separate local SQLite database for development
.\run_lan.ps1 -UseSqlite
```

## 4. Database Safety Rules
- **Never drop tables or delete migration history.**
- Never run destructive database commands or reset Supabase.
- Always validate model changes against existing migrations before applying.
- Use atomic transactions (`transaction.atomic()`) for multi-table operations (e.g. billing checkout, owner registration).
- Never commit credentials, `.env` secrets, or passwords to Git.
