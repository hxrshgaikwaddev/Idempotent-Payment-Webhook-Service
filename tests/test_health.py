"""Tests for the /health endpoint."""

from app import create_app


def test_health_check_returns_ok():
    """GET /health should return 200 OK with {"status": "ok"}."""
    # Use an in-memory test config so this test runs without a real database or .env
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "JWT_SECRET_KEY": "pytest-only-placeholder-key",
        }
    )

    client = app.test_client()
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
