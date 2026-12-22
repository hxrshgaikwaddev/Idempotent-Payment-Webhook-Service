"""Flask extensions created here and connected to the app in create_app()."""

from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_smorest import Api
from flask_sqlalchemy import SQLAlchemy

# Database ORM (talks to PostgreSQL)
db = SQLAlchemy()

# Database schema migration tool (Alembic)
migrate = Migrate()

# JWT login authentication
jwt = JWTManager()

# REST API validation, pagination, and Swagger docs
api = Api()
