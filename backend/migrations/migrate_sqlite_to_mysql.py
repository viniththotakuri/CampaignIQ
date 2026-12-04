"""
Safe SQLite -> MySQL Data Migration Script for CampaignIQ.

Features:
- Reads MySQL connection parameters from environment variables / .env (no hardcoded credentials).
- Creates target MySQL database (if missing) and initializes all 7 SQLAlchemy tables.
- Transfers all records in topological foreign-key order while preserving primary keys and relationships.
- Resets MySQL AUTO_INCREMENT counters to MAX(id) + 1.
- Verifies exact record counts between SQLite and MySQL before & after migration.
"""

import argparse
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote_plus

import pymysql
from dotenv import load_dotenv
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
DEFAULT_SQLITE_PATH = ROOT_DIR / "backup" / "campaigniq_pre_migration.db"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(ROOT_DIR / ".env", override=False)

# Topological insertion order satisfying all foreign-key dependencies
TABLE_ORDER = [
    "users",
    "campaigns",
    "customers",
    "predictions",
    "assignments",
    "call_logs",
    "followups",
]


def _get_mysql_config() -> Dict[str, Any]:
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url and explicit_url.startswith("mysql"):
        parsed = make_url(explicit_url)
        return {
            "host": parsed.host or "localhost",
            "port": int(parsed.port or 3306),
            "user": parsed.username or "root",
            "password": parsed.password or "",
            "database": parsed.database or "campaigniq",
        }

    host = os.environ.get("MYSQL_HOST", "localhost").strip() or "localhost"
    port = int(os.environ.get("MYSQL_PORT", "3306").strip() or "3306")
    user = os.environ.get("MYSQL_USER", "root").strip() or "root"
    password = os.environ.get("MYSQL_PASSWORD", "")
    database = os.environ.get("MYSQL_DATABASE", "campaigniq").strip() or "campaigniq"
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
    }


def _build_mysql_url(cfg: Dict[str, Any]) -> str:
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url and explicit_url.startswith("mysql"):
        return explicit_url
    if cfg["password"]:
        creds = f"{quote_plus(cfg['user'])}:{quote_plus(cfg['password'])}"
    else:
        creds = quote_plus(cfg["user"])
    return f"mysql+pymysql://{creds}@{cfg['host']}:{cfg['port']}/{cfg['database']}?charset=utf8mb4"


def ensure_mysql_database(cfg: Dict[str, Any]) -> None:
    """Creates the target MySQL database if it does not yet exist."""
    conn = pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        charset="utf8mb4",
    )
    try:
        with conn.cursor() as cur:
            db_name = cfg["database"].replace("`", "")
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()
    finally:
        conn.close()


