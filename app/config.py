"""Application configuration loaded from environment variables (.env)."""

import os
from dotenv import load_dotenv

# Read variables from the .env file into os.environ (if .env exists)
load_dotenv()


class Config:
    """Base configuration used by the Flask app."""

    # Database connection string (read from .env, never hard-coded)
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Secrets read from .env (never hard-coded)
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
    WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

    # Required settings for flask-smorest (OpenAPI / Swagger UI)
    API_TITLE = "Idempotent Payment Webhook Service"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.0.3"
    OPENAPI_URL_PREFIX = "/"
    OPENAPI_SWAGGER_UI_PATH = "/swagger-ui"
    OPENAPI_SWAGGER_UI_URL = "https://cdn.jsdelivr.net/npm/swagger-ui-dist/"
