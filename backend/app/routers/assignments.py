"""Workload Distribution & Manual Reassignment Router."""

import math
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func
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

router = APIRouter(prefix="/api/assignments", tags=["Workload Assignment APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.post("/preview", summary="Preview balanced workload distribution")
def preview_assignments(payload: AssignmentPreviewRequest, db: Session = Depends(get_db)):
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
        raise APIError(str(exc), status_code=400)
    except Exception as exc:
        raise APIError(str(exc), status_code=500)


@router.post("/distribute", summary="Commit balanced workload distribution to database")
def distribute_assignments(payload: AssignmentDistributeRequest, db: Session = Depends(get_db)):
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
        raise APIError(str(exc), status_code=400)
    except Exception as exc:
        db.rollback()
        raise APIError(str(exc), status_code=500)


@router.get("", summary="List workload assignments with summary and agent capacities")
def list_assignments(
    campaign_id: Optional[str] = Query(default=None),
    agent_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=None, ge=1),
    page_size: Optional[int] = Query(default=None, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Lists assignments with campaign context, summary counts, and agent workload."""
    camp_id_int = _opt_int(campaign_id)
    agent_id_int = _opt_int(agent_id)
    status_filter = status.strip() if status and status.strip() else None

    base_filter_q = db.query(Assignment)
    if camp_id_int:
        base_filter_q = base_filter_q.filter(Assignment.campaign_id == camp_id_int)
    if agent_id_int:
        base_filter_q = base_filter_q.filter(Assignment.agent_id == agent_id_int)
    if status_filter:
        base_filter_q = base_filter_q.filter(Assignment.status == status_filter)

    total_matched, pending_cnt, in_prog_cnt, completed_cnt = base_filter_q.with_entities(
        func.count(Assignment.id),
        func.coalesce(func.sum(case((Assignment.status == "pending", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Assignment.status == "in_progress", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Assignment.status == "completed", 1), else_=0)), 0),
    ).one()
    total_matched = int(total_matched or 0)
    pending_cnt = int(pending_cnt or 0)
    in_prog_cnt = int(in_prog_cnt or 0)
    completed_cnt = int(completed_cnt or 0)

    query = (
        db.query(
            Assignment,
            Customer.name,
            Customer.phone,
            User.full_name,
            Campaign.name,
            Campaign.product,
        )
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

    query = query.order_by(Assignment.assigned_at.desc(), Assignment.id.desc())

    want_pagination = (page is not None) or (page_size is not None)
    eff_page = page or 1
    eff_page_size = page_size or 50
    if want_pagination:
        query = query.offset((eff_page - 1) * eff_page_size).limit(eff_page_size)

    records = query.all()
    results = []
    for assign, cust_name, cust_phone, agent_name, camp_name, camp_product in records:
        item = assign.to_dict()
        item["customer_name"] = cust_name
        item["customer_phone"] = cust_phone
        item["agent_name"] = agent_name
        item["campaign_name"] = camp_name
        item["campaign_product"] = camp_product or "Term Deposit"
        results.append(item)

    if camp_id_int:
        total_preds = db.query(func.count(Prediction.id)).filter(Prediction.campaign_id == camp_id_int).scalar() or 0
        total_assigned_camp = db.query(func.count(Assignment.id)).filter(Assignment.campaign_id == camp_id_int).scalar() or 0
        awaiting = max(0, int(total_preds) - int(total_assigned_camp))
    else:
        total_pred_custs = db.query(func.count(func.distinct(Prediction.customer_id))).scalar() or 0
        total_assign_custs = db.query(func.count(func.distinct(Assignment.customer_id))).scalar() or 0
        awaiting = max(0, int(total_pred_custs) - int(total_assign_custs))

    workloads = _get_agent_workloads(db, include_inactive=True)
    camp_counts_by_agent = {}
    if camp_id_int:
        camp_counts_by_agent = {
            int(aid): int(cnt or 0)
            for aid, cnt in (
                db.query(Assignment.agent_id, func.count(Assignment.id))
                .filter(Assignment.campaign_id == camp_id_int)
                .group_by(Assignment.agent_id)
                .all()
            )
        }

    agent_workload = []
    for w in workloads:
        aid = w["agent_id"]
        camp_cnt = (
            camp_counts_by_agent.get(aid, 0)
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

    response_payload = {
        "status": "success",
        "count": len(results),
        "summary": {
            "total_assigned": total_matched,
            "pending": pending_cnt,
            "in_progress": in_prog_cnt,
            "completed": completed_cnt,
            "awaiting_assignment": awaiting,
        },
        "agent_workload": agent_workload,
        "assignments": results,
    }
    if want_pagination:
        response_payload["page"] = eff_page
        response_payload["page_size"] = eff_page_size
        response_payload["total_count"] = total_matched
        response_payload["total_pages"] = max(1, math.ceil(total_matched / eff_page_size))
    return response_payload


@router.post("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
@router.put("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
@router.patch("/{assignment_id}/reassign", summary="Reassign customer to another active agent")
def api_reassign_assignment(assignment_id: int, payload: ReassignRequest, db: Session = Depends(get_db)):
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
        raise APIError(str(exc), status_code=400)
    except Exception as exc:
        db.rollback()
        raise APIError(f"Reassignment failed: {str(exc)}", status_code=500)
