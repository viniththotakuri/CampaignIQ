"""Agent Management, Capacity, Calling Queue, & Smart Next Call Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Assignment, CallLog, User
from ..schemas.auth import AgentUpdateRequest
from ..services.assignment_service import (
    get_agent_calling_queue,
    get_smart_next_recommended_call,
)
from ..utils.errors import APIError
from ..utils.security import require_agent, require_leader

router = APIRouter(tags=["Agent Management APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.get("/api/agents", summary="List calling agents with live workload and conversion metrics")
def list_agents(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Lists calling agents with live workload, capacity, and performance metrics."""
    agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()
    results = []
    for agent in agents:
        a_dict = agent.to_dict()
        pending_load = db.query(Assignment).filter_by(agent_id=agent.id, status="pending").count()
        in_progress_load = db.query(Assignment).filter_by(agent_id=agent.id, status="in_progress").count()
        active_workload = pending_load + in_progress_load
        max_cap = agent.max_capacity if (agent.max_capacity and agent.max_capacity > 0) else 50
        calls_completed = db.query(CallLog).filter_by(agent_id=agent.id).count()
        subscriptions = db.query(CallLog).filter_by(agent_id=agent.id, call_outcome="Subscribed").count()

        a_dict["pending_load"] = pending_load
        a_dict["in_progress_load"] = in_progress_load
        a_dict["active_workload"] = active_workload
        a_dict["max_capacity"] = max_cap
        a_dict["available_capacity"] = max(0, max_cap - active_workload) if agent.is_active else 0
        a_dict["total_assigned"] = db.query(Assignment).filter_by(agent_id=agent.id).count()
        a_dict["calls_completed"] = calls_completed
        a_dict["subscriptions"] = subscriptions
        a_dict["conversion_rate"] = round((subscriptions / calls_completed) * 100, 2) if calls_completed > 0 else 0.0
        results.append(a_dict)

    return {"status": "success", "agents": results}


@router.put("/api/agents/{agent_id}", summary="Update agent active status or capacity")
@router.patch("/api/agents/{agent_id}", summary="Update agent active status or capacity")
def update_agent_settings(
    agent_id: int,
    payload: AgentUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Updates an agent's active status or workload capacity."""
    agent = db.query(User).filter_by(id=agent_id, role="agent").first()
    if not agent:
        raise APIError("Agent not found.", status_code=404)

    data = payload.model_dump(exclude_unset=True)
    if "is_active" in data and data["is_active"] is not None:
        agent.is_active = bool(data["is_active"])
    if "max_capacity" in data and data["max_capacity"] is not None:
        cap = int(data["max_capacity"])
        if cap < 1 or cap > 1000:
            raise APIError("max_capacity must be between 1 and 1000.", status_code=400)
        agent.max_capacity = cap

    db.commit()
    db.refresh(agent)
    return {
        "status": "success",
        "message": f"Agent '{agent.full_name}' updated.",
        "agent": agent.to_dict(),
    }


@router.get("/api/agent/queue", summary="Get personalized calling queue for an agent")
def agent_calling_queue(
    agent_id: Optional[str] = Query(default=None),
    status: str = Query(default="pending"),
    campaign_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_agent),
):
    """Returns the authenticated calling agent's own calling queue sorted by priority."""
    requested_id = _opt_int(agent_id)
    if requested_id is not None and requested_id != current_user.id:
        raise APIError("You cannot access another agent's calling queue.", status_code=403)

    resolved_agent_id = current_user.id
    queue = get_agent_calling_queue(
        agent_id=resolved_agent_id,
        db=db,
        status_filter=status,
        campaign_id=_opt_int(campaign_id),
    )
    return {"status": "success", "agent_id": resolved_agent_id, "count": len(queue), "queue": queue}


@router.get("/api/agent/next-call", summary="Get Smart Next Call recommendation for an agent")
def smart_next_call(
    agent_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_agent),
):
    """Smart Next Call recommendation for the authenticated calling agent."""
    requested_id = _opt_int(agent_id)
    if requested_id is not None and requested_id != current_user.id:
        raise APIError("You cannot access another agent's recommendations.", status_code=403)

    resolved_agent_id = current_user.id
    next_call = get_smart_next_recommended_call(agent_id=resolved_agent_id, db=db)
    if not next_call:
        return {
            "status": "success",
            "message": "No pending calls remaining in queue. Great job!",
            "next_customer": None,
        }
    return {
        "status": "success",
        "next_customer": next_call,
    }
