"""
Database Configuration and Session Management for CampaignIQ
PS-8 Banking Call Center Intelligence System
"""

import os
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker, scoped_session

# Directory paths
BACKEND_DIR = Path(__file__).resolve().parent
DB_PATH = BACKEND_DIR / "campaigniq.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DB_PATH}")

# Create engine (check_same_thread=False is required for SQLite with multi-threaded Flask)
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    echo=False
)

# Scoped session for thread-safe database access in Flask
SessionLocal = scoped_session(
    sessionmaker(autocommit=False, autoflush=False, bind=engine)
)

Base = declarative_base()


def get_db():
    """
    Context generator or helper to acquire a database session.
    Ensures session is closed after request processing.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _apply_safe_migrations():
    """
    Non-destructive schema migration for existing SQLite databases.
    Adds new nullable/defaulted columns only if missing; never drops or resets data.
    """
    migrations = {
        "users": [
            ("max_capacity", "INTEGER NOT NULL DEFAULT 50"),
        ],
        "customers": [
            ("campaign_id", "INTEGER REFERENCES campaigns(id)"),
        ],
        "campaigns": [
            ("product", "VARCHAR(100) DEFAULT 'Term Deposit'"),
            ("start_date", "DATE"),
            ("end_date", "DATE"),
        ],
    }

    with engine.begin() as conn:
        for table_name, columns in migrations.items():
            existing_cols = {
                row[1]
                for row in conn.execute(text(f'PRAGMA table_info("{table_name}")')).fetchall()
            }
            for col_name, col_def in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN {col_name} {col_def}'))

        # Ensure index on customers.campaign_id if missing
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_customers_campaign_id ON customers (campaign_id)"))


def init_db():
    """
    Initializes all database tables registered with Base metadata.
    Safe to call repeatedly; will not overwrite existing tables or records.
    """
    import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _apply_safe_migrations()
    print("Database tables initialized successfully at:", DB_PATH)
