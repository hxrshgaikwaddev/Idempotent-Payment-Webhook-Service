# Idempotent Payment Webhook Service

A Flask + PostgreSQL backend service for a micro-lending startup serving small shop owners. It receives Razorpay payment webhooks, verifies HMAC-SHA256 signatures, and processes each event exactly once—even with retries and out-of-order delivery—while keeping soft-deleted audit records for 7 years.

See [docs/design.md](docs/design.md) for the database schema, state machine, and API design.

---

## Project Structure

```text
app/
  __init__.py        # Flask application factory and /health route
  config.py          # Loads settings and secrets from .env
  extensions.py      # SQLAlchemy, Migrate, JWT, and flask-smorest instances
  models/            # Database models (placeholder files for now)
  routes/            # API route blueprints (to be added next)
docs/
  design.md          # Full schema, rules, endpoints, and ER diagram
tests/
  test_health.py     # Pytest test for GET /health
.env.example         # Template for environment variables
requirements.txt     # Python dependencies
```

---

## Local Setup

### 1. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create the PostgreSQL database

Make sure PostgreSQL is installed and running, then create a database named `payment_webhooks` (for example, using `psql` or pgAdmin):

```sql
CREATE DATABASE payment_webhooks;
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and fill in your local PostgreSQL credentials and secrets:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

Update `DATABASE_URL`, `JWT_SECRET_KEY`, and `WEBHOOK_SECRET` inside `.env`.

### 5. Run the Flask app

```bash
flask --app app run --debug
```

Then visit `http://127.0.0.1:5000/health` — you should see:

```json
{"status": "ok"}
```

### 6. Run the tests

```bash
pytest
```
