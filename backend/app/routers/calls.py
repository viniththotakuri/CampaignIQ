"""Call Logging & Disposition History Router."""

from datetime import datetime, timedelta
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Assignment, CallLog, Campaign, Customer, FollowUp, User, utc_now
from ..schemas.call import CallLogCreateRequest
from ..utils.errors import APIError
from ..utils.security import require_agent, require_authenticated

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/calls", tags=["Call Logs APIs"])

VALID_CALL_OUTCOMES = [
    "Interested",
    "Not Interested",
    "Unreachable",
    "Follow-up Required",
    "Subscribed",
]


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.post("/log", summary="Log call outcome disposition", status_code=201)
def log_call_outcome(
    payload: CallLogCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_agent),
):
    """
    Records customer contact result for the authenticated calling agent:
    1. Validates ownership and call outcome.
    2. Inserts record into call_logs table.
    3. Updates assignment status to 'completed' or 'in_progress'.
    4. Automatically creates FollowUp record if outcome is 'Follow-up Required'.
    """
    if payload.agent_id is not None and payload.agent_id != current_user.id:
        raise APIError("You can only log calls under your own agent account.", status_code=403)

    agent_id = current_user.id
    if payload.call_outcome not in VALID_CALL_OUTCOMES:
        raise APIError(
            f"Invalid call outcome. Must be one of: {', '.join(VALID_CALL_OUTCOMES)}",
            status_code=400,
        )

    if not payload.customer_id:
        raise APIError("customer_id is required.", status_code=400)

    customer = db.query(Customer).filter_by(id=payload.customer_id).first()
    if not customer:
        raise APIError("Customer not found.", status_code=404)

    if payload.campaign_id is not None:
        campaign = db.query(Campaign).filter_by(id=payload.campaign_id).first()
        if not campaign:
            raise APIError("Campaign not found.", status_code=404)

    if payload.assignment_id is not None:
        specific_assign = db.query(Assignment).filter_by(id=payload.assignment_id).first()
        if not specific_assign:
            raise APIError("Assignment not found.", status_code=404)
        if specific_assign.agent_id != current_user.id:
            raise APIError("You cannot log calls for another agent's assignment.", status_code=403)

    sched_dt = None
    if payload.call_outcome == "Follow-up Required" or payload.followup_date:
        if payload.followup_date:
            try:
                sched_dt = datetime.fromisoformat(
                    payload.followup_date.replace("Z", "+00:00")
                ).replace(tzinfo=None)
            except ValueError:
                raise APIError("Invalid follow-up date format. Expected ISO-8601 datetime.", status_code=400)
        else:
            sched_dt = utc_now() + timedelta(days=1)

    try:
        log_entry = CallLog(
            assignment_id=payload.assignment_id,
            customer_id=payload.customer_id,
            agent_id=agent_id,
            campaign_id=payload.campaign_id,
            call_outcome=payload.call_outcome,
            duration_seconds=int(payload.duration_seconds or 0),
            remarks=payload.remarks or "",
            called_at=utc_now(),
        )
        db.add(log_entry)
        db.flush()

        prior_fu_q = db.query(FollowUp).filter_by(
            customer_id=payload.customer_id,
            agent_id=agent_id,
            status="pending",
        )
        if payload.campaign_id:
            prior_fu_q = prior_fu_q.filter_by(campaign_id=payload.campaign_id)
        for pfu in prior_fu_q.all():
            pfu.status = "completed"
            pfu.resolved_at = utc_now()

        assign_q = (
            db.query(Assignment)
            .filter_by(customer_id=payload.customer_id, agent_id=agent_id)
            .filter(Assignment.status != "completed")
        )
        if payload.campaign_id:
            assign_q = assign_q.filter(Assignment.campaign_id == payload.campaign_id)
        elif payload.assignment_id:
            assign_q = assign_q.filter(Assignment.id == payload.assignment_id)

        customer_assignments = assign_q.all()
        for ca in customer_assignments:
            if payload.call_outcome == "Follow-up Required":
                ca.status = "in_progress"
            else:
                ca.status = "completed"
                ca.completed_at = utc_now()

        if payload.assignment_id:
            specific_assign = db.query(Assignment).filter_by(id=payload.assignment_id).first()
            if specific_assign and specific_assign not in customer_assignments:
                if payload.call_outcome == "Follow-up Required":
                    specific_assign.status = "in_progress"
                else:
                    specific_assign.status = "completed"
                    specific_assign.completed_at = utc_now()

        followup_created = None
        if sched_dt is not None:
            followup = FollowUp(
                customer_id=payload.customer_id,
                agent_id=agent_id,
                campaign_id=payload.campaign_id,
                call_log_id=log_entry.id,
                scheduled_date=sched_dt,
                notes=payload.remarks or "Scheduled callback requested by customer.",
                status="pending",
            )
            db.add(followup)
            db.flush()
            followup_created = followup.to_dict()

        db.commit()
        db.refresh(log_entry)

        return JSONResponse(
            status_code=201,
            content={
                "status": "success",
                "message": "Call outcome logged successfully.",
                "call_log": log_entry.to_dict(),
                "followup": followup_created,
            },
        )
    except APIError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise APIError("Failed to log call.", status_code=500)


@router.get("", summary="List call history")
def list_calls(
    agent_id: Optional[str] = Query(default=None),
    campaign_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Lists call history with customer and campaign details (agents see only their own calls)."""
    agent_id_int = _opt_int(agent_id)
    if (current_user.role or "").lower() == "agent":
        if agent_id_int is not None and agent_id_int != current_user.id:
            raise APIError("You cannot view another agent's call history.", status_code=403)
        agent_id_int = current_user.id
    camp_id_int = _opt_int(campaign_id)

    query = (
        db.query(CallLog, Customer, User, Campaign.name)
        .join(Customer, CallLog.customer_id == Customer.id)
        .join(User, CallLog.agent_id == User.id)
        .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
    )
    if agent_id_int:
        query = query.filter(CallLog.agent_id == agent_id_int)
    if camp_id_int:
        query = query.filter(CallLog.campaign_id == camp_id_int)

    records = query.order_by(CallLog.called_at.desc()).limit(100).all()
    results = []
    for log, cust, agent, camp_name in records:
        item = log.to_dict()
        item["customer_name"] = cust.name
        item["customer_phone"] = cust.phone
        item["agent_name"] = agent.full_name
        item["campaign_name"] = camp_name
        results.append(item)
    return {"status": "success", "count": len(results), "calls": results}
