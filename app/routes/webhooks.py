"""Razorpay webhook endpoint with HMAC verification and idempotent ledger."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.errors import error_response
from app.extensions import db
from app.models.payment import Payment
from app.models.webhook_event import WebhookEvent
from app.services.signature import verify_signature

webhooks_bp = Blueprint("webhooks", __name__, url_prefix="/webhooks")

# Map supported Razorpay event names to our internal payment status
_EVENT_TO_STATUS = {
    "payment.authorized": "authorized",
    "payment.captured": "captured",
    "payment.failed": "failed",
    "refund.processed": "refunded",
}


def _extract_event_details(
    event_type: str, payload_data: dict[str, Any]
) -> dict[str, Any] | None:
    """Extract payment fields for supported events, or return None if unsupported.

    Raises:
        ValueError: If a supported event is missing required fields.
    """
    if event_type not in _EVENT_TO_STATUS:
        return None

    new_status = _EVENT_TO_STATUS[event_type]

    if event_type == "refund.processed":
        refund_entity = payload_data.get("refund", {}).get("entity")
        if not isinstance(refund_entity, dict):
            raise ValueError("Missing payload.refund.entity")

        gateway_payment_id = refund_entity.get("payment_id")
        if not isinstance(gateway_payment_id, str) or not gateway_payment_id.strip():
            raise ValueError("Missing payload.refund.entity.payment_id")

        amount = refund_entity.get("amount", 0)
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise ValueError("Invalid payload.refund.entity.amount")

        currency = refund_entity.get("currency") or "INR"
        notes = refund_entity.get("notes")
        shop_id = (
            notes.get("shop_id")
            if isinstance(notes, dict) and isinstance(notes.get("shop_id"), str) and notes.get("shop_id").strip()
            else "unknown"
        )
        return {
            "gateway_payment_id": gateway_payment_id,
            "status": new_status,
            "amount": amount,
            "currency": currency,
            "shop_id": shop_id,
            "is_refund": True,
        }

    # payment.authorized, payment.captured, payment.failed
    payment_entity = payload_data.get("payment", {}).get("entity")
    if not isinstance(payment_entity, dict):
        raise ValueError("Missing payload.payment.entity")

    gateway_payment_id = payment_entity.get("id")
    if not isinstance(gateway_payment_id, str) or not gateway_payment_id.strip():
        raise ValueError("Missing payload.payment.entity.id")

    amount = payment_entity.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise ValueError("Missing or invalid payload.payment.entity.amount")

    currency = payment_entity.get("currency") or "INR"
    notes = payment_entity.get("notes")
    shop_id = (
        notes.get("shop_id")
        if isinstance(notes, dict) and isinstance(notes.get("shop_id"), str) and notes.get("shop_id").strip()
        else "unknown"
    )

    return {
        "gateway_payment_id": gateway_payment_id,
        "status": new_status,
        "amount": amount,
        "currency": currency,
        "shop_id": shop_id,
        "is_refund": False,
    }


def upsert_payment(details: dict[str, Any], event_time: datetime) -> None:
    """Create or update the payment row in one atomic PostgreSQL upsert.

    Kept as a single dedicated function so out-of-order status protection
    can be added cleanly in the next step without rewriting the endpoint.
    """
    stmt = pg_insert(Payment).values(
        gateway_payment_id=details["gateway_payment_id"],
        shop_id=details["shop_id"],
        amount=details["amount"],
        currency=details["currency"],
        status=details["status"],
        last_event_at=event_time,
    )

    # On conflict, update status and timestamps; never touch deleted_at.
    # For refunds, preserve existing shop_id/amount/currency if refund lacked them.
    update_fields: dict[str, Any] = {
        "status": stmt.excluded.status,
        "last_event_at": stmt.excluded.last_event_at,
        "updated_at": event_time,
    }
    if not details.get("is_refund"):
        update_fields["amount"] = stmt.excluded.amount
        update_fields["currency"] = stmt.excluded.currency
        update_fields["shop_id"] = stmt.excluded.shop_id

    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=["gateway_payment_id"],
        set_=update_fields,
    )
    db.session.execute(upsert_stmt)


@webhooks_bp.post("/razorpay")
def receive_razorpay_webhook():
    """Receive, verify, deduplicate, and process a Razorpay webhook event."""
    # 1. Read exact raw bytes BEFORE any JSON parsing (needed for HMAC verification)
    raw_body = request.get_data()

    # 2. Fail closed if WEBHOOK_SECRET is not configured
    webhook_secret = current_app.config.get("WEBHOOK_SECRET")
    if not webhook_secret:
        current_app.logger.error("WEBHOOK_SECRET is not configured; rejecting webhook.")
        return error_response(
            "WEBHOOK_SECRET_MISSING",
            "Webhook secret is not configured.",
            500,
        )

    # 3. Verify HMAC-SHA256 signature on the raw body
    signature = request.headers.get("X-Razorpay-Signature")
    if not verify_signature(raw_body, signature, webhook_secret):
        return error_response(
            "INVALID_SIGNATURE",
            "Missing or invalid webhook signature.",
            401,
        )

    # 4. Require X-Razorpay-Event-Id header
    event_id = request.headers.get("X-Razorpay-Event-Id")
    if not event_id or not event_id.strip():
        return error_response(
            "MISSING_EVENT_ID",
            "X-Razorpay-Event-Id header is required.",
            400,
        )

    # 5. Parse JSON only after signature and event ID checks pass
    try:
        body_json = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return error_response(
            "INVALID_JSON",
            "Request body must be valid JSON.",
            400,
        )

    if (
        not isinstance(body_json, dict)
        or not isinstance(body_json.get("event"), str)
        or not body_json["event"].strip()
        or not isinstance(body_json.get("payload"), dict)
    ):
        return error_response(
            "INVALID_PAYLOAD",
            "JSON must contain 'event' (string) and 'payload' (object).",
            400,
        )

    event_type = body_json["event"].strip()
    payload_data = body_json["payload"]

    try:
        payment_details = _extract_event_details(event_type, payload_data)
    except ValueError as exc:
        return error_response(
            "MISSING_REQUIRED_FIELDS",
            str(exc),
            400,
        )

    # 6. Compute SHA-256 hex digest of the exact raw bytes
    body_hash = hashlib.sha256(raw_body).hexdigest()
    now = datetime.now(timezone.utc)

    ledger_gateway_payment_id = (
        payment_details["gateway_payment_id"]
        if payment_details is not None
        else (
            payload_data.get("payment", {}).get("entity", {}).get("id")
            if isinstance(payload_data.get("payment"), dict)
            and isinstance(payload_data.get("payment", {}).get("entity"), dict)
            and isinstance(payload_data.get("payment", {}).get("entity", {}).get("id"), str)
            else ""
        )
    )

    # 7. Process ledger insert + payment upsert inside ONE atomic transaction
    try:
        insert_stmt = (
            pg_insert(WebhookEvent)
            .values(
                gateway_event_id=event_id.strip(),
                body_hash=body_hash,
                event_type=event_type,
                gateway_payment_id=ledger_gateway_payment_id,
                payload=body_json,
                received_at=now,
            )
            .on_conflict_do_nothing()
            .returning(WebhookEvent.id)
        )
        inserted_event_id = db.session.execute(insert_stmt).scalar_one_or_none()

        # Duplicate event_id OR duplicate body_hash -> do nothing and return 200
        if inserted_event_id is None:
            db.session.rollback()
            return jsonify({"status": "duplicate"}), 200

        # Unsupported event type: keep in ledger, do not touch payments
        if payment_details is None:
            db.session.execute(
                update(WebhookEvent)
                .where(WebhookEvent.id == inserted_event_id)
                .values(processed_at=now, outcome="ignored_unsupported")
            )
            db.session.commit()
            return jsonify({"status": "ignored"}), 200

        # Supported event: upsert payment and mark ledger row as processed
        upsert_payment(payment_details, now)
        db.session.execute(
            update(WebhookEvent)
            .where(WebhookEvent.id == inserted_event_id)
            .values(processed_at=now, outcome="processed")
        )
        db.session.commit()
        return jsonify({"status": "processed"}), 200

    except Exception:
        # 8. Roll back everything on failure (never log secret or full body)
        db.session.rollback()
        current_app.logger.exception(
            "Failed to process webhook event_id=%s event_type=%s",
            event_id.strip(),
            event_type,
        )
        return error_response(
            "WEBHOOK_PROCESSING_FAILED",
            "Internal error while processing webhook.",
            500,
        )
