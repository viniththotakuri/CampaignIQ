"""
Workload Distribution & Calling Queue Service for CampaignIQ
PS-8 Banking Call Center Intelligence System

Implements:
1. Smart Workload Distribution: Fairly distributes prioritized customers
   across active calling agents based on capacity and priority (High first).
2. Assignment Preview: Allows Team Leader to preview allocation before committing.
3. Agent Queue & "Smart Next Call" recommendation algorithm.
"""

from datetime import datetime
from types import SimpleNamespace
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, select

from models import User, Customer, Campaign, Prediction, Assignment, CallLog, FollowUp, utc_now
from ml_engine import batch_score_customers


def _get_unpredicted_eligible_customers(
    campaign_id: int,
    db: Session,
    customer_ids: Optional[List[int]] = None
) -> List[Customer]:
    """
    Finds eligible customers for a campaign (belonging to this campaign or the
    unassigned global pool) who do not yet have a Prediction or Assignment in it.
    """
    pred_cids = select(Prediction.customer_id).filter_by(campaign_id=campaign_id)
    assign_cids = select(Assignment.customer_id).filter_by(campaign_id=campaign_id)

    query = db.query(Customer).filter(
        (Customer.campaign_id == campaign_id) | (Customer.campaign_id.is_(None)),
        ~Customer.id.in_(pred_cids),
        ~Customer.id.in_(assign_cids)
    )
    if customer_ids is not None:
        if not customer_ids:
            return []
        query = query.filter(Customer.id.in_(customer_ids))

    return query.order_by(Customer.id.asc()).all()


def score_unpredicted_customers_for_campaign(
    campaign_id: int,
    db: Session,
    customer_ids: Optional[List[int]] = None
) -> Tuple[List[Prediction], List[Dict[str, Any]]]:
    """
    Runs unpredicted eligible customers through the XGBoost ML pipeline and
    persists non-duplicate Prediction records (probability %, priority tier).
    """
    unpredicted = _get_unpredicted_eligible_customers(
        campaign_id=campaign_id, db=db, customer_ids=customer_ids
    )
    if not unpredicted:
        return [], []

    scored_items, failures = batch_score_customers(
        unpredicted, campaign_id=campaign_id, return_failures=True
    )
    existing_pred_ids = {
        row[0]
        for row in db.query(Prediction.customer_id).filter_by(campaign_id=campaign_id).all()
    }
    created_preds: List[Prediction] = []
    for item in scored_items:
        cid = item["customer_id"]
        if cid in existing_pred_ids:
            continue
        existing_pred_ids.add(cid)
        pred = Prediction(
            customer_id=cid,
            campaign_id=campaign_id,
            model_used=item["model_used"],
            scenario=item["scenario"],
            subscription_probability=item["subscription_probability"],
            priority=item["priority"],
            predicted_outcome=item["predicted_outcome"],
            missing_features_count=item["missing_features_count"]
        )
        db.add(pred)
        created_preds.append(pred)

    if created_preds:
        db.flush()
    return created_preds, failures


def _get_agent_workloads(
    db: Session,
    agent_ids: Optional[List[int]] = None,
    include_inactive: bool = False
) -> List[Dict[str, Any]]:
    """
    Retrieves calling agents with their live active workload (pending + in_progress)
    and capacity limits.
    """
    query = db.query(User).filter_by(role="agent")
    if not include_inactive:
        query = query.filter(User.is_active == True)
    if agent_ids:
        query = query.filter(User.id.in_(agent_ids))

    agents = query.order_by(User.id.asc()).all()
    workloads = []
    for agent in agents:
        pending_cnt = db.query(Assignment).filter_by(agent_id=agent.id, status="pending").count()
        in_prog_cnt = db.query(Assignment).filter_by(agent_id=agent.id, status="in_progress").count()
        completed_cnt = db.query(Assignment).filter_by(agent_id=agent.id, status="completed").count()
        active_load = pending_cnt + in_prog_cnt
        cap = agent.max_capacity if (agent.max_capacity and agent.max_capacity > 0) else 50
        workloads.append({
            "agent": agent,
            "agent_id": agent.id,
            "agent_name": agent.full_name,
            "username": agent.username,
            "is_active": agent.is_active,
            "pending_load": pending_cnt,
            "in_progress_load": in_prog_cnt,
            "completed_load": completed_cnt,
            "active_workload": active_load,
            "max_capacity": cap,
            "remaining_capacity": max(0, cap - active_load) if agent.is_active else 0,
        })
    return workloads


