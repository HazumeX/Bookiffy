# Bookiffy v2.0 — System Architecture & Diagrams

Bookiffy v2.0 is a ground-up, production-hardened recreation of the **Bookiffy** multi-service booking platform using all original visual assets (16 photos, 4 categories, 16 services) and faithful cyan/teal (`#00bcd4` / `#00838f`) mobile-first & desktop admin styling — while fixing every booking ownership, security, data-integrity, and missing admin feature issue.

---

## 1. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Interfaces"]
        Mobile["Customer Mobile Web App (414px Shell)"]
        AdminUI["Staff / Superuser Admin Portal (Desktop)"]
    end

    subgraph DjangoApp["Django 6.1 Application (Bookiffy v2)"]
        Auth["Role-Based Auth & Ownership Guard"]
        CustomerViews["Customer Views (Catalog, Booking, Checkout, Private Ledger, Lookup, Support)"]
        AdminViews["Admin Portal Views (Overview, Bookings, Services CRUD, Support Inbox, Reviews, Tracker, Staff)"]
        BizLogic["Service Layer (Pricing Engine, Interval Overlap Check, Auto-Complete, Email Notifications)"]
    end

    subgraph Storage["Persistence & Assets"]
        DB[("SQLite / RDBMS: User, ServiceCategory, ServiceItem, Booking, SupportTicket")]
        Static["Static Assets (16 Original Service Photos)"]
        Mail["Email Backend (Console / SMTP)"]
    end

    Mobile --> Auth
    AdminUI --> Auth
    Auth --> CustomerViews
    Auth --> AdminViews
    CustomerViews --> BizLogic
    AdminViews --> BizLogic
    BizLogic --> DB
    CustomerViews --> Static
    AdminViews --> Static
    BizLogic --> Mail
```

---

## 2. Database Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    USER ||--o{ BOOKING : "owns (optional for guests)"
    USER ||--o{ SUPPORT_TICKET : "submits"
    SERVICE_CATEGORY ||--o{ SERVICE_ITEM : "groups"
    SERVICE_ITEM ||--o{ BOOKING : "reserved in"
    BOOKING ||--o{ SUPPORT_TICKET : "linked to"

    SERVICE_CATEGORY {
        int id PK
        string name UK
        string description
        int display_order
    }

    SERVICE_ITEM {
        int id PK
        int category_id FK
        string title
        string service_type "home_service | vehicle_rental | event_venue | equipment_rental"
        decimal price
        decimal driver_fee_per_hour
        string image_url
        int max_capacity
        int duration_minutes
        bool is_active
    }

    BOOKING {
        int id PK
        string booking_id UK "BK-XXXXXX"
        string access_pin "6-char secret guest PIN"
        int customer_id FK "nullable"
        int service_item_id FK
        date booking_date
        time booking_time
        date return_date
        time return_time
        int booked_units
        string driver_option
        text special_request
        bool is_extended
        int extension_hours
        decimal total_price
        string payment_method
        string payment_status "Unpaid | Paid | Refund Pending | Refunded"
        string status "Pending | Confirmed | Completed | Cancellation Requested | Cancelled | Declined"
        string asset_status "Scheduled | Active | Returned | Engine Locked | Alert"
        int rating
        bool is_review_visible
    }

    SUPPORT_TICKET {
        int id PK
        string ticket_ref UK "SUP-XXXXX"
        int customer_id FK
        int booking_id FK
        string sender_name
        string sender_contact
        string topic
        text message
        string status "Open | In Progress | Resolved"
        text staff_response
    }
```

---

## 3. Booking & Cancellation Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> Pending : Pay at Venue Checkout
    [*] --> Confirmed : E-Wallet / Bank Checkout (Paid) or Walk-in
    [*] --> Declined : Overlapping Slots Full

    Pending --> Confirmed : Admin Approves (POST)
    Pending --> Declined : Admin Declines with Reason (POST)
    Pending --> Cancellation_Requested : Owner Requests Cancel (POST)

    Confirmed --> Completed : Service End Time Passed (Auto) or Admin Completes
    Confirmed --> Confirmed : Admin Extends +1 Hr (POST)
    Confirmed --> Cancellation_Requested : Owner Requests Cancel (POST)

    Cancellation_Requested --> Cancelled : Admin Approves Cancel (Refunds if Paid)
    Cancellation_Requested --> Confirmed : Admin Keeps Booking

    Completed --> [*] : Owner Submits 1-5 Star Review
    Cancelled --> [*]
    Declined --> [*]
```

---

## 4. Private Booking Ownership & Anti-Tampering Security Flow

```mermaid
sequenceDiagram
    actor UserB as Another User (Bob)
    actor Owner as Booking Owner (Alice)
    participant View as Booking / Cancel / Ticket View
    participant Guard as booking.is_owned_by(user, session)
    participant DB as Database

    UserB->>View: GET /my-bookings/
    View->>DB: Filter Q(customer=Bob) | Q(booking_id in Bob's session)
    DB-->>UserB: Returns ONLY Bob's bookings (Alice's never shown)

    UserB->>View: POST /booking/BK-100101/cancel/
    View->>Guard: Check Bob vs Alice's booking
    Guard-->>View: False (Unauthorized)
    View-->>UserB: Blocked with error message (status unchanged)

    Owner->>View: POST /booking/BK-100101/cancel/ (with CSRF)
    View->>Guard: Check Alice vs Alice's booking
    Guard-->>View: True (Owner Verified)
    View->>DB: Set status='Cancellation Requested', payment='Refund Pending'
    View-->>Owner: Confirmation message + Email alert
```

---

## 5. Key Improvements Over Bookiffy v1

| Area | Original Bookiffy v1 Problem | Bookiffy v2 Solution |
|---|---|---|
| **Cancellation Privacy** | `/my-bookings/` showed everyone's bookings; anyone could copy a visible name to cancel or rate someone else's booking. | Strict per-user ownership (`Booking.customer` + private guest `access_pin` & session verification). Other users can never view, cancel, or rate your booking. |
| **Admin Security** | Public `/signup/` granted `is_staff=True` to anyone; `Approve`/`Complete`/`Delete` ran on `GET`. | `/signup/` creates non-staff customers only; staff created exclusively by Superusers; all mutations enforce `POST` + CSRF. |
| **Admin Portal Features** | Capped at 10 bookings, no search/filter, dead Export button, no Service CRUD, no Support Inbox, broken Rental Tracker. | Full 7-tab Admin Portal: Overview + Working CSV Export, Paginated/Searchable Bookings + Walk-in Creation, Services/Categories CRUD, Support Inbox, Review Moderation, Fixed Rental Tracker, and Superuser Staff Manager. |
| **Service Classification** | Keyword guessing caused Camping Tents & DSLR Cameras to ask for *"Self-Drive / With Driver"*. | Explicit `service_type` choices (`home_service`, `vehicle_rental`, `event_venue`, `equipment_rental`) + configurable `driver_fee_per_hour`. |
| **Booking Integrity** | Allowed past dates, ignored rental overlaps, dropped `special_request` & `return_date`, static fake QR SVG. | Validates future dates & overlapping intervals, persists every form field, and renders real scannable QR codes per ticket. |
