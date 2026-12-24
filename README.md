# Idempotent Payment Webhook Service

A Flask + PostgreSQL backend service for a micro-lending startup serving small shop owners. It receives Razorpay payment webhooks, verifies HMAC-SHA256 signatures, and processes each event exactly once—even with retries and out-of-order delivery—while keeping soft-deleted audit records for 7 years.

See [docs/design.md](docs/design.md) for the database schema, state machine, and API design.

---

## Project Structure

```text
app/
  __init__.py        # Flask application factory and /health route
  config.py          # Loads settings and secrets from .env
  constants.py       # Payment status order and forward-only helper
  extensions.py      # SQLAlchemy (with naming convention), Migrate, JWT, and flask-smorest
  models/            # SQLAlchemy 2.x models (base, user, payment, webhook_event)
  routes/            # API route blueprints (to be added in later days)
docs/
  design.md          # Full schema, rules, endpoints, and ER diagram
migrations/          # Alembic database migrations
scripts/
  check_schema.py    # Prints tables, columns, unique constraints, and indexes
tests/
  test_health.py     # Pytest test for GET /health
  test_models.py     # Pytest tests for models, constraints, soft deletes, and status rules
.env.example         # Template for environment variables
requirements.txt     # Python dependencies
```

---

## Local Setup (Windows PowerShell)

### 1. Create and activate a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, run this once and retry activation:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Create both PostgreSQL databases

Make sure PostgreSQL is running, then create the main database (`webhook_service`) and the separate test database (`webhook_service_test`) owned by your project user (for example `webhook_user`):

```sql
CREATE USER webhook_user WITH PASSWORD 'your_strong_password';
CREATE DATABASE webhook_service OWNER webhook_user;
CREATE DATABASE webhook_service_test OWNER webhook_user;
GRANT ALL PRIVILEGES ON DATABASE webhook_service TO webhook_user;
GRANT ALL PRIVILEGES ON DATABASE webhook_service_test TO webhook_user;
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and fill in your local PostgreSQL credentials and secrets:

```powershell
Copy-Item .env.example .env
```

Update `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET_KEY`, and `WEBHOOK_SECRET` inside `.env`.

### 5. Apply database migrations

```powershell
flask db upgrade
```

### 6. Verify the database schema

```powershell
python scripts/check_schema.py
```

### 7. Run the tests

```powershell
pytest -v
```

### 8. Run the Flask app

```powershell
flask --app app run --debug
```

Then visit `http://127.0.0.1:5000/health` — you should see `{"status": "ok"}`.

### 9. Send signed test webhooks (in a second PowerShell window)

With the Flask server running in one PowerShell window, open a second PowerShell window, activate `venv`, and run:

```powershell
.\venv\Scripts\Activate.ps1
python scripts/send_test_events.py
```