def _simulate_balanced_allocation(
    unassigned_preds: List[Prediction],
    agent_workloads: List[Dict[str, Any]],
    max_per_agent: Optional[int] = None
) -> Dict[str, Any]:
    """
    Core least-loaded balanced allocation algorithm:
    - Respects active agents and remaining capacity (max_capacity - active_workload).
    - Respects optional max_per_agent cap for the current distribution run.
    - Balances across agents by picking the eligible agent with the lowest
      (current_active_workload, assigned_in_run, agent_id) for each prioritized lead.
    """
    state_by_agent = {}
    for w in agent_workloads:
        state_by_agent[w["agent_id"]] = {
            "agent_id": w["agent_id"],
            "agent_name": w["agent_name"],
            "username": w["username"],
            "current_pending_load": w["pending_load"],
            "current_active_workload": w["active_workload"],
            "max_capacity": w["max_capacity"],
            "remaining_capacity": w["remaining_capacity"],
            "simulated_total": 0,
            "high_priority": 0,
            "medium_priority": 0,
            "low_priority": 0,
        }

    allocations = []  # List of (Prediction, chosen_agent_id)
    for pred in unassigned_preds:
        eligible = [
            s for s in state_by_agent.values()
            if (s["current_active_workload"] + s["simulated_total"]) < s["max_capacity"]
            and (not max_per_agent or max_per_agent <= 0 or s["simulated_total"] < max_per_agent)
        ]
        if not eligible:
            break

        # Least-loaded balancing: pick agent with smallest total active load
        eligible.sort(
            key=lambda s: (
                s["current_active_workload"] + s["simulated_total"],
                s["simulated_total"],
                s["agent_id"]
            )
        )
        chosen = eligible[0]
        chosen["simulated_total"] += 1
        if pred.priority == "High":
            chosen["high_priority"] += 1
        elif pred.priority == "Medium":
            chosen["medium_priority"] += 1
        else:
            chosen["low_priority"] += 1
        allocations.append((pred, chosen["agent_id"]))

    return {
        "allocations": allocations,
        "agent_states": list(state_by_agent.values()),
    }


def preview_workload_distribution(
    campaign_id: int,
    db: Session,
    agent_ids: Optional[List[int]] = None,
    max_per_agent: Optional[int] = None
) -> Dict[str, Any]:
    """
    Simulates balanced assignment distribution without committing changes to the database.
    Shows the Team Leader how many High, Medium, and Low priority customers each agent will get.
    """
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaign with ID {campaign_id} not found.")

    agent_workloads = _get_agent_workloads(db, agent_ids=agent_ids, include_inactive=False)
    if not agent_workloads:
        raise ValueError("No active calling agents available for assignment.")

    assigned_select = (
        select(Assignment.customer_id)
        .filter_by(campaign_id=campaign_id)
    )

    unassigned_predictions: List[Any] = list(
        db.query(Prediction)
        .filter(
            Prediction.campaign_id == campaign_id,
            ~Prediction.customer_id.in_(assigned_select)
        )
        .order_by(desc(Prediction.subscription_probability))
        .all()
    )

    # Also score any unassigned eligible customers who don't have a prediction yet (in-memory only)
    unpredicted_customers = _get_unpredicted_eligible_customers(campaign_id=campaign_id, db=db)
    predictions_to_generate = 0
    if unpredicted_customers:
        scored_items = batch_score_customers(unpredicted_customers, campaign_id=campaign_id)
        predictions_to_generate = len(scored_items)
        for item in scored_items:
            unassigned_predictions.append(
                SimpleNamespace(
                    customer_id=item["customer_id"],
                    priority=item["priority"],
                    subscription_probability=item["subscription_probability"]
                )
            )

    priority_rank = {"High": 1, "Medium": 2, "Low": 3}
    unassigned_predictions.sort(
        key=lambda p: (priority_rank.get(p.priority, 99), -p.subscription_probability)
    )

    sim = _simulate_balanced_allocation(unassigned_predictions, agent_workloads, max_per_agent=max_per_agent)
    assigned_count = len(sim["allocations"])
    total_available = len(unassigned_predictions)

    return {
        "campaign_id": campaign_id,
        "campaign_name": campaign.name,
        "total_unassigned_available": total_available,
        "predictions_to_generate": predictions_to_generate,
        "total_to_assign": assigned_count,
        "remaining_unassigned": total_available - assigned_count,
        "agent_distributions": sim["agent_states"]
    }


