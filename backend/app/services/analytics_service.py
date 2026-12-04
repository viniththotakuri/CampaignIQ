"""
Operational Analytics & KPI Service for CampaignIQ
"""

from datetime import timedelta
from typing import Any, Dict, Optional

from sqlalchemy import case, desc, func, select
from sqlalchemy.orm import Session

from ..models import Assignment, CallLog, Campaign, Customer, FollowUp, Prediction, User, utc_now
from .campaign_service import compute_campaigns_performance_batch


def get_team_leader_analytics(db: Session, campaign_id: Optional[int] = None) -> Dict[str, Any]:
    """Computes real-time operational KPIs for the Team Leader Dashboard using grouped SQL queries."""
    now = utc_now()
    seven_days_ago = now - timedelta(days=7)

    # 1. Fetch campaigns once and compute campaign_performance in a single batch
    campaigns_all = db.query(Campaign).order_by(desc(Campaign.updated_at), desc(Campaign.id)).all()
    total_campaigns = len(campaigns_all)
    active_campaigns = sum(1 for c in campaigns_all if c.status == "active")
    campaign_obj = next((c for c in campaigns_all if c.id == campaign_id), None) if campaign_id else None
    target_calls = campaign_obj.target_calls if campaign_obj else 0

    if campaign_id:
        target_campaigns = [campaign_obj] if campaign_obj else []
    else:
        target_campaigns = campaigns_all

    campaign_performance = compute_campaigns_performance_batch(target_campaigns, db)
    if not campaign_id:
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

    # 2. Customer pool & 7-day additions in 1 query
    recent_cond = (
        (Customer.campaign_id == campaign_id) & (Customer.created_at >= seven_days_ago)
        if campaign_id
        else (Customer.created_at >= seven_days_ago)
    )
    total_pool, recent_customers_count = db.query(
        func.count(Customer.id),
        func.coalesce(func.sum(case((recent_cond, 1), else_=0)), 0),
    ).one()
    total_pool = int(total_pool or 0)
    recent_customers_count = int(recent_customers_count or 0)

    # 3. Prediction KPIs & priority distribution in 1 query (+1 for uncalled high-priority count)
    pred_base = db.query(
        func.count(Prediction.id),
        func.count(func.distinct(Prediction.customer_id)),
        func.coalesce(func.sum(case((Prediction.priority == "High", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Prediction.priority == "Medium", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Prediction.priority == "Low", 1), else_=0)), 0),
    )
    if campaign_id:
        pred_base = pred_base.filter(Prediction.campaign_id == campaign_id)
    customers_scored, prioritized_distinct, high_p, med_p, low_p = pred_base.one()
    customers_scored = int(customers_scored or 0)
    prioritized_distinct = int(prioritized_distinct or 0)
    priority_distribution = {
        "High": int(high_p or 0),
        "Medium": int(med_p or 0),
        "Low": int(low_p or 0),
    }
    high_priority_leads = priority_distribution["High"]

    if high_priority_leads > 0:
        called_cust_ids = (
            select(CallLog.customer_id).filter(CallLog.campaign_id == campaign_id)
            if campaign_id
            else select(CallLog.customer_id)
        )
        hp_rem_q = db.query(func.count(Prediction.id)).filter(
            Prediction.priority == "High",
            ~Prediction.customer_id.in_(called_cust_ids),
        )
        if campaign_id:
            hp_rem_q = hp_rem_q.filter(Prediction.campaign_id == campaign_id)
        high_priority_remaining = int(hp_rem_q.scalar() or 0)
    else:
        high_priority_remaining = 0

    # 4. Assignment KPIs in 1 query
    assign_kpi_q = db.query(
        func.count(Assignment.id),
        func.count(func.distinct(Assignment.customer_id)),
        func.coalesce(func.sum(case((Assignment.status == "pending", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Assignment.status == "in_progress", 1), else_=0)), 0),
    )
    if campaign_id:
        assign_kpi_q = assign_kpi_q.filter(Assignment.campaign_id == campaign_id)
    total_assigned, assign_distinct_q, pending_calls, in_progress_calls = assign_kpi_q.one()
    total_assigned = int(total_assigned or 0)
    pending_calls = int(pending_calls or 0)
    in_progress_calls = int(in_progress_calls or 0)

    if campaign_id and campaign_obj and campaign_performance:
        camp_perf_single = campaign_performance[0]
        total_customers = camp_perf_single["total_customers"]
        assigned_distinct = camp_perf_single["assigned_customers"]
        unassigned_customers = max(0, total_customers - assigned_distinct)
    else:
        total_customers = total_pool
        assigned_distinct = int(assign_distinct_q or 0)
        unassigned_customers = max(0, total_pool - assigned_distinct)

    # 5. CallLog KPIs & outcome distribution in 1 grouped query
    call_base_q = db.query(CallLog.call_outcome, func.count(CallLog.id))
    if campaign_id:
        call_base_q = call_base_q.filter(CallLog.campaign_id == campaign_id)
    outcome_rows = call_base_q.group_by(CallLog.call_outcome).all()

    valid_outcomes = ["Interested", "Not Interested", "Unreachable", "Follow-up Required", "Subscribed"]
    outcome_counts = {outcome: 0 for outcome in valid_outcomes}
    calls_completed = 0
    for outcome_name, cnt in outcome_rows:
        cnt_int = int(cnt or 0)
        calls_completed += cnt_int
        if outcome_name in outcome_counts:
            outcome_counts[outcome_name] = cnt_int

    successful_subscriptions = outcome_counts["Subscribed"]
    conversion_rate = round((successful_subscriptions / calls_completed) * 100, 2) if calls_completed > 0 else 0.0
    target_progress = round((calls_completed / target_calls) * 100, 1) if target_calls > 0 else 0.0

    # 6. Follow-up counts in 1 query (+1 joined query only if overdue > 0)
    fu_base_q = db.query(
        func.coalesce(func.sum(case((FollowUp.status == "pending", 1), else_=0)), 0),
        func.coalesce(
            func.sum(case(((FollowUp.status == "pending") & (FollowUp.scheduled_date < now), 1), else_=0)),
            0,
        ),
    )
    if campaign_id:
        fu_base_q = fu_base_q.filter(FollowUp.campaign_id == campaign_id)
    pending_followups, overdue_followups = fu_base_q.one()
    pending_followups = int(pending_followups or 0)
    overdue_followups = int(overdue_followups or 0)

    # 7. Agent performance via 1 User query + 1 grouped Assignment query + 1 grouped CallLog query
    agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()

    assign_by_agent = {}
    if campaign_id:
        camp_cond = Assignment.campaign_id == campaign_id
        assign_agent_rows = (
            db.query(
                Assignment.agent_id,
                func.coalesce(func.sum(case((Assignment.status.in_(["pending", "in_progress"]), 1), else_=0)), 0),
                func.coalesce(func.sum(case((camp_cond, 1), else_=0)), 0),
                func.coalesce(func.sum(case((camp_cond & (Assignment.status == "pending"), 1), else_=0)), 0),
                func.coalesce(func.sum(case((camp_cond & (Assignment.status == "in_progress"), 1), else_=0)), 0),
            )
            .group_by(Assignment.agent_id)
            .all()
        )
    else:
        assign_agent_rows = (
            db.query(
                Assignment.agent_id,
                func.coalesce(func.sum(case((Assignment.status.in_(["pending", "in_progress"]), 1), else_=0)), 0),
                func.count(Assignment.id),
                func.coalesce(func.sum(case((Assignment.status == "pending", 1), else_=0)), 0),
                func.coalesce(func.sum(case((Assignment.status == "in_progress", 1), else_=0)), 0),
            )
            .group_by(Assignment.agent_id)
            .all()
        )

    for aid, g_active, c_total, c_pend, c_prog in assign_agent_rows:
        assign_by_agent[int(aid)] = (
            int(g_active or 0),
            int(c_total or 0),
            int(c_pend or 0),
            int(c_prog or 0),
        )

    call_agent_q = db.query(
        CallLog.agent_id,
        func.count(CallLog.id),
        func.coalesce(func.sum(case((CallLog.call_outcome == "Subscribed", 1), else_=0)), 0),
    )
    if campaign_id:
        call_agent_q = call_agent_q.filter(CallLog.campaign_id == campaign_id)
    calls_by_agent = {
        int(aid): (int(cnt or 0), int(subs or 0))
        for aid, cnt, subs in call_agent_q.group_by(CallLog.agent_id).all()
    }

    agent_performance = []
    for agent in agents:
        global_active_load, agent_assigned, agent_pending, agent_in_prog = assign_by_agent.get(
            agent.id, (0, 0, 0, 0)
        )
        agent_calls, agent_subs = calls_by_agent.get(agent.id, (0, 0))
        agent_conv = round((agent_subs / agent_calls) * 100, 2) if agent_calls > 0 else 0.0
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
            "conversion_rate": agent_conv,
        })

    # 8. Needs attention alerts
    needs_attention = []
    if overdue_followups > 0:
        overdue_q = (
            db.query(FollowUp, Customer.name, User.full_name)
            .outerjoin(Customer, FollowUp.customer_id == Customer.id)
            .outerjoin(User, FollowUp.agent_id == User.id)
            .filter(FollowUp.status == "pending", FollowUp.scheduled_date < now)
        )
        if campaign_id:
            overdue_q = overdue_q.filter(FollowUp.campaign_id == campaign_id)
        for rec, cust_name, agent_name in overdue_q.limit(5).all():
            needs_attention.append({
                "type": "overdue_followup",
                "severity": "high",
                "message": f"Overdue callback with {cust_name or 'Customer'} assigned to {agent_name or 'Agent'}.",
                "due_date": rec.scheduled_date.isoformat(),
                "customer_id": rec.customer_id,
                "agent_id": rec.agent_id,
            })

    if total_assigned < total_customers and high_priority_remaining > 0:
        needs_attention.append({
            "type": "unassigned_high_priority",
            "severity": "medium",
            "message": f"{high_priority_remaining} high-priority customers remain unassigned or uncontacted in the active campaign.",
            "count": high_priority_remaining,
        })

    for a in agent_performance:
        if a["is_active"] and a["pending_queue"] > 15:
            needs_attention.append({
                "type": "workload_imbalance",
                "severity": "warning",
                "message": f"Agent {a['agent_name']} has an elevated queue of {a['pending_queue']} pending calls.",
                "agent_id": a["agent_id"],
            })

    # 9. Recent calls (1 joined query)
    recent_q = (
        db.query(CallLog, Customer, User, Campaign.name)
        .join(Customer, CallLog.customer_id == Customer.id)
        .join(User, CallLog.agent_id == User.id)
        .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
    )
    if campaign_id:
        recent_q = recent_q.filter(CallLog.campaign_id == campaign_id)
    recent_call_rows = recent_q.order_by(desc(CallLog.called_at), desc(CallLog.id)).limit(5).all()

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
            "called_at": log.called_at.isoformat() if log.called_at else None,
        })

    customer_summary = {
        "total_customers": total_customers,
        "prioritized_customers": prioritized_distinct,
        "assigned_customers": assigned_distinct,
        "unassigned_customers": unassigned_customers,
        "new_customers_7d": recent_customers_count,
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
            "high_priority_remaining": high_priority_remaining,
        },
        "priority_distribution": priority_distribution,
        "outcome_distribution": outcome_counts,
        "agent_performance": agent_performance,
        "agent_workload": agent_performance,
        "campaign_performance": campaign_performance,
        "recent_calls": recent_calls,
        "customer_summary": customer_summary,
        "needs_attention": needs_attention,
    }


