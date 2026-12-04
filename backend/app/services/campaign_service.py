"""
Campaign & Batch Prediction Service for CampaignIQ
"""

import math
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from ..ml.ml_engine import batch_score_customers, predict_single
from ..models import Assignment, CallLog, Campaign, Customer, Prediction, User

MAX_CAMPAIGN_NAME_LENGTH = 120
VALID_CAMPAIGN_STATUSES = {"created", "draft", "active", "paused", "completed"}
ALLOWED_STATUS_TRANSITIONS = {
    "created": {"active", "paused", "completed"},
    "draft": {"active", "paused", "completed"},
    "active": {"paused", "completed"},
    "paused": {"active", "completed"},
    "completed": set(),
}


def parse_campaign_date(value: Any) -> Optional[date]:
    """Parses campaign start/end date from YYYY-MM-DD, DD-MM-YYYY, or ISO timestamp."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()

    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        raise ValueError(f"Invalid date '{value}'. Expected YYYY-MM-DD or DD-MM-YYYY format.")


def create_campaign(
    name: str,
    description: Optional[str],
    target_calls: int,
    created_by: int,
    db: Session,
    product: Optional[str] = "Term Deposit",
    start_date: Any = None,
    end_date: Any = None,
    status: str = "created",
) -> Campaign:
    """Creates a new campaign in 'created' (or requested initial 'active'/'draft') status."""
    if not name or not name.strip():
        raise ValueError("Campaign name is required.")
    clean_name = name.strip()
    if len(clean_name) > MAX_CAMPAIGN_NAME_LENGTH:
        raise ValueError(f"Campaign name must not exceed {MAX_CAMPAIGN_NAME_LENGTH} characters.")

    dup = db.query(Campaign).filter(func.lower(Campaign.name) == clean_name.lower()).first()
    if dup:
        raise ValueError(f"A campaign named '{clean_name}' already exists.")

    user = db.query(User).filter_by(id=created_by).first()
    if not user:
        raise ValueError(f"User with ID {created_by} does not exist.")

    try:
        if isinstance(target_calls, bool):
            raise ValueError()
        parsed_target = int(50 if target_calls is None else target_calls)
        if parsed_target < 1:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Target calls must be a positive integer.")

    parsed_start = parse_campaign_date(start_date)
    parsed_end = parse_campaign_date(end_date)
    if parsed_start and parsed_end and parsed_end < parsed_start:
        raise ValueError("End date cannot be earlier than start date.")

    normalized_status = (status or "created").strip().lower()
    if normalized_status not in {"created", "draft", "active"}:
        raise ValueError("Initial campaign status must be 'created', 'draft', or 'active'.")

    campaign = Campaign(
        name=clean_name,
        product=(product or "Term Deposit").strip() or "Term Deposit",
        description=description.strip() if description else None,
        target_calls=parsed_target,
        start_date=parsed_start,
        end_date=parsed_end,
        status=normalized_status,
        created_by=created_by,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


def update_campaign(campaign_id: int, data: Dict[str, Any], db: Session) -> Campaign:
    """Updates campaign metadata (name, product, description, target_calls, dates, and optional status)."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaign with ID {campaign_id} not found.")

    if "name" in data and data.get("name") is not None:
        new_name = (data.get("name") or "").strip()
        if not new_name:
            raise ValueError("Campaign name is required.")
        if len(new_name) > MAX_CAMPAIGN_NAME_LENGTH:
            raise ValueError(f"Campaign name must not exceed {MAX_CAMPAIGN_NAME_LENGTH} characters.")
        dup = (
            db.query(Campaign)
            .filter(func.lower(Campaign.name) == new_name.lower(), Campaign.id != campaign_id)
            .first()
        )
        if dup:
            raise ValueError(f"A campaign named '{new_name}' already exists.")
        campaign.name = new_name

    if "product" in data and data.get("product") is not None:
        new_prod = (data.get("product") or "").strip()
        campaign.product = new_prod or "Term Deposit"

    if "description" in data:
        desc_val = data.get("description")
        campaign.description = desc_val.strip() if isinstance(desc_val, str) and desc_val.strip() else None

    if "target_calls" in data and data.get("target_calls") is not None:
        try:
            tc = int(data.get("target_calls"))
            if tc < 1:
                raise ValueError()
            campaign.target_calls = tc
        except (ValueError, TypeError):
            raise ValueError("Target calls must be a positive integer.")

    if "start_date" in data:
        campaign.start_date = parse_campaign_date(data.get("start_date"))
    if "end_date" in data:
        campaign.end_date = parse_campaign_date(data.get("end_date"))

    if campaign.start_date and campaign.end_date and campaign.end_date < campaign.start_date:
        raise ValueError("End date cannot be earlier than start date.")

    if "status" in data and data.get("status"):
        target_status = str(data["status"]).strip().lower()
        if target_status != campaign.status:
            transition_campaign_status(campaign_id, target_status, db, commit=False)

    db.commit()
    db.refresh(campaign)
    return campaign


