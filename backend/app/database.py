"""
Database Configuration and Session Management for CampaignIQ (FastAPI + SQLAlchemy)
Supports MySQL (via PyMySQL and environment variables) as well as SQLite for isolated tests.
"""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
ROOT_DIR = BACKEND_DIR.parent

# Load .env from project root without overwriting already-exported environment variables
load_dotenv(ROOT_DIR / ".env", override=False)


def build_database_url() -> str:
    """
    Resolves the SQLAlchemy database URL from environment variables.
    Priority:
      1. DATABASE_URL (if explicitly set, e.g. MySQL URI or isolated test SQLite URI)
      2. MYSQL_* variables -> mysql+pymysql://user:password@host:port/database?charset=utf8mb4
    """
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url

    host = os.environ.get("MYSQL_HOST", "localhost").strip() or "localhost"
    port = os.environ.get("MYSQL_PORT", "3306").strip() or "3306"
    user = os.environ.get("MYSQL_USER", "root").strip() or "root"
    password = os.environ.get("MYSQL_PASSWORD", "")
    database = os.environ.get("MYSQL_DATABASE", "campaigniq").strip() or "campaigniq"

    if password:
        credentials = f"{quote_plus(user)}:{quote_plus(password)}"
    else:
        credentials = quote_plus(user)

    return f"mysql+pymysql://{credentials}@{host}:{port}/{database}?charset=utf8mb4&ssl_verify_cert=true&ssl_verify_identity=true"


DATABASE_URL = build_database_url()
IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine_kwargs = {"echo": False}
if IS_SQLITE:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_recycle"] = 300
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20

engine = create_engine(DATABASE_URL, **engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency yielding a transactional database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_masked_database_url() -> str:
    """Returns the database URL with any password masked for safe diagnostics."""
    return engine.url.render_as_string(hide_password=True)


def _apply_safe_migrations():
    """
    Dialect-aware non-destructive schema check for existing databases.
    Adds new nullable/defaulted columns only if missing; never drops or resets data.
    """
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    dialect_name = engine.dialect.name

    def _quote_ident(name: str) -> str:
        quote_char = "`" if dialect_name == "mysql" else '"'
        return f"{quote_char}{name}{quote_char}"

    migrations = {
        "users": [
            ("max_capacity", "INTEGER NOT NULL DEFAULT 50"),
        ],
        "customers": [
            ("campaign_id", "INTEGER NULL"),
        ],
        "campaigns": [
            ("product", "VARCHAR(100) NULL DEFAULT 'Term Deposit'"),
            ("start_date", "DATE NULL"),
            ("end_date", "DATE NULL"),
        ],
    }

    with engine.begin() as conn:
        for table_name, columns in migrations.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            q_table = _quote_ident(table_name)
            for col_name, col_def in columns:
                if col_name not in existing_cols:
                    q_col = _quote_ident(col_name)
                    conn.execute(text(f"ALTER TABLE {q_table} ADD COLUMN {q_col} {col_def}"))

        index_specs = {
            "customers": [
                ("ix_customers_campaign_id", "campaign_id"),
            ],
            "predictions": [
                ("ix_predictions_campaign_priority", "campaign_id, priority"),
                ("ix_predictions_campaign_customer", "campaign_id, customer_id"),
            ],
            "assignments": [
                ("ix_assignments_agent_status", "agent_id, status"),
                ("ix_assignments_campaign_status", "campaign_id, status"),
            ],
            "call_logs": [
                ("ix_call_logs_campaign_outcome", "campaign_id, call_outcome"),
                ("ix_call_logs_agent_outcome", "agent_id, call_outcome"),
            ],
            "followups": [
                ("ix_followups_status_sched", "status, scheduled_date"),
                ("ix_followups_agent_status", "agent_id, status"),
            ],
        }
        for table_name, idx_list in index_specs.items():
            if table_name not in existing_tables:
                continue
            existing_indexes = {idx["name"] for idx in inspector.get_indexes(table_name)}
            q_table = _quote_ident(table_name)
            for idx_name, idx_cols in idx_list:
                if idx_name not in existing_indexes:
                    conn.execute(text(f"CREATE INDEX {idx_name} ON {q_table} ({idx_cols})"))


def init_db():
    """
    Initializes all database tables registered with Base metadata.
    Safe to call repeatedly; will not overwrite existing tables or records.
    """
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _apply_safe_migrations()