def get_agent_personal_analytics(agent_id: int, db: Session) -> Dict[str, Any]:
    """Computes personal metrics and calling history for a Calling Agent using consolidated queries."""
    total_assigned, pending_queue, in_progress = db.query(
        func.count(Assignment.id),
        func.coalesce(func.sum(case((Assignment.status == "pending", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Assignment.status == "in_progress", 1), else_=0)), 0),
    ).filter(Assignment.agent_id == agent_id).one()

    calls_completed, successful_subscriptions = db.query(
        func.count(CallLog.id),
        func.coalesce(func.sum(case((CallLog.call_outcome == "Subscribed", 1), else_=0)), 0),
    ).filter(CallLog.agent_id == agent_id).one()

    total_assigned = int(total_assigned or 0)
    pending_queue = int(pending_queue or 0)
    in_progress = int(in_progress or 0)
    calls_completed = int(calls_completed or 0)
    successful_subscriptions = int(successful_subscriptions or 0)

    conversion_rate = round((successful_subscriptions / calls_completed) * 100, 2) if calls_completed > 0 else 0.0
    followups_due = db.query(func.count(FollowUp.id)).filter_by(agent_id=agent_id, status="pending").scalar() or 0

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
            "called_at": log.called_at.isoformat() if log.called_at else None,
        })

    return {
        "personal_kpis": {
            "total_assigned": total_assigned,
            "pending_queue": pending_queue,
            "in_progress": in_progress,
            "calls_completed": calls_completed,
            "successful_subscriptions": successful_subscriptions,
            "conversion_rate": conversion_rate,
            "followups_due": int(followups_due),
        },
        "recent_call_history": history,
    }
