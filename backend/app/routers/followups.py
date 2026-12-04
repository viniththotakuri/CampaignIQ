"""Follow-up Management Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Campaign, Customer, FollowUp, User, utc_now
from ..utils.errors import APIError
from ..utils.security import require_authenticated

router = APIRouter(prefix="/api/followups", tags=["Follow-up Management APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.get("", summary="List pending and overdue follow-ups")
def list_followups(
    agent_id: Optional[str] = Query(default=None),
    campaign_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Lists pending and overdue follow-ups (agents see only their own follow-ups)."""
    agent_id_int = _opt_int(agent_id)
    if (current_user.role or "").lower() == "agent":
        if agent_id_int is not None and agent_id_int != current_user.id:
            raise APIError("You cannot view another agent's follow-ups.", status_code=403)
        agent_id_int = current_user.id
    camp_id_int = _opt_int(campaign_id)
    status_filter = status.strip() if status and status.strip() else None

    query = (
        db.query(FollowUp, Customer, User, Campaign.name)
        .join(Customer, FollowUp.customer_id == Customer.id)
        .join(User, FollowUp.agent_id == User.id)
        .outerjoin(Campaign, FollowUp.campaign_id == Campaign.id)
    )
    if agent_id_int:
        query = query.filter(FollowUp.agent_id == agent_id_int)
    if camp_id_int:
        query = query.filter(FollowUp.campaign_id == camp_id_int)
    if status_filter:
        query = query.filter(FollowUp.status == status_filter)

    records = query.order_by(FollowUp.scheduled_date.asc()).all()
    now = utc_now()
    results = []
    for fu, cust, agent, camp_name in records:
        item = fu.to_dict()
        item["customer_name"] = cust.name
        item["customer_phone"] = cust.phone
        item["agent_name"] = agent.full_name
        item["campaign_name"] = camp_name
        item["is_overdue"] = (fu.status == "pending" and fu.scheduled_date < now)
        results.append(item)

    return {"status": "success", "count": len(results), "followups": results}


@router.post("/{followup_id}/complete", summary="Mark a follow-up as completed")
def resolve_followup(
    followup_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Marks a follow-up as completed (agents may only complete their own follow-ups)."""
    fu = db.query(FollowUp).filter_by(id=followup_id).first()
    if not fu:
        raise APIError("Follow-up not found.", status_code=404)

    if (current_user.role or "").lower() == "agent" and fu.agent_id != current_user.id:
        raise APIError("You cannot modify another agent's follow-up.", status_code=403)

    fu.status = "completed"
    fu.resolved_at = utc_now()
    db.commit()
    db.refresh(fu)
    return {"status": "success", "message": "Follow-up completed.", "followup": fu.to_dict()}
