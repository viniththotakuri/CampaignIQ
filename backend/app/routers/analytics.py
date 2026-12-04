"""Operational Analytics & Dashboard KPI Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..services.analytics_service import (
    get_agent_personal_analytics,
    get_team_leader_analytics,
)
from ..utils.errors import APIError
from ..utils.security import require_authenticated, require_leader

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
    current_user: User = Depends(require_leader),
):
    """Returns dynamic, database-driven KPIs for the Team Leader Dashboard."""
    data = get_team_leader_analytics(db=db, campaign_id=_opt_int(campaign_id))
    return {"status": "success", "analytics": data}


@router.get("/agent-dashboard", summary="Calling Agent personal KPIs and call history")
def agent_dashboard_analytics(
    agent_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Returns personal metrics and calling history for a Calling Agent."""
    requested_id = _opt_int(agent_id)
    if (current_user.role or "").lower() == "agent":
        if requested_id is not None and requested_id != current_user.id:
            raise APIError("You cannot view another agent's performance.", status_code=403)
        resolved_agent_id = current_user.id
    else:
        if not requested_id:
            raise APIError("agent_id is required.", status_code=400)
        target_agent = db.query(User).filter_by(id=requested_id, role="agent").first()
        if not target_agent:
            raise APIError("Agent not found.", status_code=404)
        resolved_agent_id = target_agent.id

    data = get_agent_personal_analytics(agent_id=resolved_agent_id, db=db)
    return {"status": "success", "agent_id": resolved_agent_id, "analytics": data}
