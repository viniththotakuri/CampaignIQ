"""Operational Analytics & Dashboard KPI Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.analytics_service import (
    get_agent_personal_analytics,
    get_team_leader_analytics,
)
from ..utils.errors import APIError

router = APIRouter(prefix="/api/analytics", tags=["Reports and Analytics APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.get("/leader-dashboard", summary="Team Leader dashboard KPIs and charts")
def leader_dashboard_analytics(
    campaign_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Returns dynamic, database-driven KPIs for the Team Leader Dashboard."""
    data = get_team_leader_analytics(db=db, campaign_id=_opt_int(campaign_id))
    return {"status": "success", "analytics": data}


@router.get("/agent-dashboard", summary="Calling Agent personal KPIs and call history")
def agent_dashboard_analytics(
    request: Request,
    agent_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Returns personal metrics and calling history for a Calling Agent."""
    resolved_agent_id = _opt_int(agent_id) or request.session.get("user_id")
    if not resolved_agent_id:
        raise APIError("agent_id is required.", status_code=400)

    data = get_agent_personal_analytics(agent_id=resolved_agent_id, db=db)
    return {"status": "success", "agent_id": resolved_agent_id, "analytics": data}
