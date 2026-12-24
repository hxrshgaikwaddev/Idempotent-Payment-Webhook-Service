"""Automated pytest tests for POST /webhooks/razorpay."""

import hashlib
import hmac
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from dotenv import load_dotenv
from sqlalchemy import delete, func, select

import app.routes.webhooks as webhooks_module
from app import create_app
from app.extensions import db
from app.models import Payment, User, WebhookEvent

load_dotenv()

TEST_WEBHOOK_SECRET = "pytest-webhook-secret-key"


def _sign(raw_body: bytes, secret: str = TEST_WEBHOOK_SECRET) -> str:
    """Compute hex HMAC-SHA256 signature for raw_body."""
    return hmac.new(
        key=secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()


def _make_payment_bytes(
    event_type: str = "payment.authorized",
    payment_id: str = "pay_123",
    amount: int = 50000,
    shop_id: str | None = "shop_01",
    pretty: bool = False,
) -> bytes:
    """Build a Razorpay-style payment payload as raw UTF-8 bytes."""
    notes = {"shop_id": shop_id} if shop_id is not None else {}
    payload = {
        "event": event_type,
        "payload": {
            "payment": {
                "entity": {
                    "id": payment_id,
                    "amount": amount,
                    "currency": "INR",
                    "notes": notes,
                }
            }
        },
    }
    if pretty:
        return json.dumps(payload, indent=2).encode("utf-8")
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


@pytest.fixture()
def webhook_app():
    """Create a Flask app connected to TEST_DATABASE_URL and clean tables per test."""
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL is not set; skipping PostgreSQL webhook tests.")

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": test_db_url,
            "JWT_SECRET_KEY": "pytest-only-placeholder-key",
            "WEBHOOK_SECRET": TEST_WEBHOOK_SECRET,
        }
    )

    with app.app_context():
        db.create_all()
        for model in (WebhookEvent, Payment, User):
            db.session.execute(delete(model))
        db.session.commit()

    yield app

    with app.app_context():
        db.session.rollback()
        for model in (WebhookEvent, Payment, User):
            db.session.execute(delete(model))
        db.session.commit()


def test_valid_signature_creates_ledger_and_payment(webhook_app):
    """Valid webhook returns 200 and stores one ledger row and one payment."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes("payment.authorized", "pay_valid_1", 75000)
    resp = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw_body),
            "X-Razorpay-Event-Id": "evt_valid_1",
        },
    )

    assert resp.status_code == 200
    assert resp.get_json() == {"status": "processed"}

    with webhook_app.app_context():
        events = db.session.scalars(select(WebhookEvent)).all()
        payments = db.session.scalars(select(Payment)).all()
        assert len(events) == 1
        assert events[0].outcome == "processed"
        assert len(payments) == 1
        assert payments[0].gateway_payment_id == "pay_valid_1"
        assert payments[0].status == "authorized"
        assert payments[0].amount == 75000


def test_invalid_and_missing_signature_return_401_and_store_nothing(webhook_app):
    """Invalid or missing signature must return 401 and leave DB empty."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes()

    resp_bad = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": "0" * 64,
            "X-Razorpay-Event-Id": "evt_bad_sig",
        },
    )
    assert resp_bad.status_code == 401

    resp_missing = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Event-Id": "evt_missing_sig",
        },
    )
    assert resp_missing.status_code == 401

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 0


def test_same_request_twice_is_idempotent(webhook_app):
    """Sending the exact same webhook twice keeps one ledger row and unchanged payment."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes("payment.captured", "pay_twice_1", 40000)
    headers = {
        "Content-Type": "application/json",
        "X-Razorpay-Signature": _sign(raw_body),
        "X-Razorpay-Event-Id": "evt_twice_1",
    }

    r1 = client.post("/webhooks/razorpay", data=raw_body, headers=headers)
    r2 = client.post("/webhooks/razorpay", data=raw_body, headers=headers)

    assert r1.status_code == 200
    assert r1.get_json() == {"status": "processed"}
    assert r2.status_code == 200
    assert r2.get_json() == {"status": "duplicate"}

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 1


def test_same_body_different_event_id_caught_by_body_hash(webhook_app):
    """A replay with the same body and a new event ID still stores only one ledger row."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes("payment.authorized", "pay_replay_1")
    sig = _sign(raw_body)

    r1 = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": sig,
            "X-Razorpay-Event-Id": "evt_replay_a",
        },
    )
    r2 = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": sig,
            "X-Razorpay-Event-Id": "evt_replay_b",
        },
    )

    assert r1.status_code == 200
    assert r1.get_json() == {"status": "processed"}
    assert r2.status_code == 200
    assert r2.get_json() == {"status": "duplicate"}

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 1


