"""
Operational Analytics & KPI Service for CampaignIQ
PS-8 Banking Call Center Intelligence System

Calculates live, database-driven metrics for:
1. Team Leader Control Center (KPI cards, agent performance, conversion rates, Needs Attention queue)
2. Calling Agent Workspace (personal metrics, daily progress, recent history)
No fake or hardcoded values; all computed from real relational tables.
"""

from datetime import datetime, timedelta
from typing import Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, select

from models import User, Customer, Campaign, Prediction, Assignment, CallLog, FollowUp, utc_now
from campaign_service import compute_campaign_performance


def get_team_leader_analytics(db: Session, campaign_id: int = None) -> Dict[str, Any]:
    """
    Computes real-time operational KPIs for the Team Leader Dashboard.
    Supports global view or filtering by campaign.
    """
    now = utc_now()

    # 1. Base query filters
    assign_query = db.query(Assignment)
    call_query = db.query(CallLog)
    pred_query = db.query(Prediction)
    fu_query = db.query(FollowUp)

    if campaign_id:
        assign_query = assign_query.filter(Assignment.campaign_id == campaign_id)
        call_query = call_query.filter(CallLog.campaign_id == campaign_id)
        pred_query = pred_query.filter(Prediction.campaign_id == campaign_id)
        fu_query = fu_query.filter(FollowUp.campaign_id == campaign_id)

    # 2. KPI Metrics
    total_pool = db.query(Customer).count()
    customers_scored = pred_query.count()
    campaign_obj = db.query(Campaign).filter_by(id=campaign_id).first() if campaign_id else None
    target_calls = campaign_obj.target_calls if campaign_obj else 0

    active_campaigns = db.query(Campaign).filter(Campaign.status == "active").count()
    total_campaigns = db.query(Campaign).count()

    if campaign_id and campaign_obj:
        camp_perf_single = compute_campaign_performance(campaign_obj, db)
        total_customers = camp_perf_single["total_customers"]
        assigned_distinct = camp_perf_single["assigned_customers"]
        unassigned_customers = max(0, total_customers - assigned_distinct)
    else:
        total_customers = total_pool
        assigned_distinct = db.query(func.count(func.distinct(Assignment.customer_id))).scalar() or 0
        unassigned_customers = max(0, total_pool - assigned_distinct)

    total_assigned = assign_query.count()
    calls_completed = call_query.count()
    pending_calls = assign_query.filter(Assignment.status == "pending").count()
    in_progress_calls = assign_query.filter(Assignment.status == "in_progress").count()

    successful_subscriptions = (
        call_query.filter(CallLog.call_outcome == "Subscribed").count()
    )

    conversion_rate = (
        round((successful_subscriptions / calls_completed) * 100, 2)
        if calls_completed > 0 else 0.0
    )

    target_progress = (
        round((calls_completed / target_calls) * 100, 1)
        if target_calls > 0 else 0.0
    )

    # Overdue and pending follow-ups
    pending_followups = fu_query.filter(FollowUp.status == "pending").count()
    overdue_followups = (
        fu_query.filter(
            FollowUp.status == "pending",
            FollowUp.scheduled_date < now
        ).count()
    )

    # High priority metrics (scoped by campaign if specified)
    if campaign_id:
        called_cust_ids = select(CallLog.customer_id).filter(CallLog.campaign_id == campaign_id)
    else:
        called_cust_ids = select(CallLog.customer_id)

    high_priority_leads = pred_query.filter(Prediction.priority == "High").count()
    high_priority_remaining = (
        pred_query.filter(
            Prediction.priority == "High",
            ~Prediction.customer_id.in_(called_cust_ids)
        ).count()
    )

    # 2b. Priority Distribution (from Prediction records)
    priority_distribution = {
        "High": pred_query.filter(Prediction.priority == "High").count(),
        "Medium": pred_query.filter(Prediction.priority == "Medium").count(),
        "Low": pred_query.filter(Prediction.priority == "Low").count(),
    }

    # 3. Call Outcome Distribution
    outcome_counts = {}
    valid_outcomes = ["Interested", "Not Interested", "Unreachable", "Follow-up Required", "Subscribed"]
    for outcome in valid_outcomes:
        count = call_query.filter(CallLog.call_outcome == outcome).count()
        outcome_counts[outcome] = count

    # 4. Agent Performance & Workload Table (strictly filtered by campaign when specified)
    agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()
    agent_performance = []
    for agent in agents:
        agent_assign_q = db.query(Assignment).filter_by(agent_id=agent.id)
        agent_call_q = db.query(CallLog).filter_by(agent_id=agent.id)
        if campaign_id:
            agent_assign_q = agent_assign_q.filter(Assignment.campaign_id == campaign_id)
            agent_call_q = agent_call_q.filter(CallLog.campaign_id == campaign_id)

        agent_assigned = agent_assign_q.count()
        agent_calls = agent_call_q.count()
        agent_pending = agent_assign_q.filter(Assignment.status == "pending").count()
        agent_in_prog = agent_assign_q.filter(Assignment.status == "in_progress").count()
        agent_subs = agent_call_q.filter(CallLog.call_outcome == "Subscribed").count()
        agent_conv = round((agent_subs / agent_calls) * 100, 2) if agent_calls > 0 else 0.0

        global_active_load = (
            db.query(Assignment)
            .filter(Assignment.agent_id == agent.id, Assignment.status.in_(["pending", "in_progress"]))
            .count()
        )
        max_cap = agent.max_capacity if (agent.max_capacity and agent.max_capacity > 0) else 50

        agent_performance.append({
            "agent_id": agent.id,
            "agent_name": agent.full_name,
            "username": agent.username,
            "is_active": agent.is_active,
            "max_capacity": max_cap,
            "active_workload": global_active_load,
            "available_capacity": max(0, max_cap - global_active_load) if agent.is_active else 0,
            "total_assigned": agent_assigned,
            "calls_completed": agent_calls,
            "pending_queue": agent_pending,
            "in_progress_queue": agent_in_prog,
            "successful_subscriptions": agent_subs,
            "conversion_rate": agent_conv
        })

    # 5. Needs Attention Items
    needs_attention = []

    overdue_records = (
        fu_query.filter(
            FollowUp.status == "pending",
            FollowUp.scheduled_date < now
        ).limit(5).all()
    )
    for rec in overdue_records:
        cust = db.query(Customer).filter_by(id=rec.customer_id).first()
        agent = db.query(User).filter_by(id=rec.agent_id).first()
        needs_attention.append({
            "type": "overdue_followup",
            "severity": "high",
            "message": f"Overdue callback with {cust.name if cust else 'Customer'} assigned to {agent.full_name if agent else 'Agent'}.",
            "due_date": rec.scheduled_date.isoformat(),
            "customer_id": rec.customer_id,
            "agent_id": rec.agent_id
        })

    if total_assigned < total_customers and high_priority_remaining > 0:
        needs_attention.append({
            "type": "unassigned_high_priority",
            "severity": "medium",
            "message": f"{high_priority_remaining} high-priority customers remain unassigned or uncontacted in the active campaign.",
            "count": high_priority_remaining
        })

    for a in agent_performance:
        if a["is_active"] and a["pending_queue"] > 15:
            needs_attention.append({
                "type": "workload_imbalance",
                "severity": "warning",
                "message": f"Agent {a['agent_name']} has an elevated queue of {a['pending_queue']} pending calls.",
                "agent_id": a["agent_id"]
            })

    # 6. Campaign Performance & Recent Campaign Activities
    if campaign_id and campaign_obj:
        campaigns_list = [campaign_obj]
    else:
        campaigns_list = db.query(Campaign).order_by(desc(Campaign.updated_at), desc(Campaign.id)).all()

    campaign_performance = [compute_campaign_performance(c, db) for c in campaigns_list]
    if not campaign_id:
        # Prioritize campaigns with actual calling/subscription activity, then active/recent campaigns
        campaign_performance.sort(
            key=lambda c: (
                1 if c["completed_calls"] > 0 else 0,
                c["completed_calls"],
                c["successful_subscriptions"],
                c["assigned_customers"],
                1 if c["status"] == "active" else 0,
                c["updated_at"] or "",
                c["id"],
            ),
            reverse=True,
        )
        campaign_performance = campaign_performance[:10]

    # 7. Recent Call Activities
    recent_call_rows = (
        call_query.join(Customer, CallLog.customer_id == Customer.id)
        .join(User, CallLog.agent_id == User.id)
        .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
        .with_entities(CallLog, Customer, User, Campaign.name)
        .order_by(desc(CallLog.called_at), desc(CallLog.id))
        .limit(5)
        .all()
    )
    recent_calls = []
    for log, cust, agent, camp_name in recent_call_rows:
        recent_calls.append({
            "id": log.id,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "agent_id": agent.id,
            "agent_name": agent.full_name,
            "campaign_id": log.campaign_id,
            "campaign_name": camp_name,
            "call_outcome": log.call_outcome,
            "duration_seconds": log.duration_seconds,
            "remarks": log.remarks,
            "called_at": log.called_at.isoformat() if log.called_at else None
        })

    # 8. Customer Summary Card Data (scoped by campaign if filtered)
    if campaign_id:
        prioritized_distinct = db.query(func.count(func.distinct(Prediction.customer_id))).filter(Prediction.campaign_id == campaign_id).scalar() or 0
        recent_customers_count = db.query(Customer).filter(Customer.campaign_id == campaign_id, Customer.created_at >= (now - timedelta(days=7))).count()
    else:
        prioritized_distinct = db.query(func.count(func.distinct(Prediction.customer_id))).scalar() or 0
        recent_customers_count = db.query(Customer).filter(Customer.created_at >= (now - timedelta(days=7))).count()

    customer_summary = {
        "total_customers": total_customers,
        "prioritized_customers": prioritized_distinct,
        "assigned_customers": assigned_distinct,
        "unassigned_customers": unassigned_customers,
        "new_customers_7d": recent_customers_count
    }

    return {
        "kpis": {
            "total_customers": total_customers,
            "customers_scored": customers_scored,
            "total_predictions": customers_scored,
            "total_pool": total_pool,
            "active_campaigns": active_campaigns,
            "total_campaigns": total_campaigns,
            "total_assigned": total_assigned,
            "assigned_customers": assigned_distinct,
            "unassigned_customers": unassigned_customers,
            "calls_completed": calls_completed,
            "target_calls": target_calls,
            "target_progress": target_progress,
            "pending_calls": pending_calls,
            "in_progress_calls": in_progress_calls,
            "successful_subscriptions": successful_subscriptions,
            "conversion_rate": conversion_rate,
            "pending_followups": pending_followups,
            "overdue_followups": overdue_followups,
            "high_priority_leads": high_priority_leads,
            "high_priority_customers": priority_distribution["High"],
            "medium_priority_customers": priority_distribution["Medium"],
            "low_priority_customers": priority_distribution["Low"],
            "high_priority_remaining": high_priority_remaining
        },
        "priority_distribution": priority_distribution,
        "outcome_distribution": outcome_counts,
        "agent_performance": agent_performance,
        "agent_workload": agent_performance,
        "campaign_performance": campaign_performance,
        "recent_calls": recent_calls,
        "customer_summary": customer_summary,
        "needs_attention": needs_attention
    }