def transition_campaign_status(
    campaign_id: int,
    new_status: str,
    db: Session,
    commit: bool = True,
) -> Campaign:
    """Enforces lifecycle transitions: Created -> Active -> Paused/Completed."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaign with ID {campaign_id} not found.")

    target = (new_status or "").strip().lower()
    if target not in VALID_CAMPAIGN_STATUSES:
        raise ValueError(f"Invalid status '{new_status}'.")

    if target == campaign.status:
        return campaign

    allowed = ALLOWED_STATUS_TRANSITIONS.get(campaign.status, set())
    if target not in allowed:
        raise ValueError(
            f"Cannot change campaign status from '{campaign.status}' to '{target}'."
        )

    campaign.status = target
    if commit:
        db.commit()
        db.refresh(campaign)
    return campaign


def compute_campaign_performance(campaign: Campaign, db: Session) -> Dict[str, Any]:
    """Computes real database performance metrics for a single campaign."""
    cid = campaign.id

    cust_ids = set()
    for (uid,) in db.query(Customer.id).filter(Customer.campaign_id == cid).all():
        cust_ids.add(uid)
    for (uid,) in db.query(Prediction.customer_id).filter(Prediction.campaign_id == cid).all():
        cust_ids.add(uid)
    for (uid,) in db.query(Assignment.customer_id).filter(Assignment.campaign_id == cid).all():
        cust_ids.add(uid)
    for (uid,) in db.query(CallLog.customer_id).filter(CallLog.campaign_id == cid).all():
        cust_ids.add(uid)

    total_customers = len(cust_ids)
    predicted_customers = db.query(Prediction).filter_by(campaign_id=cid).count()
    high_count = db.query(Prediction).filter_by(campaign_id=cid, priority="High").count()
    medium_count = db.query(Prediction).filter_by(campaign_id=cid, priority="Medium").count()
    low_count = db.query(Prediction).filter_by(campaign_id=cid, priority="Low").count()

    assigned_customers = db.query(Assignment).filter_by(campaign_id=cid).count()
    pending_calls = (
        db.query(Assignment)
        .filter(Assignment.campaign_id == cid, Assignment.status.in_(["pending", "in_progress"]))
        .count()
    )
    completed_calls = db.query(CallLog).filter_by(campaign_id=cid).count()
    successful_subscriptions = db.query(CallLog).filter_by(campaign_id=cid, call_outcome="Subscribed").count()

    conversion_rate = round((successful_subscriptions / completed_calls) * 100, 2) if completed_calls > 0 else 0.0
    target_progress = round((completed_calls / campaign.target_calls) * 100, 1) if campaign.target_calls > 0 else 0.0

    perf = campaign.to_dict()
    perf.update({
        "total_customers": total_customers,
        "predicted_customers": predicted_customers,
        "total_prioritized": predicted_customers,
        "high_priority_count": high_count,
        "medium_priority_count": medium_count,
        "low_priority_count": low_count,
        "assigned_customers": assigned_customers,
        "unassigned_customers": max(0, predicted_customers - assigned_customers),
        "pending_calls": pending_calls,
        "completed_calls": completed_calls,
        "calls_completed": completed_calls,
        "successful_subscriptions": successful_subscriptions,
        "subscriptions": successful_subscriptions,
        "conversion_rate": conversion_rate,
        "target_progress": target_progress,
    })
    return perf


def score_single_customer_for_campaign(
    customer: Customer,
    campaign_id: int,
    db: Session,
) -> Tuple[Prediction, Dict[str, Any]]:
    """
    Runs the existing XGBoost pipeline for a single customer in the given
    campaign context, preventing duplicate prediction records.
    """
    existing_pred = (
        db.query(Prediction)
        .filter_by(customer_id=customer.id, campaign_id=campaign_id)
        .first()
    )
    if existing_pred:
        return existing_pred, existing_pred.to_dict()

    res = predict_single(customer.to_dict())
    pred = Prediction(
        customer_id=customer.id,
        campaign_id=campaign_id,
        model_used=res["selected_model"],
        scenario=res["scenario"],
        subscription_probability=res["subscription_probability"],
        priority=res["priority"],
        predicted_outcome=res["predicted_outcome"],
        missing_features_count=res["missing_features_count"],
    )
    db.add(pred)
    db.flush()
    return pred, pred.to_dict()


def launch_campaign_with_batch_prioritization(
    campaign_id: int,
    db: Session,
    customer_limit: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Scores eligible customers in batch via the existing XGBoost pipeline,
    persists predictions, and transitions the campaign to 'active'.
    """
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaign with ID {campaign_id} not found.")

    query = db.query(Customer).filter(
        (Customer.campaign_id == campaign_id) | (Customer.campaign_id.is_(None))
    )
    if customer_limit and customer_limit > 0:
        query = query.limit(customer_limit)
    customers: List[Customer] = query.all()

    if not customers:
        raise ValueError("No eligible customers available in the database to prioritize.")

    scored_results = batch_score_customers(customers, campaign_id=campaign_id)

    db.query(Prediction).filter_by(campaign_id=campaign_id).delete()

    priority_counts = {"High": 0, "Medium": 0, "Low": 0}
    total_prob = 0.0

    for item in scored_results:
        pred = Prediction(
            customer_id=item["customer_id"],
            campaign_id=campaign_id,
            model_used=item["model_used"],
            scenario=item["scenario"],
            subscription_probability=item["subscription_probability"],
            priority=item["priority"],
            predicted_outcome=item["predicted_outcome"],
            missing_features_count=item["missing_features_count"],
        )
        db.add(pred)
        priority_counts[item["priority"]] = priority_counts.get(item["priority"], 0) + 1
        total_prob += item["subscription_probability"]

    campaign.status = "active"
    db.commit()
    db.refresh(campaign)

    saved_predictions_count = db.query(Prediction).filter_by(campaign_id=campaign_id).count()
    avg_prob = round(total_prob / len(scored_results), 4) if scored_results else 0.0
    top_preview = get_campaign_prioritized_customers(campaign_id, db, limit=5)

    return {
        "campaign": campaign.to_dict(),
        "total_eligible_customers": len(customers),
        "total_customers_scored": len(scored_results),
        "saved_predictions_count": saved_predictions_count,
        "priority_breakdown": priority_counts,
        "average_subscription_probability": avg_prob,
        "average_subscription_percentage": round(avg_prob * 100, 2),
        "top_prioritized_preview": top_preview,
    }