def test_signature_uses_exact_raw_bytes(webhook_app):
    """Signature computed on differently formatted JSON (extra spaces) must fail with 401."""
    client = webhook_app.test_client()
    compact_body = _make_payment_bytes("payment.authorized", "pay_raw_1", pretty=False)
    pretty_body = _make_payment_bytes("payment.authorized", "pay_raw_1", pretty=True)

    # Sign the pretty-printed copy, but send the compact bytes
    wrong_format_sig = _sign(pretty_body)
    resp = client.post(
        "/webhooks/razorpay",
        data=compact_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": wrong_format_sig,
            "X-Razorpay-Event-Id": "evt_raw_1",
        },
    )

    assert resp.status_code == 401


def test_missing_event_id_and_invalid_json_return_400(webhook_app):
    """Missing X-Razorpay-Event-Id or invalid JSON returns 400."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes()

    resp_no_id = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw_body),
        },
    )
    assert resp_no_id.status_code == 400

    bad_json = b"{invalid-json"
    resp_bad_json = client.post(
        "/webhooks/razorpay",
        data=bad_json,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(bad_json),
            "X-Razorpay-Event-Id": "evt_bad_json_1",
        },
    )
    assert resp_bad_json.status_code == 400


def test_unsupported_event_type_saved_in_ledger_only(webhook_app):
    """Unsupported event returns 200, writes ignored_unsupported ledger row, no payment."""
    client = webhook_app.test_client()
    raw_body = json.dumps(
        {"event": "order.paid", "payload": {"order": {"entity": {"id": "ord_1"}}}}
    ).encode("utf-8")

    resp = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw_body),
            "X-Razorpay-Event-Id": "evt_unsup_1",
        },
    )

    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ignored"}

    with webhook_app.app_context():
        events = db.session.scalars(select(WebhookEvent)).all()
        assert len(events) == 1
        assert events[0].outcome == "ignored_unsupported"
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 0


def test_failure_rolls_back_and_retry_succeeds(webhook_app, monkeypatch):
    """An error after ledger insert rolls back everything so a retry succeeds."""
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes("payment.captured", "pay_retry_1", 90000)
    headers = {
        "Content-Type": "application/json",
        "X-Razorpay-Signature": _sign(raw_body),
        "X-Razorpay-Event-Id": "evt_retry_1",
    }

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated DB failure after ledger insert")

    # 1. Force an error after ledger insert
    monkeypatch.setattr(webhooks_module, "upsert_payment", boom)
    resp_fail = client.post("/webhooks/razorpay", data=raw_body, headers=headers)
    assert resp_fail.status_code == 500

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 0

    # 2. Restore normal function and retry the exact same event
    monkeypatch.undo()
    resp_retry = client.post("/webhooks/razorpay", data=raw_body, headers=headers)
    assert resp_retry.status_code == 200
    assert resp_retry.get_json() == {"status": "processed"}

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 1


def test_concurrent_duplicate_deliveries_process_only_once(webhook_app):
    """5 concurrent requests for the same event result in 1 ledger row and 1 payment."""
    raw_body = _make_payment_bytes("payment.captured", "pay_conc_1", 12000)
    headers = {
        "Content-Type": "application/json",
        "X-Razorpay-Signature": _sign(raw_body),
        "X-Razorpay-Event-Id": "evt_conc_1",
    }
    barrier = threading.Barrier(5)

    def send_one():
        client = webhook_app.test_client()
        barrier.wait(timeout=5)
        return client.post("/webhooks/razorpay", data=raw_body, headers=headers)

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(lambda _: send_one(), range(5)))

    assert all(r.status_code == 200 for r in responses)
    statuses = [r.get_json()["status"] for r in responses]
    assert statuses.count("processed") == 1
    assert statuses.count("duplicate") == 4

    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 1


def test_missing_webhook_secret_fails_closed_with_500(webhook_app):
    """If WEBHOOK_SECRET is missing, reject with 500 and store nothing."""
    webhook_app.config["WEBHOOK_SECRET"] = None
    client = webhook_app.test_client()
    raw_body = _make_payment_bytes()

    resp = client.post(
        "/webhooks/razorpay",
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw_body),
            "X-Razorpay-Event-Id": "evt_no_secret_1",
        },
    )

    assert resp.status_code == 500
    with webhook_app.app_context():
        assert db.session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
        assert db.session.scalar(select(func.count()).select_from(Payment)) == 0
