# System Design — Idempotent Payment Webhook Service

This document explains how the database, API endpoints, and webhook processing rules are designed for our micro-lending payment service.

---

## 1. Database Schema

Because financial and lending records must be kept for **7 years**, we never permanently delete rows (`DELETE FROM ...`). Instead, every table uses a `deleted_at` timestamp column for **soft deletes**:
- `deleted_at IS NULL` → active record
- `deleted_at IS NOT NULL` → soft-deleted record (can be restored by setting `deleted_at` back to `NULL`)

### `users`
Stores API users (e.g., internal staff or services) who log in with JWT to view payments and events.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` (or `INTEGER` PK) | `PRIMARY KEY` | Unique user identifier |
| `email` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` | Login email |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Hashed password (never plain text) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | Creation time (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | Last update time (UTC) |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Soft-delete timestamp |

### `payments`
Stores the latest state of each payment from Razorpay.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` (or `INTEGER` PK) | `PRIMARY KEY` | Internal payment ID |
| `gateway_payment_id` | `VARCHAR(128)` | `NOT NULL`, `UNIQUE` | Razorpay payment ID (e.g., `pay_...`) |
| `shop_id` | `VARCHAR(128)` | `NOT NULL` | Identifier for the small shop owner |
| `amount` | `BIGINT` | `NOT NULL` | Stored in **paise** (smallest currency unit, integer) |
| `currency` | `VARCHAR(10)` | `NOT NULL`, `DEFAULT 'INR'` | ISO currency code |
| `status` | `VARCHAR(32)` | `NOT NULL` | One of: `created`, `failed`, `authorized`, `captured`, `refunded` |
| `last_event_at` | `TIMESTAMPTZ` | `NULL` | Timestamp of the latest event applied to this payment |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | Creation time (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | Last update time (UTC) |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Soft-delete timestamp |

### `webhook_events` (Idempotency Ledger)
Records every webhook received from Razorpay so we can guarantee **exactly-once** processing even if Razorpay retries or sends events out of order.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` (or `INTEGER` PK) | `PRIMARY KEY` | Internal event ID |
| `gateway_event_id` | `VARCHAR(128)` | `NOT NULL`, `UNIQUE` | Event ID from Razorpay header (e.g., `X-Razorpay-Event-Id`) |
| `body_hash` | `CHAR(64)` | `NOT NULL`, `UNIQUE` | SHA-256 hex digest of the raw request body |
| `event_type` | `VARCHAR(128)` | `NOT NULL` | e.g., `payment.authorized`, `payment.captured` |
| `gateway_payment_id` | `VARCHAR(128)` | `NULL` | Razorpay payment ID extracted from payload |
| `payload` | `JSONB` | `NOT NULL` | Full raw JSON payload from Razorpay |
| `received_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | When our server received the webhook |
| `processed_at` | `TIMESTAMPTZ` | `NULL` | When processing finished |
| `outcome` | `VARCHAR(32)` | `NOT NULL` | e.g., `processed`, `ignored_stale`, `duplicate`, `failed` |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Soft-delete timestamp |

---

## 2. Indexes

To keep common queries fast (filtering by shop, status, or recent events):

- **`payments`**:
  - `idx_payments_status` on `(status)`
  - `idx_payments_created_at` on `(created_at)`
  - `idx_payments_shop_id` on `(shop_id)`
- **`webhook_events`**:
  - `idx_webhook_events_gateway_payment_id` on `(gateway_payment_id)`
  - `idx_webhook_events_received_at` on `(received_at)`

---

## 3. Whole-Table Uniqueness Rule (Soft Deletes)

All `UNIQUE` constraints (`users.email`, `payments.gateway_payment_id`, `webhook_events.gateway_event_id`, `webhook_events.body_hash`) apply to the **entire table**, **not** just active rows (`WHERE deleted_at IS NULL`).

**Why?**
- A soft-deleted record still counts as an existing record for 7-year audit compliance.
- If a payment or webhook event was soft-deleted, a duplicate delivery or re-insert with the same ID/hash must still be blocked instead of creating a conflicting second row.

---

## 4. Planned API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/token` | Public (email + password) | Verify user credentials and return a JWT access token |
| `POST` | `/webhooks/razorpay` | HMAC-SHA256 signature | Receive and process Razorpay webhook events idempotently |
| `GET` | `/payments` | JWT required | List active payments (paginated) |
| `GET` | `/payments/{id}` | JWT required | Get a single active payment by ID |
| `GET` | `/events` | JWT required | List webhook ledger events (paginated) |
| `DELETE` | `/payments/{id}` | JWT required | Soft-delete a payment (sets `deleted_at`) |
| `POST` | `/payments/{id}/restore` | JWT required | Restore a soft-deleted payment (clears `deleted_at`) |
| `GET` | `/health` | Public | Simple health check returning `{"status": "ok"}` |

---

## 5. Payment Status Order (Forward-Only State Machine)

Webhooks can arrive **out of order** (for example, `captured` arrives before `authorized`).

The allowed status progression is strictly forward:

```
created < failed < authorized < captured < refunded
```

**Rules:**
1. A payment's `status` may **only move forward** according to the order above (e.g., `authorized` -> `captured` is allowed, `captured` -> `authorized` is ignored).
2. Even if an event is older/out-of-order and does **not** change the payment's `status`, **every valid event is still saved in `webhook_events`** for a complete audit trail.

---

## 6. Webhook Processing Rule (Future `/webhooks/razorpay`)

When a Razorpay webhook arrives:

1. **Verify HMAC-SHA256 on the raw request body** using `WEBHOOK_SECRET`. If missing or invalid, reject immediately (`401`/`400`) without touching the database.
2. **Idempotency keys (`gateway_event_id` AND `body_hash`)**:
   - The ledger checks **both** `gateway_event_id` and `body_hash` because the event ID header (`X-Razorpay-Event-Id`) is **not** covered by Razorpay's HMAC signature—only the raw body is signed.
   - Using both prevents spoofing via a fake event ID header and catches identical re-deliveries.
3. **Single database transaction**:
   - Insert the row into `webhook_events` and create/update the row in `payments` inside **one** atomic database transaction.
4. **Duplicate handling**:
   - If a duplicate (`gateway_event_id` or `body_hash` already exists) is detected, treat it as a success: **return `200 OK` and change nothing** so the gateway stops retrying.
5. **Failure handling**:
   - If any unexpected error occurs during processing, **roll back the transaction and return `500`** so Razorpay knows to retry later.

---

## 7. Standard Error Response Format

All API errors return a consistent JSON structure:

```json
{
  "error": {
    "code": "ERROR_CODE_HERE",
    "message": "Human-readable explanation of what went wrong.",
    "details": {}
  }
}
```

---

## 8. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    USERS {
        uuid id PK
        varchar email UK
        varchar password_hash
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at
    }

    PAYMENTS {
        uuid id PK
        varchar gateway_payment_id UK
        varchar shop_id
        bigint amount
        varchar currency
        varchar status
        timestamptz last_event_at
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at
    }

    WEBHOOK_EVENTS {
        uuid id PK
        varchar gateway_event_id UK
        char body_hash UK
        varchar event_type
        varchar gateway_payment_id FK
        jsonb payload
        timestamptz received_at
        timestamptz processed_at
        varchar outcome
        timestamptz deleted_at
    }

    PAYMENTS ||--o{ WEBHOOK_EVENTS : "referenced by gateway_payment_id"
```
