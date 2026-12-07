# ShopGenie System Diagrams

```mermaid
erDiagram
    Shop {
        int id PK
        int owner_id FK
        string name
        string status
        string category
        decimal rating
    }
    CustomUser {
        int id PK
        int assigned_shop_id FK
        string email
        string username
        string role
        boolean is_worker_active
    }
    Profile {
        uuid supabase_user_id PK
        int user_id FK
        string full_name
        string phone_number
    }
    Notification {
        int id PK
        int recipient_id FK
        string title
        string notification_type
        boolean is_read
    }
    AuthCodeChallenge {
        int id PK
        int user_id FK
        string purpose
        datetime expires_at
        datetime used_at
    }
    Offer {
        int id PK
        int shop_id FK
        int applicable_product_id FK
        string title
        decimal discount_value
        boolean is_active
    }
    Announcement {
        int id PK
        int shop_id FK
        int created_by_id FK
        string title
        string status
        string content
    }
    Product {
        int id PK
        int shop_id FK
        string name
        decimal selling_price
        decimal stock_quantity
        string status
    }
    ProductImage {
        int id PK
        int product_id FK
        string kind
        string image
        int order
    }
    Invoice {
        int id PK
        int shop_id FK
        int created_by_id FK
        decimal total_amount
        string status
        string idempotency_key
    }
    InvoiceItem {
        int id PK
        int invoice_id FK
        int product_id FK
        string product_name
        decimal quantity
        decimal line_total
    }
    StockAdjustment {
        int id PK
        int product_id FK
        int actor_id FK
        decimal delta
        string reason
        string note
    }
    AuditLog {
        int id PK
        string actor_email
        string event_type
        string action
        string target_model
        datetime timestamp
    }
    AppSettings {
        int id PK
        string app_key
        boolean maintenance_mode
        string min_supported_version
        string updated_by
    }

    CustomUser ||--o| Shop : "owns"
    Shop o|--o{ CustomUser : "assigns workers"
    CustomUser o|--o| Profile : "has profile"
    CustomUser ||--o{ Notification : "receives"
    CustomUser ||--o{ AuthCodeChallenge : "has challenge"
    Shop ||--o{ Offer : "creates"
    Offer }o--o| Product : "targets"
    Shop ||--o{ Announcement : "publishes"
    CustomUser o|--o{ Announcement : "creates"
    Shop ||--o{ Product : "catalogs"
    Product ||--o{ ProductImage : "has images"
    Shop ||--o{ Invoice : "bills"
    CustomUser o|--o{ Invoice : "creates"
    Invoice ||--o{ InvoiceItem : "contains"
    Product o|--o{ InvoiceItem : "sold as"
    Product ||--o{ StockAdjustment : "adjusted by"
    CustomUser o|--o{ StockAdjustment : "performed by"
```

```mermaid
flowchart TD
    Owner["Shop Owner App"]
    Customer["Customer App"]
    Admin["Admin Web"]
    Backend["Django Backend - port 8000"]
    AI["AI Scanning Service - port 8001<br/>YOLO + OpenCLIP + FAISS + PaddleOCR"]
    Database["Database"]

    Owner -->|"POST /api/auth/register/owner/"| Backend
    Owner -->|"GET/PATCH /api/shops/my_shop/"| Backend
    Owner -->|"POST /api/shops/my_shop/resubmit/"| Backend
    Owner -->|"POST /api/products/ and /api/products/{id}/images/"| Backend
    Customer -->|"GET /api/shops/ and /api/products/"| Backend
    Customer -->|"POST /api/products/scan/"| Backend
    Admin -->|"POST /api/admin/shops/{id}/approve/"| Backend
    Admin -->|"POST /api/admin/shops/{id}/reject/"| Backend
    Admin -->|"POST /api/admin/shops/{id}/suspend/"| Backend
    Admin -->|"GET /api/admin/dashboard/"| Backend

    Backend -->|"POST /enroll/{id}"| AI
    Backend -->|"DELETE /index/{id}"| AI
    Backend -->|"POST /scan"| AI
    AI -->|"scan and enrollment results"| Backend
    Backend -->|"ORM read and write"| Database
    Database -->|"query results"| Backend
```

```mermaid
stateDiagram-v2
    [*] --> PENDING : create

    PENDING --> PUBLISHED : approve
    PENDING --> SUSPENDED : reject
    PENDING --> SUSPENDED : suspend

    PUBLISHED --> SUSPENDED : suspend
    PUBLISHED --> DRAFT : unpublish

    SUSPENDED --> PENDING : resubmit

    DRAFT --> PUBLISHED : publish
    DRAFT --> SUSPENDED : suspend
```