def assign_customers_balanced(
    campaign_id: int,
    db: Session,
    customer_ids: Optional[List[int]] = None,
    agent_ids: Optional[List[int]] = None,
    max_per_agent: Optional[int] = None,
    allow_empty_or_no_capacity: bool = False,
    score_unpredicted: bool = True
) -> Dict[str, Any]:
    """
    Commits balanced workload distribution to the database:
    - Optionally scores any unassigned eligible customers lacking ML predictions first.
    - Preserves all existing assignments (never duplicates (campaign_id, customer_id)).
    - Assigns only to active agents with available capacity.
    - Balances workload across agents by least active workload.
    """
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaign with ID {campaign_id} not found.")

    predictions_created = 0
    if score_unpredicted:
        created_preds, _ = score_unpredicted_customers_for_campaign(
            campaign_id=campaign_id, db=db, customer_ids=customer_ids
        )
        predictions_created = len(created_preds)
        if predictions_created > 0:
            db.commit()

    agent_workloads = _get_agent_workloads(db, agent_ids=agent_ids, include_inactive=False)
    if not agent_workloads:
        if allow_empty_or_no_capacity:
            awaiting = db.query(Prediction).filter_by(campaign_id=campaign_id).count() - db.query(Assignment).filter_by(campaign_id=campaign_id).count()
            return {
                "status": "success",
                "campaign_id": campaign_id,
                "total_assignments_created": 0,
                "total_assigned": db.query(Assignment).filter_by(campaign_id=campaign_id).count(),
                "awaiting_assignment": max(0, awaiting),
                "assignments": [],
                "agent_summary": [],
                "note": "No active calling agents available; customers remain awaiting assignment."
            }
        raise ValueError("No active calling agents available for assignment.")

    assigned_select = (
        select(Assignment.customer_id)
        .filter_by(campaign_id=campaign_id)
    )

    pred_query = (
        db.query(Prediction)
        .filter(
            Prediction.campaign_id == campaign_id,
            ~Prediction.customer_id.in_(assigned_select)
        )
    )
    if customer_ids is not None:
        if not customer_ids:
            pred_query = pred_query.filter(Prediction.customer_id == -1)
        else:
            pred_query = pred_query.filter(Prediction.customer_id.in_(customer_ids))

    unassigned = pred_query.order_by(desc(Prediction.subscription_probability)).all()
    priority_rank = {"High": 1, "Medium": 2, "Low": 3}
    unassigned.sort(
        key=lambda p: (priority_rank.get(p.priority, 99), -p.subscription_probability)
    )

    if not unassigned:
        if allow_empty_or_no_capacity:
            total_assigned = db.query(Assignment).filter_by(campaign_id=campaign_id).count()
            total_pred = db.query(Prediction).filter_by(campaign_id=campaign_id).count()
            return {
                "status": "success",
                "campaign_id": campaign_id,
                "total_assignments_created": 0,
                "total_assigned": total_assigned,
                "awaiting_assignment": max(0, total_pred - total_assigned),
                "assignments": [],
                "agent_summary": [],
                "note": "No unassigned prioritized customers to assign."
            }
        raise ValueError("All prioritized customers for this campaign are already assigned.")

    sim = _simulate_balanced_allocation(unassigned, agent_workloads, max_per_agent=max_per_agent)
    allocations = sim["allocations"]
    agent_name_map = {w["agent_id"]: w["agent_name"] for w in agent_workloads}
    created_records = []
    assigned_per_agent = {w["agent_id"]: 0 for w in agent_workloads}

    for pred, chosen_agent_id in allocations:
        # Guard against duplicate assignment
        exists = (
            db.query(Assignment)
            .filter_by(campaign_id=campaign_id, customer_id=pred.customer_id)
            .first()
        )
        if exists:
            continue

        assignment = Assignment(
            campaign_id=campaign_id,
            customer_id=pred.customer_id,
            agent_id=chosen_agent_id,
            status="pending",
            priority=pred.priority,
            assigned_at=utc_now()
        )
        db.add(assignment)
        db.flush()
        assigned_per_agent[chosen_agent_id] = assigned_per_agent.get(chosen_agent_id, 0) + 1
        d = assignment.to_dict()
        d["agent_name"] = agent_name_map.get(chosen_agent_id)
        created_records.append(d)

    db.commit()

    total_assigned = db.query(Assignment).filter_by(campaign_id=campaign_id).count()
    total_pred = db.query(Prediction).filter_by(campaign_id=campaign_id).count()
    awaiting = max(0, total_pred - total_assigned)

    updated_workloads = _get_agent_workloads(db, agent_ids=agent_ids, include_inactive=False)
    agent_summary = []
    for w in updated_workloads:
        aid = w["agent_id"]
        camp_assigned = db.query(Assignment).filter_by(campaign_id=campaign_id, agent_id=aid).count()
        agent_summary.append({
            "agent_id": aid,
            "agent_name": w["agent_name"],
            "assigned_in_this_run": assigned_per_agent.get(aid, 0),
            "campaign_assigned": camp_assigned,
            "total_pending_queue": w["pending_load"],
            "active_workload": w["active_workload"],
            "max_capacity": w["max_capacity"],
            "remaining_capacity": w["remaining_capacity"],
        })

    note = None
    if len(created_records) < len(unassigned):
        note = "Some customers remain awaiting assignment because active agents reached capacity."

    return {
        "status": "success",
        "campaign_id": campaign_id,
        "predictions_created": predictions_created,
        "total_assignments_created": len(created_records),
        "total_assigned": total_assigned,
        "awaiting_assignment": awaiting,
        "assignments": created_records,
        "agent_summary": agent_summary,
        "note": note
    }


