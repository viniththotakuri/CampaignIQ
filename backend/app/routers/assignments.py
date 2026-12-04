"""Workload Distribution & Manual Reassignment Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Assignment, Campaign, Customer, Prediction, User
from ..schemas.assignment import (
    AssignmentDistributeRequest,
    AssignmentPreviewRequest,
    ReassignRequest,
)
from ..services.assignment_service import (
    _get_agent_workloads,
    execute_workload_distribution,
    preview_workload_distribution,
    reassign_customer_assignment,
)
from ..utils.errors import APIError
from ..utils.security import require_leader

router = APIRouter(prefix="/api/assignments", tags=["Workload Assignment APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.post("/preview", summary="Preview balanced workload distribution")
def preview_assignments(
    payload: AssignmentPreviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Previews smart workload distribution across agents without saving."""
    try:
        preview = preview_workload_distribution(
            campaign_id=payload.campaign_id,
            db=db,
            agent_ids=payload.agent_ids,
            max_per_agent=payload.max_per_agent,
        )
        return {"status": "success", "preview": preview}
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        raise APIError("Failed to preview workload distribution.", status_code=500)


@router.post("/distribute", summary="Commit balanced workload distribution to database")
def distribute_assignments(
    payload: AssignmentDistributeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Commits workload distribution to database."""
    try:
        result = execute_workload_distribution(
            campaign_id=payload.campaign_id,
            db=db,
            agent_ids=payload.agent_ids,
            max_per_agent=payload.max_per_agent,
        )
        preds_cnt = result.get("predictions_created", 0)
        assigned_cnt = result.get("total_assignments_created", 0)
        msg = (
            f"Scored {preds_cnt} unpredicted customer(s) via ML and assigned {assigned_cnt} customer(s) to agents."
            if preds_cnt > 0
            else f"Workload distributed: {assigned_cnt} customer(s) assigned to agents."
        )
        return {
            "status": "success",
            "message": msg,
            "data": result,
        }
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Failed to distribute workload.", status_code=500)


@router.get("", summary="List workload assignments with summary and agent capacities")
def list_assignments(
    campaign_id: Optional[str] = Query(default=None),
    agent_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Lists assignments with campaign context, summary counts, and agent workload."""
    camp_id_int = _opt_int(campaign_id)
    agent_id_int = _opt_int(agent_id)
    status_filter = status.strip() if status and status.strip() else None

    query = (
        db.query(Assignment, Customer, User, Campaign)
        .join(Customer, Assignment.customer_id == Customer.id)
        .join(User, Assignment.agent_id == User.id)
        .join(Campaign, Assignment.campaign_id == Campaign.id)
    )
    if camp_id_int:
        query = query.filter(Assignment.campaign_id == camp_id_int)
    if agent_id_int:
        query = query.filter(Assignment.agent_id == agent_id_int)
    if status_filter:
        query = query.filter(Assignment.status == status_filter)

    records = query.order_by(Assignment.assigned_at.desc(), Assignment.id.desc()).all()
    results = []
    for assign, cust, agent, camp in records:
        item = assign.to_dict()
        item["customer_name"] = cust.name
        item["customer_phone"] = cust.phone
        item["agent_name"] = agent.full_name
        item["campaign_name"] = camp.name
        item["campaign_product"] = camp.product or "Term Deposit"
        results.append(item)

    if camp_id_int:
        total_preds = db.query(Prediction).filter_by(campaign_id=camp_id_int).count()
        total_assigned_camp = db.query(Assignment).filter_by(campaign_id=camp_id_int).count()
        awaiting = max(0, total_preds - total_assigned_camp)
    else:
        total_pred_custs = db.query(func.count(func.distinct(Prediction.customer_id))).scalar() or 0
        total_assign_custs = db.query(func.count(func.distinct(Assignment.customer_id))).scalar() or 0
        awaiting = max(0, total_pred_custs - total_assign_custs)

    pending_cnt = sum(1 for r in results if r["status"] == "pending")
    in_prog_cnt = sum(1 for r in results if r["status"] == "in_progress")
    completed_cnt = sum(1 for r in results if r["status"] == "completed")

    workloads = _get_agent_workloads(db, include_inactive=True)
    agent_workload = []
    for w in workloads:
        aid = w["agent_id"]
        camp_cnt = (
            db.query(Assignment).filter_by(campaign_id=camp_id_int, agent_id=aid).count()
            if camp_id_int
            else w["pending_load"] + w["in_progress_load"] + w["completed_load"]
        )
        agent_workload.append({
            "agent_id": aid,
            "agent_name": w["agent_name"],
            "username": w["username"],
            "is_active": w["is_active"],
            "active_workload": w["active_workload"],
            "pending_load": w["pending_load"],
            "in_progress_load": w["in_progress_load"],
            "completed_load": w["completed_load"],
            "campaign_assigned": camp_cnt,
            "max_capacity": w["max_capacity"],
            "remaining_capacity": w["remaining_capacity"],
        })

    return {
        "status": "success",
        "count": len(results),
        "summary": {
            "total_assigned": len(results),
            "pending": pending_cnt,
            "in_progress": in_prog_cnt,
            "completed": completed_cnt,
            "awaiting_assignment": awaiting,
        },
        "agent_workload": agent_workload,
        "assignments": results,
    }


@router.post("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
@router.put("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
@router.patch("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
def api_reassign_assignment(
    assignment_id: int,
    payload: ReassignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Allows the Team Leader to manually reassign a customer assignment to another active agent."""
    try:
        updated = reassign_customer_assignment(
            assignment_id=assignment_id,
            new_agent_id=int(payload.agent_id),
            db=db,
        )
        return {
            "status": "success",
            "message": f"Customer reassigned to {updated['agent_name']} successfully.",
            "assignment": updated,
        }
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Reassignment failed.", status_code=500)
