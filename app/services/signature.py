"""HMAC-SHA256 webhook signature verification for Razorpay."""

import hashlib
import hmac


def verify_signature(raw_body: bytes, signature: str | None, secret: str | None) -> bool:
    """Verify Razorpay's X-Razorpay-Signature header against the raw request body.

    Args:
        raw_body: Exact raw request bytes received from Flask (request.get_data()).
        signature: Hex HMAC-SHA256 signature from the X-Razorpay-Signature header.
        secret: The shared WEBHOOK_SECRET configured in .env.

    Returns:
        True if the signature matches; False if missing, empty, or invalid.
    """
    if not signature or not secret:
        return False

    # Compute the expected lowercase hex HMAC-SHA256 digest of the raw bytes
    expected_signature = hmac.new(
        key=secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    # compare_digest prevents timing attacks when comparing two signature strings
    return hmac.compare_digest(expected_signature, signature)
