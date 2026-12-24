"""Send signed test webhook scenarios to the local Flask server and print results."""

import hashlib
import hmac
import json
import os
import sys
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

WEBHOOK_URL = "http://localhost:5000/webhooks/razorpay"


def sign_payload(raw_body: bytes, secret: str) -> str:
    """Compute the hex HMAC-SHA256 signature of the exact raw bytes."""
    return hmac.new(
        key=secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()


def build_payment_payload(event_type: str, payment_id: str, amount: int = 50000) -> bytes:
    """Build a Razorpay-like payment event JSON payload as UTF-8 bytes."""
    body = {
        "event": event_type,
        "payload": {
            "payment": {
                "entity": {
                    "id": payment_id,
                    "amount": amount,
                    "currency": "INR",
                    "notes": {"shop_id": "shop_demo_01"},
                }
            }
        },
    }
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def main() -> None:
    secret = os.getenv("WEBHOOK_SECRET")
    if not secret:
        print("ERROR: WEBHOOK_SECRET is not set in .env")
        sys.exit(1)

    run_id = uuid.uuid4().hex[:8]
    payment_id = f"pay_test_{run_id}"
    evt_auth = f"evt_auth_{run_id}"
    evt_replay = f"evt_replay_{run_id}"
    evt_cap = f"evt_cap_{run_id}"
    evt_unsup = f"evt_unsup_{run_id}"
    evt_bad_json = f"evt_badjson_{run_id}"

    auth_bytes = build_payment_payload("payment.authorized", payment_id)
    auth_sig = sign_payload(auth_bytes, secret)

    cap_bytes = build_payment_payload("payment.captured", payment_id)
    cap_sig = sign_payload(cap_bytes, secret)

    unsup_bytes = json.dumps(
        {"event": "order.paid", "payload": {"order": {"entity": {"id": f"ord_{run_id}"}}}}
    ).encode("utf-8")
    unsup_sig = sign_payload(unsup_bytes, secret)

    bad_json_bytes = b"{not-valid-json"
    bad_json_sig = sign_payload(bad_json_bytes, secret)

    scenarios = [
        {
            "name": "1. New payment.authorized",
            "body": auth_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": auth_sig,
                "X-Razorpay-Event-Id": evt_auth,
            },
            "expected_code": 200,
            "expected_status": "processed",
        },
        {
            "name": "2. Exact same request again",
            "body": auth_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": auth_sig,
                "X-Razorpay-Event-Id": evt_auth,
            },
            "expected_code": 200,
            "expected_status": "duplicate",
        },
        {
            "name": "3. Same body, new event ID (replay)",
            "body": auth_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": auth_sig,
                "X-Razorpay-Event-Id": evt_replay,
            },
            "expected_code": 200,
            "expected_status": "duplicate",
        },
        {
            "name": "4. Valid payment.captured (same payment)",
            "body": cap_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": cap_sig,
                "X-Razorpay-Event-Id": evt_cap,
            },
            "expected_code": 200,
            "expected_status": "processed",
        },
        {
            "name": "5. Wrong signature",
            "body": auth_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": "0" * 64,
                "X-Razorpay-Event-Id": f"evt_wrongsig_{run_id}",
            },
            "expected_code": 401,
            "expected_status": None,
        },
        {
            "name": "6. Missing signature",
            "body": auth_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Event-Id": f"evt_nosig_{run_id}",
            },
            "expected_code": 401,
            "expected_status": None,
        },
        {
            "name": "7. Unsupported event type",
            "body": unsup_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": unsup_sig,
                "X-Razorpay-Event-Id": evt_unsup,
            },
            "expected_code": 200,
            "expected_status": "ignored",
        },
        {
            "name": "8. Valid signature, invalid JSON",
            "body": bad_json_bytes,
            "headers": {
                "Content-Type": "application/json",
                "X-Razorpay-Signature": bad_json_sig,
                "X-Razorpay-Event-Id": evt_bad_json,
            },
            "expected_code": 400,
            "expected_status": None,
        },
    ]

    print(f"{'Scenario':<40} | {'Expected':<8} | {'Actual':<8} | {'Result'}")
    print("-" * 74)

    all_passed = True
    for item in scenarios:
        resp = requests.post(
            WEBHOOK_URL,
            data=item["body"],
            headers=item["headers"],
            timeout=10,
        )
        actual_code = resp.status_code
        passed = actual_code == item["expected_code"]
        if item["expected_status"] is not None and passed:
            body_json = resp.json()
            passed = body_json.get("status") == item["expected_status"]

        result_text = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False

        print(
            f"{item['name']:<40} | {item['expected_code']:<8} | {actual_code:<8} | {result_text}"
        )

    if not all_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
