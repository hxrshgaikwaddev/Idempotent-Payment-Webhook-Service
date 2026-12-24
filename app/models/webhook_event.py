"""WebhookEvent SQLAlchemy model acting as the idempotency ledger."""

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin


class WebhookEvent(TimestampMixin, SoftDeleteMixin, db.Model):
    """Stores every received webhook so duplicate deliveries are safely ignored."""

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whole-table unique constraints on both gateway_event_id and body_hash
    gateway_event_id: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False
    )
    # SHA-256 hex digest of the raw request body (64 hex characters)
    body_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    gateway_payment_id: Mapped[str] = mapped_column(
        String(128), nullable=False, index=True
    )
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Planned values: "processed", "ignored_stale"
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<WebhookEvent id={self.id} gateway_event_id={self.gateway_event_id!r} "
            f"outcome={self.outcome!r}>"
        )
