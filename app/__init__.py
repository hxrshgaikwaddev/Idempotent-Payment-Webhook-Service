"""Flask application factory and core app setup."""

from flask import Flask, jsonify

from app.config import Config
from app.extensions import api, db, jwt, migrate


def create_app(test_config=None):
    """Create and configure a Flask application instance.

    Args:
        test_config: Optional dict of config overrides (used by pytest).
    """
    app = Flask(__name__)

    # Load default configuration from Config (which reads .env)
    app.config.from_object(Config)

    # Override configuration when running tests
    if test_config is not None:
        app.config.update(test_config)

    # Connect Flask extensions to this app instance
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    api.init_app(app)

    # Import models so Flask-Migrate / Alembic detects all tables
    from app import models  # noqa: F401
    from app.routes.webhooks import webhooks_bp

    app.register_blueprint(webhooks_bp)

    @app.get("/health")
    def health_check():
        """Simple health check endpoint to verify the server is running."""
        return jsonify({"status": "ok"}), 200

    return app
