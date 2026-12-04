"""FastAPI routers package for CampaignIQ."""

from . import (
    agents,
    analytics,
    assignments,
    auth,
    calls,
    campaigns,
    customers,
    followups,
    predictions,
    system,
)

__all__ = [
    "system",
    "auth",
    "campaigns",
    "customers",
    "predictions",
    "agents",
    "assignments",
    "calls",
    "followups",
    "analytics",
]
