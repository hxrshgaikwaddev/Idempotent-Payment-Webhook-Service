"""Standard JSON error response helper used across the API."""

from typing import Any

from flask import Response, jsonify


def error_response(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> tuple[Response, int]:
    """Build a consistent JSON error response tuple for Flask routes.

    Format:
        {"error": {"code": "...", "message": "...", "details": {...}}}
    """
    payload = {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else {},
        }
    }
    return jsonify(payload), status_code
