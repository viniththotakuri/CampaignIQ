"""Shared model utilities for CampaignIQ SQLAlchemy ORM models."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return current UTC datetime as a naive datetime object for database compatibility."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
