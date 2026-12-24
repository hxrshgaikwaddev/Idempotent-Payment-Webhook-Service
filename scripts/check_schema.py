"""Inspect and print database tables, columns, unique constraints, and indexes."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect

# Allow running "python scripts/check_schema.py" from the project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")


def main() -> None:
    """Connect to DATABASE_URL and print schema details using SQLAlchemy Inspector."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        print("ERROR: DATABASE_URL is not set in .env or environment.")
        sys.exit(1)

    engine = create_engine(database_url)
    inspector = inspect(engine)

    tables = sorted(inspector.get_table_names())
    print(f"Found {len(tables)} table(s): {', '.join(tables)}\n")

    for table_name in tables:
        print(f"=== Table: {table_name} ===")

        print("  Columns:")
        for col in inspector.get_columns(table_name):
            nullable = "NULL" if col["nullable"] else "NOT NULL"
            default = f" DEFAULT {col['default']}" if col.get("default") else ""
            print(f"    - {col['name']}: {col['type']} ({nullable}{default})")

        uniques = inspector.get_unique_constraints(table_name)
        print("  Unique Constraints:")
        if uniques:
            for uq in uniques:
                print(f"    - {uq['name']}: {uq['column_names']}")
        else:
            print("    (none)")

        indexes = inspector.get_indexes(table_name)
        print("  Indexes:")
        if indexes:
            for idx in indexes:
                unique_flag = " [UNIQUE]" if idx.get("unique") else ""
                print(f"    - {idx['name']}: {idx['column_names']}{unique_flag}")
        else:
            print("    (none)")

        print()


if __name__ == "__main__":
    main()
