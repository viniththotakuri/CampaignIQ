"""Campaign Lifecycle, Batch ML Scoring, & Customer Prioritization Router."""

from typing import Optional

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Assignment, CallLog, Campaign, User
from ..schemas.campaign import (
    CampaignCreateRequest,
    CampaignLaunchRequest,
    CampaignStatusRequest,
    CampaignUpdateRequest,
)
from ..services.campaign_service import (
    compute_campaign_performance,
    create_campaign,
    get_campaign_prioritized_customers,
    launch_campaign_with_batch_prioritization,
    transition_campaign_status,
    update_campaign,
)
from ..utils.errors import APIError
from ..utils.security import require_authenticated, require_leader

router = APIRouter(prefix="/api/campaigns")


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or val.strip() == "":
        return None
    try:
        return int(val)
    except ValueError:
        return None


@router.get("", tags=["Campaign Management APIs"], summary="List all campaigns with metrics")
def list_campaigns(
    status: str = Query(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Returns all campaigns with live database progress, goal completion, and performance metrics."""
    status_filter = status.strip().lower()
    query = db.query(Campaign).order_by(Campaign.created_at.desc())
    if status_filter:
        query = query.filter(Campaign.status == status_filter)
    campaigns = query.all()
    results = [compute_campaign_performance(c, db) for c in campaigns]
    return {"status": "success", "campaigns": results}


@router.post("", tags=["Campaign Management APIs"], summary="Create a new campaign", status_code=201)
def api_create_campaign(
    payload: CampaignCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Creates a new campaign (defaults to 'created' status; creator taken from session)."""
    try:
        campaign = create_campaign(
            name=payload.name,
            description=payload.description or "",
            target_calls=payload.target_calls if payload.target_calls is not None else 50,
            created_by=current_user.id,
            db=db,
            product=payload.product or "Term Deposit",
            start_date=payload.start_date,
            end_date=payload.end_date,
            status=payload.status or "created",
        )
        return JSONResponse(
            status_code=201,
            content={
                "status": "success",
                "message": f"Campaign '{campaign.name}' created ({campaign.status.upper()}).",
                "campaign": compute_campaign_performance(campaign, db),
            },
        )
    except APIError:
        raise
    except ValueError as exc:
        msg = str(exc)
        code = 409 if "already exists" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Failed to create campaign.", status_code=500)


@router.get("/{campaign_id}", tags=["Campaign Management APIs"], summary="Get campaign details")
def get_campaign_detail(
    campaign_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Returns single campaign details along with real DB performance metrics."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise APIError("Campaign not found", status_code=404)
    return {"status": "success", "campaign": compute_campaign_performance(campaign, db)}


@router.put("/{campaign_id}", tags=["Campaign Management APIs"], summary="Edit campaign metadata")
def api_update_campaign(
    campaign_id: int,
    payload: CampaignUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Edits an existing campaign's details."""
    try:
        data = payload.model_dump(exclude_unset=True)
        campaign = update_campaign(campaign_id, data, db)
        return {
            "status": "success",
            "message": f"Campaign '{campaign.name}' updated successfully.",
            "campaign": compute_campaign_performance(campaign, db),
        }
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise APIError(msg, status_code=404)
        code = 409 if "already exists" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Failed to update campaign.", status_code=500)


@router.post("/{campaign_id}/status", tags=["Campaign Management APIs"], summary="Transition campaign status")
@router.patch("/{campaign_id}/status", tags=["Campaign Management APIs"], summary="Transition campaign status")
def api_change_campaign_status(
    campaign_id: int,
    payload: CampaignStatusRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """Transitions campaign lifecycle status (Created -> Active -> Paused/Completed)."""
    if not payload.status:
        raise APIError("New status is required.", status_code=400)

    try:
        campaign = transition_campaign_status(campaign_id, payload.status, db)
        return {
            "status": "success",
            "message": f"Campaign '{campaign.name}' is now {campaign.status.upper()}.",
            "campaign": compute_campaign_performance(campaign, db),
        }
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Failed to update campaign status.", status_code=500)


@router.get("/{campaign_id}/performance", tags=["Campaign Management APIs"], summary="Get campaign performance breakdown")
def api_campaign_performance(
    campaign_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Returns detailed campaign performance and agent-wise breakdown."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise APIError("Campaign not found", status_code=404)

    perf = compute_campaign_performance(campaign, db)
    agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()
    agent_breakdown = []
    for ag in agents:
        assigned = db.query(Assignment).filter_by(campaign_id=campaign_id, agent_id=ag.id).count()
        pending = (
            db.query(Assignment)
            .filter(
                Assignment.campaign_id == campaign_id,
                Assignment.agent_id == ag.id,
                Assignment.status.in_(["pending", "in_progress"]),
            )
            .count()
        )
        calls = db.query(CallLog).filter_by(campaign_id=campaign_id, agent_id=ag.id).count()
        subs = db.query(CallLog).filter_by(campaign_id=campaign_id, agent_id=ag.id, call_outcome="Subscribed").count()
        if assigned > 0 or calls > 0:
            agent_breakdown.append({
                "agent_id": ag.id,
                "agent_name": ag.full_name,
                "is_active": ag.is_active,
                "assigned_customers": assigned,
                "pending_calls": pending,
                "completed_calls": calls,
                "successful_subscriptions": subs,
                "conversion_rate": round((subs / calls) * 100, 2) if calls > 0 else 0.0,
            })

    return {
        "status": "success",
        "performance": perf,
        "agent_breakdown": agent_breakdown,
    }


@router.post("/{campaign_id}/launch", tags=["Campaign Management APIs"], summary="Launch campaign & run batch ML scoring")
def api_launch_campaign(
    campaign_id: int,
    payload: Optional[CampaignLaunchRequest] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_leader),
):
    """
    Launches a campaign:
    1. Fetches eligible customers from DB.
    2. Runs the trained XGBoost model pipeline in batch mode.
    3. Ranks and scores customers with High/Medium/Low priority.
    4. Saves predictions to DB and transitions campaign to 'active'.
    """
    customer_limit = payload.customer_limit if payload else None
    try:
        result = launch_campaign_with_batch_prioritization(
            campaign_id=campaign_id,
            db=db,
            customer_limit=customer_limit,
        )
        return {
            "status": "success",
            "message": "Campaign launched and customers prioritized successfully.",
            "data": result,
        }
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise APIError(msg, status_code=code)
    except Exception:
        db.rollback()
        raise APIError("Campaign launch failed.", status_code=500)


@router.get(
    "/{campaign_id}/prioritized-customers",
    tags=["Customer Prioritization APIs"],
    summary="Get ML-ranked prioritized calling list",
)
def api_campaign_prioritized_customers(
    campaign_id: int,
    priority: Optional[str] = Query(default=None),
    limit: Optional[str] = Query(default=None),
    page: Optional[str] = Query(default=None),
    page_size: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated),
):
    """Returns prioritized calling list for a campaign, ranked by probability descending."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise APIError("Campaign not found", status_code=404)
    limit_int = _opt_int(limit)
    page_int = _opt_int(page)
    page_size_int = _opt_int(page_size)
    want_metadata = (page_int is not None) or (page_size_int is not None)

    res = get_campaign_prioritized_customers(
        campaign_id=campaign_id,
        db=db,
        priority_filter=priority,
        limit=limit_int,
        page=page_int,
        page_size=page_size_int,
        return_metadata=want_metadata,
    )

    if want_metadata:
        return {
            "status": "success",
            "campaign_id": campaign_id,
            "priority_filter": priority,
            "total_count": res["total_count"],
            "page": res["page"],
            "page_size": res["page_size"],
            "total_pages": res["total_pages"],
            "count": len(res["customers"]),
            "customers": res["customers"],
        }

    return {
        "status": "success",
        "campaign_id": campaign_id,
        "count": len(res),
        "priority_filter": priority,
        "customers": res,
    }
