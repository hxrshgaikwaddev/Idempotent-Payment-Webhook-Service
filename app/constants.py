"""Shared constants and pure helper functions for payment status rules."""

# Allowed payment statuses in strictly increasing order of lifecycle progression.
# A payment may only move forward in this list (never backward).
PAYMENT_STATUSES = [
    "created",
    "failed",
    "authorized",
    "captured",
    "refunded",
]

# Map each status name to its numeric rank so comparisons are fast and clear.
PAYMENT_STATUS_RANKS = {
    status: index for index, status in enumerate(PAYMENT_STATUSES)
}


def can_move_forward(old: str, new: str) -> bool:
    """Return True only if the new payment status has a higher rank than old.

    Raises:
        ValueError: If either status is not in PAYMENT_STATUSES.
    """
    if old not in PAYMENT_STATUS_RANKS:
        raise ValueError(f"Unknown current payment status: {old!r}")
    if new not in PAYMENT_STATUS_RANKS:
        raise ValueError(f"Unknown new payment status: {new!r}")

    return PAYMENT_STATUS_RANKS[new] > PAYMENT_STATUS_RANKS[old]