def _coerce_row_values(table_cols, row_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Converts SQLite string/int values to Python types compatible with MySQL SQLAlchemy columns."""
    coerced = {}
    for col in table_cols:
        name = col.name
        val = row_dict.get(name)
        if val is None:
            coerced[name] = None
            continue

        col_type = str(col.type).upper()
        if "BOOLEAN" in col_type:
            coerced[name] = bool(int(val)) if isinstance(val, (int, str)) else bool(val)
        elif "DATETIME" in col_type and isinstance(val, str):
            coerced[name] = datetime.fromisoformat(val.replace("Z", "+00:00")).replace(tzinfo=None)
        elif col_type == "DATE" and isinstance(val, str):
            coerced[name] = date.fromisoformat(val[:10])
        else:
            coerced[name] = val
    return coerced


def get_sqlite_counts(sqlite_path: Path) -> Dict[str, int]:
    """Returns row counts for all 7 tables in SQLite."""
    conn = sqlite3.connect(sqlite_path)
    try:
        cur = conn.cursor()
        return {
            table: cur.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in TABLE_ORDER
        }
    finally:
        conn.close()


def migrate_sqlite_to_mysql(sqlite_path: Path, force_replace: bool = False) -> Dict[str, Dict[str, int]]:
    """Migrates all records from SQLite into MySQL and verifies row counts."""
    if not sqlite_path.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {sqlite_path}")

    cfg = _get_mysql_config()
    ensure_mysql_database(cfg)
    mysql_url = _build_mysql_url(cfg)

    # Set DATABASE_URL before importing app.database so Base.metadata binds cleanly
    os.environ["DATABASE_URL"] = mysql_url

    from app.database import Base
    from app import models  # noqa: F401

    mysql_engine = create_engine(mysql_url, pool_pre_ping=True, echo=False)
    Base.metadata.create_all(bind=mysql_engine)

    sqlite_counts = get_sqlite_counts(sqlite_path)

    # Inspect pre-migration MySQL counts
    with mysql_engine.connect() as conn:
        pre_mysql_counts = {
            table: conn.execute(text(f"SELECT COUNT(*) FROM `{table}`")).scalar() or 0
            for table in TABLE_ORDER
        }

    non_empty = {t: c for t, c in pre_mysql_counts.items() if c > 0}
    if non_empty and not force_replace:
        raise RuntimeError(
            f"Target MySQL database already contains records ({non_empty}). "
            "Refusing to overwrite without --replace flag."
        )

    sqlite_conn = sqlite3.connect(sqlite_path)
    sqlite_conn.row_factory = sqlite3.Row

    try:
        meta = MetaData()
        meta.reflect(bind=mysql_engine, only=TABLE_ORDER)

        with mysql_engine.begin() as mysql_conn:
            if force_replace and non_empty:
                mysql_conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
                for table in reversed(TABLE_ORDER):
                    mysql_conn.execute(text(f"DELETE FROM `{table}`"))
                mysql_conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

            for table_name in TABLE_ORDER:
                sq_rows = sqlite_conn.execute(f'SELECT * FROM "{table_name}" ORDER BY id ASC').fetchall()
                if not sq_rows:
                    continue

                sq_table = meta.tables[table_name]
                payload: List[Dict[str, Any]] = [
                    _coerce_row_values(sq_table.columns, dict(r))
                    for r in sq_rows
                ]
                mysql_conn.execute(sq_table.insert(), payload)

                max_id = max(r["id"] for r in payload if r.get("id") is not None)
                mysql_conn.execute(text(f"ALTER TABLE `{table_name}` AUTO_INCREMENT = {int(max_id) + 1}"))

        # Verify post-migration record counts
        with mysql_engine.connect() as conn:
            post_mysql_counts = {
                table: conn.execute(text(f"SELECT COUNT(*) FROM `{table}`")).scalar() or 0
                for table in TABLE_ORDER
            }

        report = {}
        mismatches = []
        for table in TABLE_ORDER:
            sq_c = sqlite_counts[table]
            my_c = post_mysql_counts[table]
            report[table] = {
                "sqlite_count": sq_c,
                "mysql_before": pre_mysql_counts[table],
                "mysql_after": my_c,
                "matched": sq_c == my_c,
            }
            if sq_c != my_c:
                mismatches.append((table, sq_c, my_c))

        if mismatches:
            raise RuntimeError(f"Record count verification failed: {mismatches}")

        return report
    finally:
        sqlite_conn.close()
        mysql_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Migrate CampaignIQ SQLite data to MySQL safely.")
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=DEFAULT_SQLITE_PATH,
        help="Path to source SQLite campaigniq.db file.",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Clear existing records in target MySQL tables before migrating.",
    )
    args = parser.parse_args()

    print("\n========== CAMPAIGNIQ SQLITE -> MYSQL MIGRATION ==========")
    report = migrate_sqlite_to_mysql(args.sqlite_path, force_replace=args.replace)
    for table, stats in report.items():
        status = "OK" if stats["matched"] else "MISMATCH"
        print(
            f"  Table: {table:<14} | SQLite: {stats['sqlite_count']:<5} | "
            f"MySQL Before: {stats['mysql_before']:<5} | MySQL After: {stats['mysql_after']:<5} | {status}"
        )
    print("==========================================================\n")


if __name__ == "__main__":
    main()