def get_agent_personal_analytics(agent_id: int, db: Session) -> Dict[str, Any]:
    """
    Computes personal metrics and calling history for a Calling Agent.
    """
    total_assigned = db.query(Assignment).filter_by(agent_id=agent_id).count()
    pending_queue = db.query(Assignment).filter_by(agent_id=agent_id, status="pending").count()
    in_progress = db.query(Assignment).filter_by(agent_id=agent_id, status="in_progress").count()
    calls_completed = db.query(CallLog).filter_by(agent_id=agent_id).count()

    successful_subscriptions = (
        db.query(CallLog)
        .filter_by(agent_id=agent_id, call_outcome="Subscribed")
        .count()
    )

    conversion_rate = (
        round((successful_subscriptions / calls_completed) * 100, 2)
        if calls_completed > 0 else 0.0
    )

    followups_due = (
        db.query(FollowUp)
        .filter_by(agent_id=agent_id, status="pending")
        .count()
    )

    # Recent call logs
    recent_logs = (
        db.query(CallLog, Customer, Campaign.name)
        .join(Customer, CallLog.customer_id == Customer.id)
        .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
        .filter(CallLog.agent_id == agent_id)
        .order_by(desc(CallLog.called_at))
        .limit(10)
        .all()
    )

    history = []
    for log, cust, camp_name in recent_logs:
        history.append({
            "call_id": log.id,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "campaign_id": log.campaign_id,
            "campaign_name": camp_name,
            "call_outcome": log.call_outcome,
            "duration_seconds": log.duration_seconds,
            "remarks": log.remarks,
            "called_at": log.called_at.isoformat() if log.called_at else None
        })

    return {
        "personal_kpis": {
            "total_assigned": total_assigned,
            "pending_queue": pending_queue,
            "in_progress": in_progress,
            "calls_completed": calls_completed,
            "successful_subscriptions": successful_subscriptions,
            "conversion_rate": conversion_rate,
            "followups_due": followups_due
        },
        "recent_call_history": history
    }
