"""Tests for database models, uniqueness constraints, soft deletes, and status rules."""

import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.constants import can_move_forward
from app.extensions import db
from app.models import Payment, User, WebhookEvent

# Load .env so TEST_DATABASE_URL is available when running pytest
load_dotenv()


@pytest.fixture()
def db_session():
    """Provide a clean PostgreSQL test database session for each test."""
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL is not set; skipping PostgreSQL model tests.")

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": test_db_url,
            "JWT_SECRET_KEY": "pytest-only-placeholder-key",
        }
    )

    with app.app_context():
        db.create_all()
        yield db.session
        db.session.rollback()
        # Clean all tables after each test so tests never interfere with each other
        for model in (WebhookEvent, Payment, User):
            db.session.execute(delete(model))
        db.session.commit()


def test_duplicate_gateway_event_id_raises_integrity_error(db_session):
    """Two webhook_events with the same gateway_event_id must fail."""
    event1 = WebhookEvent(
        gateway_event_id="evt_001",
        body_hash="a" * 64,
        event_type="payment.captured",
        gateway_payment_id="pay_001",
        payload={"event": "payment.captured"},
    )
    event2 = WebhookEvent(
        gateway_event_id="evt_001",
        body_hash="b" * 64,
        event_type="payment.captured",
        gateway_payment_id="pay_001",
        payload={"event": "payment.captured"},
    )

    db_session.add(event1)
    db_session.commit()

    db_session.add(event2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_body_hash_raises_integrity_error(db_session):
    """Two webhook_events with the same body_hash must fail."""
    event1 = WebhookEvent(
        gateway_event_id="evt_101",
        body_hash="c" * 64,
        event_type="payment.authorized",
        gateway_payment_id="pay_101",
        payload={"event": "payment.authorized"},
    )
    event2 = WebhookEvent(
        gateway_event_id="evt_102",
        body_hash="c" * 64,
        event_type="payment.authorized",
        gateway_payment_id="pay_101",
        payload={"event": "payment.authorized"},
    )

    db_session.add(event1)
    db_session.commit()

    db_session.add(event2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_gateway_payment_id_raises_integrity_error(db_session):
    """Two payments with the same gateway_payment_id must fail."""
    payment1 = Payment(
        gateway_payment_id="pay_dup_001",
        shop_id="shop_1",
        amount=50000,
        status="created",
    )
    payment2 = Payment(
        gateway_payment_id="pay_dup_001",
        shop_id="shop_2",
        amount=50000,
        status="created",
    )

    db_session.add(payment1)
    db_session.commit()

    db_session.add(payment2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_soft_deleted_payment_still_blocks_duplicate(db_session):
    """A soft-deleted payment must still block a new payment with the same ID."""
    payment = Payment(
        gateway_payment_id="pay_soft_001",
        shop_id="shop_1",
        amount=10000,
        status="captured",
    )
    payment.soft_delete()
    db_session.add(payment)
    db_session.commit()

    duplicate = Payment(
        gateway_payment_id="pay_soft_001",
        shop_id="shop_1",
        amount=10000,
        status="captured",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_soft_delete_and_restore_helpers(db_session):
    """soft_delete() sets deleted_at and restore() clears it."""
    payment = Payment(
        gateway_payment_id="pay_restore_001",
        shop_id="shop_1",
        amount=25000,
        status="authorized",
    )
    assert payment.deleted_at is None

    payment.soft_delete()
    assert payment.deleted_at is not None

    payment.restore()
    assert payment.deleted_at is None


def test_can_move_forward_status_order():
    """Status may only move forward: created -> captured is True, captured -> authorized is False."""
    assert can_move_forward("created", "captured") is True
    assert can_move_forward("captured", "authorized") is False