def score_and_assign_unassigned_customers(
    db: Session,
    campaign_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    Finds customers who are currently unassigned (globally across all campaigns if
    campaign_id is omitted, or unassigned in the selected active campaign), passes any
    unpredicted ones through the XGBoost ML pipeline to get their subscription percentage
    and priority, saves Predictions, and assigns them to active agents using workload balancing.
    """
    if campaign_id is not None:
        campaign = db.query(Campaign).filter_by(id=campaign_id).first()
        if not campaign:
            raise ValueError(f"Campaign with ID {campaign_id} not found.")
        if campaign.status != "active":
            raise ValueError(f"Campaign '{campaign.name}' must be active to score and assign customers.")
        target_cids = [
            c.id for c in db.query(Customer).filter(
                (Customer.campaign_id == campaign_id) | (Customer.campaign_id.is_(None)),
                ~Customer.id.in_(select(Assignment.customer_id).filter_by(campaign_id=campaign_id))
            ).all()
        ]
    else:
        campaign = (
            db.query(Campaign)
            .filter_by(status="active")
            .order_by(Campaign.id.asc())
            .first()
        )
        if not campaign:
            raise ValueError("No active campaign found. Please create or activate a campaign first.")
        campaign_id = campaign.id
        assigned_anywhere = select(Assignment.customer_id)
        target_cids = [
            c.id for c in db.query(Customer).filter(
                (Customer.campaign_id == campaign_id) | (Customer.campaign_id.is_(None)),
                ~Customer.id.in_(assigned_anywhere)
            ).all()
        ]

    if not target_cids:
        return {
            "status": "success",
            "campaign_id": campaign_id,
            "campaign_name": campaign.name,
            "customers_found": 0,
            "predictions_created": 0,
            "total_assignments_created": 0,
            "awaiting_assignment": 0,
            "scored_customers": [],
            "agent_summary": [],
            "message": "No unassigned customers found."
        }

    result = assign_customers_balanced(
        campaign_id=campaign_id,
        db=db,
        customer_ids=target_cids,
        allow_empty_or_no_capacity=True,
        score_unpredicted=True
    )

    # Build enriched summary for each processed customer
    preds_map = {
        p.customer_id: p
        for p in db.query(Prediction).filter(
            Prediction.campaign_id == campaign_id,
            Prediction.customer_id.in_(target_cids)
        ).all()
    }
    assigns_map = {
        a.customer_id: (a, ag.full_name)
        for a, ag in db.query(Assignment, User)
        .join(User, Assignment.agent_id == User.id)
        .filter(
            Assignment.campaign_id == campaign_id,
            Assignment.customer_id.in_(target_cids)
        ).all()
    }
    custs = db.query(Customer).filter(Customer.id.in_(target_cids)).all()
    scored_customers = []
    for cust in custs:
        p = preds_map.get(cust.id)
        a_info = assigns_map.get(cust.id)
        scored_customers.append({
            "customer_id": cust.id,
            "customer_name": cust.name,
            "subscription_probability": p.subscription_probability if p else None,
            "subscription_percentage": round(p.subscription_probability * 100, 2) if p else None,
            "priority": p.priority if p else None,
            "model_used": p.model_used if p else None,
            "assigned_agent_id": a_info[0].agent_id if a_info else None,
            "assigned_agent_name": a_info[1] if a_info else None,
        })

    return {
        "status": "success",
        "campaign_id": campaign_id,
        "campaign_name": campaign.name,
        "customers_found": len(target_cids),
        "predictions_created": result.get("predictions_created", 0),
        "total_assignments_created": result.get("total_assignments_created", 0),
        "awaiting_assignment": result.get("awaiting_assignment", 0),
        "scored_customers": scored_customers,
        "agent_summary": result.get("agent_summary", []),
        "note": result.get("note")
    }


def execute_workload_distribution(
    campaign_id: int,
    db: Session,
    agent_ids: Optional[List[int]] = None,
    max_per_agent: Optional[int] = None
) -> Dict[str, Any]:
    """Commits balanced workload distribution across active agents."""
    return assign_customers_balanced(
        campaign_id=campaign_id,
        db=db,
        customer_ids=None,
        agent_ids=agent_ids,
        max_per_agent=max_per_agent,
        allow_empty_or_no_capacity=False
    )


def auto_assign_customers_for_campaign(
    campaign_id: int,
    customer_ids: List[int],
    db: Session
) -> Dict[str, Any]:
    """
    Automatically assigns newly predicted customers to active agents using
    workload balancing and capacity limits without failing if no agent has capacity.
    """
    return assign_customers_balanced(
        campaign_id=campaign_id,
        db=db,
        customer_ids=customer_ids,
        agent_ids=None,
        max_per_agent=None,
        allow_empty_or_no_capacity=True
    )


def reassign_customer_assignment(
    assignment_id: int,
    new_agent_id: int,
    db: Session
) -> Dict[str, Any]:
    """
    Allows the Team Leader to manually reassign a customer assignment to another active agent.
    """
    assignment = db.query(Assignment).filter_by(id=assignment_id).first()
    if not assignment:
        raise ValueError(f"Assignment with ID {assignment_id} not found.")

    if assignment.status == "completed":
        raise ValueError("Completed assignments cannot be reassigned.")

    new_agent = db.query(User).filter_by(id=new_agent_id, role="agent").first()
    if not new_agent:
        raise ValueError(f"Agent with ID {new_agent_id} not found.")

    if not new_agent.is_active:
        raise ValueError(f"Cannot assign customer to inactive agent '{new_agent.full_name}'.")

    if assignment.agent_id == new_agent_id:
        raise ValueError("Customer is already assigned to this agent.")

    assignment.agent_id = new_agent_id
    assignment.assigned_at = utc_now()
    db.commit()
    db.refresh(assignment)

    res = assignment.to_dict()
    res["agent_name"] = new_agent.full_name
    return res


def get_agent_calling_queue(
    agent_id: int,
    db: Session,
    status_filter: Optional[str] = "pending",
    campaign_id: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Returns the agent's personalized calling queue with campaign context,
    ML prediction probability, previous call history, and follow-up details.
    Orders by High Priority first, then by subscription probability descending.
    """
    query = (
        db.query(Assignment, Customer, Prediction, Campaign)
        .join(Customer, Assignment.customer_id == Customer.id)
        .join(Campaign, Assignment.campaign_id == Campaign.id)
        .outerjoin(
            Prediction,
            (Prediction.customer_id == Customer.id) & (Prediction.campaign_id == Assignment.campaign_id)
        )
        .filter(Assignment.agent_id == agent_id)
    )

    if campaign_id:
        query = query.filter(Assignment.campaign_id == campaign_id)

    if status_filter and status_filter != "all":
        query = query.filter(Assignment.status == status_filter)

    records = query.all()

    # Sort queue: High priority first, then descending probability
    priority_rank = {"High": 1, "Medium": 2, "Low": 3}
    records.sort(
        key=lambda r: (
            priority_rank.get(r[0].priority, 99),
            -(r[2].subscription_probability if r[2] else 0.0)
        )
    )

    customer_ids = list({cust.id for _, cust, _, _ in records})
    calls_by_customer: Dict[int, List[Dict[str, Any]]] = {}
    followups_by_pair: Dict[tuple, Dict[str, Any]] = {}

    if customer_ids:
        call_rows = (
            db.query(CallLog, User, Campaign)
            .join(User, CallLog.agent_id == User.id)
            .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
            .filter(CallLog.customer_id.in_(customer_ids))
            .order_by(desc(CallLog.called_at), desc(CallLog.id))
            .all()
        )
        for log, agent_u, camp in call_rows:
            calls_by_customer.setdefault(log.customer_id, []).append({
                "id": log.id,
                "campaign_id": log.campaign_id,
                "campaign_name": camp.name if camp else None,
                "agent_id": log.agent_id,
                "agent_name": agent_u.full_name,
                "call_outcome": log.call_outcome,
                "duration_seconds": log.duration_seconds,
                "remarks": log.remarks,
                "called_at": log.called_at.isoformat() if log.called_at else None,
            })

        fu_rows = (
            db.query(FollowUp)
            .filter(FollowUp.customer_id.in_(customer_ids))
            .order_by(FollowUp.scheduled_date.asc())
            .all()
        )
        for fu in fu_rows:
            pair = (fu.customer_id, fu.campaign_id)
            if fu.status == "pending" or pair not in followups_by_pair:
                if pair not in followups_by_pair or followups_by_pair[pair]["status"] != "pending":
                    followups_by_pair[pair] = fu.to_dict()

    output = []
    seen_pairs = set()
    for assign, cust, pred, camp in records:
        pair_key = (assign.campaign_id, cust.id)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        cust_calls = calls_by_customer.get(cust.id, [])
        campaign_calls = [c for c in cust_calls if c["campaign_id"] == assign.campaign_id]
        latest_call = campaign_calls[0] if campaign_calls else (cust_calls[0] if cust_calls else None)
        next_fu = followups_by_pair.get((cust.id, assign.campaign_id)) or followups_by_pair.get((cust.id, None))

        if latest_call:
            call_status = latest_call["call_outcome"]
        elif assign.status == "in_progress":
            call_status = "In Progress"
        elif assign.status == "completed":
            call_status = "Completed"
        else:
            call_status = "Not Called"

        output.append({
            "queue_position": len(output) + 1,
            "assignment_id": assign.id,
            "campaign_id": assign.campaign_id,
            "campaign_name": camp.name if camp else None,
            "campaign_product": (camp.product or "Term Deposit") if camp else "Term Deposit",
            "campaign_status": camp.status if camp else None,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "age": cust.age,
            "job": cust.job,
            "marital": cust.marital,
            "education": cust.education,
            "default": cust.default,
            "housing_loan": cust.housing,
            "personal_loan": cust.loan,
            "contact": cust.contact,
            "previous_contacts": cust.previous,
            "poutcome": cust.poutcome,
            "priority": assign.priority,
            "status": assign.status,
            "call_status": call_status,
            "calls_count": len(campaign_calls),
            "previous_calls": cust_calls[:5],
            "next_followup": next_fu,
            "subscription_probability": pred.subscription_probability if pred else None,
            "subscription_percentage": round(pred.subscription_probability * 100, 2) if pred else None,
            "assigned_at": assign.assigned_at.isoformat() if assign.assigned_at else None
        })

    return output


def get_smart_next_recommended_call(agent_id: int, db: Session) -> Optional[Dict[str, Any]]:
    """
    Smart Next Call Recommendation Engine:
    1. Checks if the agent has any pending callbacks scheduled for today or overdue.
    2. If none, selects the highest probability uncontacted customer from their assigned queue.
    """
    now = utc_now()

    # 1. Check for due / overdue follow-up callbacks
    due_followup = (
        db.query(FollowUp, Customer, Campaign, Prediction)
        .join(Customer, FollowUp.customer_id == Customer.id)
        .outerjoin(Campaign, FollowUp.campaign_id == Campaign.id)
        .outerjoin(
            Prediction,
            (Prediction.customer_id == Customer.id) & (Prediction.campaign_id == FollowUp.campaign_id)
        )
        .filter(
            FollowUp.agent_id == agent_id,
            FollowUp.status == "pending",
            FollowUp.scheduled_date <= now
        )
        .order_by(FollowUp.scheduled_date.asc())
        .first()
    )

    if due_followup:
        fu, cust, camp, pred = due_followup
        assign_q = db.query(Assignment).filter_by(agent_id=agent_id, customer_id=cust.id)
        if fu.campaign_id:
            assign_q = assign_q.filter_by(campaign_id=fu.campaign_id)
        assignment = assign_q.first()

        return {
            "recommendation_reason": "Scheduled Follow-up Due",
            "is_followup": True,
            "followup_id": fu.id,
            "scheduled_time": fu.scheduled_date.isoformat(),
            "followup_notes": fu.notes,
            "assignment_id": assignment.id if assignment else None,
            "campaign_id": fu.campaign_id,
            "campaign_name": camp.name if camp else None,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "age": cust.age,
            "job": cust.job,
            "education": cust.education,
            "priority": pred.priority if pred else (assignment.priority if assignment else "High"),
            "subscription_probability": pred.subscription_probability if pred else None,
            "subscription_percentage": round(pred.subscription_probability * 100, 2) if pred else None,
            "poutcome": cust.poutcome
        }

    # 2. Select top pending assigned customer
    pending_queue = get_agent_calling_queue(agent_id, db, status_filter="pending")
    if pending_queue:
        top_cust = pending_queue[0]
        top_cust["recommendation_reason"] = "Highest ML Propensity in Queue"
        top_cust["is_followup"] = False
        return top_cust

    return None
