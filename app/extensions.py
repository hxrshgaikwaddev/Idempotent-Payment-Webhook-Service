"""Flask extensions created here and connected to the app in create_app()."""

from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_smorest import Api
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData

# Naming convention ensures every primary key, foreign key, unique constraint,
# index, and check constraint gets a predictable name in Alembic migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)

# Database ORM (talks to PostgreSQL) using SQLAlchemy 2.x metadata conventions
db = SQLAlchemy(metadata=metadata)

# Database schema migration tool (Alembic)
migrate = Migrate()

# JWT login authentication
jwt = JWTManager()

# REST API validation, pagination, and Swagger docs
api = Api()