def get_campaign_prioritized_customers(
    campaign_id: int,
    db: Session,
    priority_filter: Optional[str] = None,
    limit: Optional[int] = None,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
    return_metadata: bool = False,
) -> Any:
    """
    Retrieves ranked customers for a campaign, ordered by subscription probability descending.
    Supports both simple limit slicing and server-side pagination.
    """
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    campaign_name = campaign.name if campaign else None

    query = (
        db.query(Prediction, Customer, Assignment, User)
        .join(Customer, Prediction.customer_id == Customer.id)
        .outerjoin(
            Assignment,
            (Assignment.customer_id == Customer.id) & (Assignment.campaign_id == Prediction.campaign_id),
        )
        .outerjoin(User, Assignment.agent_id == User.id)
        .filter(Prediction.campaign_id == campaign_id)
    )

    if priority_filter and priority_filter in ["High", "Medium", "Low"]:
        query = query.filter(Prediction.priority == priority_filter)

    total_count = query.count()
    query = query.order_by(desc(Prediction.subscription_probability))

    effective_page = max(1, page) if page else 1
    if page_size and page_size > 0:
        query = query.offset((effective_page - 1) * page_size).limit(page_size)
    elif limit and limit > 0:
        query = query.limit(limit)

    records = query.all()

    start_rank = ((effective_page - 1) * (page_size or 0)) + 1 if page else 1
    output = []
    for rank_idx, (pred, cust, assign, agent) in enumerate(records):
        output.append({
            "rank": start_rank + rank_idx,
            "prediction_id": pred.id,
            "campaign_id": pred.campaign_id,
            "campaign_name": campaign_name,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "customer_job": cust.job,
            "customer_age": cust.age,
            "subscription_probability": pred.subscription_probability,
            "subscription_percentage": round(pred.subscription_probability * 100, 2),
            "priority": pred.priority,
            "predicted_outcome": pred.predicted_outcome,
            "model_used": pred.model_used,
            "scenario": pred.scenario,
            "missing_features_count": pred.missing_features_count,
            "assignment_id": assign.id if assign else None,
            "assigned_agent_id": agent.id if agent else None,
            "assigned_agent_name": agent.full_name if agent else None,
            "assignment_status": assign.status if assign else "unassigned",
        })

    if return_metadata:
        effective_page_size = page_size or limit or (total_count if total_count > 0 else 1)
        total_pages = math.ceil(total_count / effective_page_size) if effective_page_size > 0 else 1
        return {
            "total_count": total_count,
            "page": effective_page,
            "page_size": effective_page_size,
            "total_pages": max(1, total_pages),
            "customers": output,
        }

    return output
