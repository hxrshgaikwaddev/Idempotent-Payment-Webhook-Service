"""Payment SQLAlchemy model storing the latest state of each payment."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import PAYMENT_STATUSES
from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin

_ALLOWED_STATUSES_SQL = ", ".join(repr(status) for status in PAYMENT_STATUSES)


class Payment(TimestampMixin, SoftDeleteMixin, db.Model):
    """Represents a payment from Razorpay for a small shop owner."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whole-table unique constraint: soft-deleted payments still block duplicates
    gateway_payment_id: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False
    )
    shop_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    # Money is always stored as an integer in the smallest currency unit (paise)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(10), nullable=False, default="INR", server_default="INR"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # Enforce that status is always one of the allowed lifecycle values
        CheckConstraint(
            f"status IN ({_ALLOWED_STATUSES_SQL})",
            name="valid_status",
        ),
        # Index created_at (from TimestampMixin) for date-range/sorting queries
        Index("ix_payments_created_at", "created_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<Payment id={self.id} gateway_payment_id={self.gateway_payment_id!r} "
            f"status={self.status!r}>"
        )
