"""
Test Suite: Enhanced End-to-End CampaignIQ Workflows
Covers all 15 verification scenarios:
1. Active campaign creation, editing, and lifecycle (Created -> Active -> Paused -> Completed)
2. Manual customer addition with automatic XGBoost prediction, prioritization (>=60 / >=30 / <30), and balanced assignment
3. Bulk CSV import with validation, duplicate detection, batch ML scoring, and balanced assignment
4. Workload balancing across active agents, capacity enforcement, inactive agent exclusion, manual reassignment
5. Strict campaign isolation across customers, predictions, assignments, call logs, and analytics
6. Agent workspace enrichment (campaign name, probability, priority, call status, history, follow-up details)
7. Call logging, follow-up creation/resolution, and real DB campaign performance analytics
"""

import io
from app.models import Customer, Campaign, Prediction, Assignment, CallLog, FollowUp, User
from app.ml.ml_engine import determine_priority


def test_priority_thresholds():
    """Verifies exact priority thresholds: High >= 60%, Medium >= 30% & < 60%, Low < 30%."""
    assert determine_priority(0.90) == "High"
    assert determine_priority(0.60) == "High"
    assert determine_priority(0.5999) == "Medium"
    assert determine_priority(0.30) == "Medium"
    assert determine_priority(0.2999) == "Low"
    assert determine_priority(0.05) == "Low"


def test_campaign_lifecycle_edit_and_active_requirement(leader_client):
    """Tests campaign creation with full fields, editing, and lifecycle transitions."""
    # 1. Create campaign in 'created' status
    res_create = leader_client.post("/api/campaigns", json={
        "name": "December Term Deposit Campaign",
        "product": "Term Deposit",
        "description": "Promote term deposits to eligible banking customers.",
        "start_date": "01-12-2026",
        "end_date": "31-12-2026",
        "target_calls": 100,
        "status": "created"
    })
    assert res_create.status_code == 201
    camp = res_create.json()["campaign"]
    camp_id = camp["id"]
    assert camp["name"] == "December Term Deposit Campaign"
    assert camp["product"] == "Term Deposit"
    assert camp["start_date"] == "2026-12-01"
    assert camp["end_date"] == "2026-12-31"
    assert camp["status"] == "created"

    # Cannot add customer to non-active ('created') campaign
    res_inactive_add = leader_client.post("/api/customers", json={
        "campaign_id": camp_id,
        "name": "Blocked NonActive",
        "phone": "+91 98777 10001",
        "age": 35,
        "job": "admin.",
        "marital": "married",
        "education": "university.degree",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    assert res_inactive_add.status_code == 400
    assert "active" in res_inactive_add.json()["message"].lower()

    # 2. Edit campaign details
    res_edit = leader_client.put(f"/api/campaigns/{camp_id}", json={
        "name": "December Term Deposit Campaign Updated",
        "target_calls": 120
    })
    assert res_edit.status_code == 200
    assert res_edit.json()["campaign"]["name"] == "December Term Deposit Campaign Updated"
    assert res_edit.json()["campaign"]["target_calls"] == 120

    # 3. Lifecycle: Created -> Active -> Paused -> Active -> Completed
    res_act = leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "active"})
    assert res_act.status_code == 200
    assert res_act.json()["campaign"]["status"] == "active"

    res_pause = leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "paused"})
    assert res_pause.status_code == 200
    assert res_pause.json()["campaign"]["status"] == "paused"

    # Cannot upload CSV while paused
    csv_bytes = io.BytesIO(
        b"name,phone,age,job,marital,education,default,housing,loan\n"
        b"Paused Test,+91 98777 10002,40,admin.,single,university.degree,no,no,no\n"
    )
    res_paused_csv = leader_client.post(
        "/api/customers/import",
        data={"campaign_id": str(camp_id)},
        files={"file": ("paused.csv", csv_bytes, "text/csv")},
    )
    assert res_paused_csv.status_code == 400

    res_reactivate = leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "active"})
    assert res_reactivate.status_code == 200

    res_complete = leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "completed"})
    assert res_complete.status_code == 200
    assert res_complete.json()["campaign"]["status"] == "completed"

    # Completed campaign cannot transition back to active
    res_reopen = leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "active"})
    assert res_reopen.status_code == 400


def test_end_to_end_manual_csv_balancing_agent_workspace_and_analytics(leader_client, db_session):
    """
    Tests complete workflow from active campaign creation through manual entry,
    CSV upload, workload balancing, inactive agent exclusion, manual reassignment,
    agent workspace, call logs, follow-ups, and campaign-specific analytics.
    """
    # 1. Create an active campaign
    res_camp = leader_client.post("/api/campaigns", json={
        "name": "December Term Deposit E2E",
        "product": "Term Deposit",
        "description": "Promote term deposits to eligible banking customers.",
        "start_date": "01-12-2026",
        "end_date": "31-12-2026",
        "target_calls": 50,
        "status": "active"
    })
    assert res_camp.status_code == 201
    camp_id = res_camp.json()["campaign"]["id"]

    # Create a second isolated active campaign to verify zero cross-campaign mixing
    res_camp2 = leader_client.post("/api/campaigns", json={
        "name": "Q1 Wealth Campaign Isolated",
        "product": "Wealth Management",
        "status": "active",
        "target_calls": 20
    })
    assert res_camp2.status_code == 201
    camp2_id = res_camp2.json()["campaign"]["id"]

    # 2. Manually add one customer -> verify auto prediction, priority, and agent assignment
    res_manual = leader_client.post("/api/customers", json={
        "campaign_id": camp_id,
        "name": "Asha Krishnan",
        "phone": "+91 98991 00001",
        "age": 26,
        "job": "student",
        "marital": "single",
        "education": "university.degree",
        "default": "no",
        "housing": "no",
        "loan": "no",
        "contact": "cellular",
        "month": "aug",
        "day_of_week": "wed",
        "campaign": 1,
        "pdays": 5,
        "previous": 2,
        "poutcome": "success",
        "emp_var_rate": -1.7,
        "cons_price_idx": 94.027,
        "cons_conf_idx": -38.3,
        "euribor3m": 0.899,
        "nr_employed": 4991.6
    })
    assert res_manual.status_code == 201
    manual_data = res_manual.json()
    manual_cust = manual_data["customer"]
    manual_pred = manual_data["prediction"]
    manual_assign = manual_data["assignment"]

    assert manual_cust["campaign_id"] == camp_id
    assert manual_pred is not None
    assert manual_pred["campaign_id"] == camp_id
    assert manual_pred["priority"] in ["High", "Medium", "Low"]
    assert 0.0 <= manual_pred["subscription_probability"] <= 1.0
    assert manual_assign is not None
    assert manual_assign["campaign_id"] == camp_id

    # Verify duplicate manual add is rejected
    res_dup_manual = leader_client.post("/api/customers", json={
        "campaign_id": camp_id,
        "name": "Asha Duplicate",
        "phone": "+919899100001",
        "age": 26,
        "job": "student",
        "marital": "single",
        "education": "university.degree",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    assert res_dup_manual.status_code == 409

    # 3. Deactivate agent3 temporarily to verify inactive agents receive zero assignments
    res_deact = leader_client.put("/api/agents/4", json={"is_active": False})
    assert res_deact.status_code == 200

    # 4. Upload a CSV with 4 valid customers + 1 duplicate + 1 invalid
    csv_lines = [
        "name,phone,age,job,marital,education,default,housing,loan,contact,month,day_of_week,campaign,pdays,previous,poutcome,emp_var_rate,cons_price_idx,cons_conf_idx,euribor3m,nr_employed",
        "Ritu Verma,+91 98991 00002,31,admin.,single,university.degree,no,no,no,cellular,may,tue,1,999,0,nonexistent,-1.8,92.893,-46.2,1.281,5099.1",
        "Suresh Babu,+91 98991 00003,48,management,married,university.degree,no,yes,no,cellular,aug,thu,2,6,1,success,-1.7,94.027,-38.3,0.899,4991.6",
        "Kiran Rao,+91 98991 00004,39,technician,married,professional.course,no,yes,no,,,,,,,,,,,",
        "Meena Kumari,+91 98991 00005,55,retired,divorced,high.school,no,no,no,cellular,oct,mon,1,999,0,nonexistent,-3.4,92.431,-26.9,0.722,5017.5",
        "Duplicate Asha,+91 98991 00001,26,student,single,university.degree,no,no,no,,,,,,,,,,,",
        "Bad Age Row,+91 98991 00006,12,admin.,single,university.degree,no,no,no,,,,,,,,,,,"
    ]
    csv_bytes = io.BytesIO("\n".join(csv_lines).encode("utf-8"))
    res_csv = leader_client.post(
        "/api/customers/import",
        data={"campaign_id": str(camp_id)},
        files={"file": ("december_leads.csv", csv_bytes, "text/csv")},
    )
    assert res_csv.status_code == 200
    rep = res_csv.json()["import_report"]
    assert rep["total_rows"] == 6
    assert rep["imported_count"] == 4
    assert rep["duplicates_skipped"] == 1
    assert rep["invalid_rows_count"] == 1
    assert rep["predicted_count"] == 4
    assert rep["failed_predictions"] == 0
    assert rep["assignment_summary"]["total_assignments_created"] == 4
    assert rep["assignment_summary"]["awaiting_assignment"] == 0

    # Verify workload balancing: across 2 active agents (agent1 & agent2), none sent to inactive agent3
    assign_res = leader_client.get(f"/api/assignments?campaign_id={camp_id}").json()
    assignments = assign_res["assignments"]
    assert len(assignments) == 5  # 1 manual + 4 CSV
    assigned_agent_ids = [a["agent_id"] for a in assignments]
    assert 4 not in assigned_agent_ids, "Inactive agent3 must not receive assignments"
    # Both active agents 2 and 3 must have received work (balanced, not all to 1 agent)
    assert assigned_agent_ids.count(2) >= 2
    assert assigned_agent_ids.count(3) >= 2

    # Reactivate agent3 and test manual reassignment
    leader_client.put("/api/agents/4", json={"is_active": True})
    target_assignment_id = assignments[0]["id"]
    res_reassign = leader_client.post(f"/api/assignments/{target_assignment_id}/reassign", json={"agent_id": 4})
    assert res_reassign.status_code == 200
    assert res_reassign.json()["assignment"]["agent_id"] == 4

    # Verify Prioritization endpoint reflects all 5 predictions for camp_id and assigned agents
    res_prio = leader_client.get(f"/api/campaigns/{camp_id}/prioritized-customers?page=1&page_size=20")
    assert res_prio.status_code == 200
    prio_list = res_prio.json()["customers"]
    assert len(prio_list) == 5
    assert all(p["campaign_id"] == camp_id for p in prio_list)
    assert all(p["assigned_agent_name"] is not None for p in prio_list)

    # Verify campaign isolation: Campaign 2 must have 0 customers, 0 predictions, 0 assignments
    res_perf2 = leader_client.get(f"/api/campaigns/{camp2_id}/performance").json()["performance"]
    assert res_perf2["total_customers"] == 0
    assert res_perf2["predicted_customers"] == 0
    assert res_perf2["assigned_customers"] == 0

    # 5. Verify Agent Workspace for agent3 (id=4) using agent3 session
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as agent3_client:
        assert agent3_client.post("/api/auth/login", json={"username": "agent3", "password": "agent123"}).status_code == 200
        res_q = agent3_client.get(f"/api/agent/queue?agent_id=4&campaign_id={camp_id}&status=all")
        assert res_q.status_code == 200
        q_items = res_q.json()["queue"]
        assert len(q_items) == 1
        q_item = q_items[0]
        assert q_item["campaign_name"] == "December Term Deposit E2E"
        assert q_item["subscription_probability"] is not None
        assert q_item["priority"] in ["High", "Medium", "Low"]
        assert q_item["call_status"] == "Not Called"

        # 6. Log a Follow-up Required call for Campaign 1 as agent3
        res_fu = agent3_client.post("/api/calls/log", json={
            "assignment_id": q_item["assignment_id"],
            "customer_id": q_item["customer_id"],
            "agent_id": 4,
            "campaign_id": camp_id,
            "call_outcome": "Follow-up Required",
            "duration_seconds": 75,
            "remarks": "Customer asked to call back after 4 PM.",
            "followup_date": "2026-12-05T16:00:00"
        })
        assert res_fu.status_code == 201
        assert res_fu.json()["followup"] is not None

        # Verify Agent Workspace now shows Follow-up Required status & follow-up details
        res_q_after = agent3_client.get(f"/api/agent/queue?agent_id=4&campaign_id={camp_id}&status=all").json()["queue"]
        assert res_q_after[0]["call_status"] == "Follow-up Required"
        assert res_q_after[0]["next_followup"] is not None
        assert len(res_q_after[0]["previous_calls"]) == 1

    # Log a Subscribed call for another customer in camp_id as its assigned agent
    other_assign = next(a for a in assignments if a["id"] != target_assignment_id)
    other_username = "agent1" if other_assign["agent_id"] == 2 else "agent2"
    with TestClient(app) as other_agent_client:
        assert other_agent_client.post("/api/auth/login", json={"username": other_username, "password": "agent123"}).status_code == 200
        res_sub = other_agent_client.post("/api/calls/log", json={
            "assignment_id": other_assign["id"],
            "customer_id": other_assign["customer_id"],
            "agent_id": other_assign["agent_id"],
            "campaign_id": camp_id,
            "call_outcome": "Subscribed",
            "duration_seconds": 140,
            "remarks": "Opened Term Deposit."
        })
        assert res_sub.status_code == 201

    # 7. Verify Campaign Performance & Team Leader Dashboard analytics
    perf = leader_client.get(f"/api/campaigns/{camp_id}/performance").json()["performance"]
    assert perf["total_customers"] == 5
    assert perf["predicted_customers"] == 5
    assert perf["assigned_customers"] == 5
    assert perf["completed_calls"] == 2
    assert perf["successful_subscriptions"] == 1
    assert perf["conversion_rate"] == 50.0
    assert perf["pending_calls"] == 4  # 3 pending + 1 in_progress

    dash = leader_client.get(f"/api/analytics/leader-dashboard?campaign_id={camp_id}").json()["analytics"]
    assert dash["kpis"]["total_customers"] == 5
    assert dash["kpis"]["total_predictions"] == 5
    assert dash["kpis"]["assigned_customers"] == 5
    assert dash["kpis"]["unassigned_customers"] == 0
    assert dash["kpis"]["successful_subscriptions"] == 1
    assert dash["kpis"]["conversion_rate"] == 50.0


def test_capacity_limit_leaves_excess_awaiting_assignment(leader_client):
    """Verifies that when active agents reach max_capacity, extra customers stay awaiting assignment."""
    # Set all agents' capacity to 1 temporarily and check current active loads
    agents = leader_client.get("/api/agents").json()["agents"]
    orig_caps = {a["id"]: a["max_capacity"] for a in agents}
    try:
        for a in agents:
            # Set capacity to current active_workload + 0 for agents 3 & 4, and +1 for agent 2
            cap = a["active_workload"] + (1 if a["id"] == 2 else 0)
            leader_client.put(f"/api/agents/{a['id']}", json={"max_capacity": max(1, cap)})

        res_camp = leader_client.post("/api/campaigns", json={
            "name": "Capacity Test Campaign",
            "status": "active",
            "target_calls": 10
        })
        camp_id = res_camp.json()["campaign"]["id"]

        csv_bytes = io.BytesIO(
            b"name,phone,age,job,marital,education,default,housing,loan\n"
            b"Cap One,+91 98992 00001,35,admin.,single,university.degree,no,no,no\n"
            b"Cap Two,+91 98992 00002,36,admin.,single,university.degree,no,no,no\n"
        )
        res_imp = leader_client.post(
            "/api/customers/import",
            data={"campaign_id": str(camp_id)},
            files={"file": ("cap_test.csv", csv_bytes, "text/csv")},
        )
        assert res_imp.status_code == 200
        rep = res_imp.json()["import_report"]
        assert rep["imported_count"] == 2
        assert rep["predicted_count"] == 2
        assert rep["assignment_summary"]["total_assignments_created"] == 1
        assert rep["assignment_summary"]["awaiting_assignment"] == 1
    finally:
        for aid, cap in orig_caps.items():
            leader_client.put(f"/api/agents/{aid}", json={"max_capacity": cap})


def test_unassigned_unpredicted_customers_scored_by_ml_and_assigned(leader_client, db_session):
    """
    Verifies that legacy/unassigned customers without ML predictions are passed
    through the XGBoost ML pipeline to get their subscription percentage and
    priority, then assigned to active agents via workload balancing.
    """
    # Create an unassigned, unpredicted customer (simulating pre-existing DB row)
    legacy_cust = Customer(
        name="Unassigned Legacy Lead",
        phone="+91 98993 00001",
        age=47,
        job="self-employed",
        marital="single",
        education="university.degree",
        default="no",
        housing="no",
        loan="no",
        contact="cellular",
        campaign=1,
        pdays=999,
        previous=0,
        poutcome="nonexistent",
        campaign_id=None
    )
    db_session.add(legacy_cust)
    db_session.commit()
    db_session.refresh(legacy_cust)

    # Preview distribution on Campaign 1 -> should detect & score unpredicted customer in-memory
    res_prev = leader_client.post("/api/assignments/preview", json={"campaign_id": 1})
    assert res_prev.status_code == 200
    prev = res_prev.json()["preview"]
    assert prev["predictions_to_generate"] >= 1
    assert prev["total_to_assign"] >= 1

    # Confirm DB was not mutated during preview
    assert db_session.query(Prediction).filter_by(customer_id=legacy_cust.id, campaign_id=1).first() is None

    # Execute score-and-assign-unassigned
    res_sa = leader_client.post("/api/customers/score-and-assign-unassigned", json={"campaign_id": 1})
    assert res_sa.status_code == 200
    sa_data = res_sa.json()["data"]
    assert sa_data["predictions_created"] >= 1
    assert sa_data["total_assignments_created"] >= 1

    scored_row = next(
        (s for s in sa_data["scored_customers"] if s["customer_id"] == legacy_cust.id),
        None
    )
    assert scored_row is not None
    assert scored_row["subscription_percentage"] is not None
    assert scored_row["priority"] in ["High", "Medium", "Low"]
    assert scored_row["assigned_agent_name"] is not None

    # Verify persisted in Predictions and Assignments
    assert db_session.query(Prediction).filter_by(customer_id=legacy_cust.id, campaign_id=1).first() is not None
    assert db_session.query(Assignment).filter_by(customer_id=legacy_cust.id, campaign_id=1).first() is not None


def test_campaign_performance_chart_data_surfaces_active_calls(leader_client, agent_client):
    """
    Verifies that GET /api/analytics/leader-dashboard returns real completed_calls
    and successful_subscriptions in campaign_performance even when newer 0-call campaigns exist.
    """
    res_a = leader_client.post("/api/campaigns", json={"name": "Active Calls Campaign", "status": "active", "target_calls": 20})
    camp_a = res_a.json()["campaign"]["id"]
    leader_client.post(f"/api/campaigns/{camp_a}/launch", json={})

    # Log 2 calls (1 Subscribed, 1 Interested) in camp_a as agent1
    agent_client.post("/api/calls/log", json={
        "customer_id": 1, "agent_id": 2, "campaign_id": camp_a,
        "call_outcome": "Subscribed", "duration_seconds": 120
    })
    agent_client.post("/api/calls/log", json={
        "customer_id": 2, "agent_id": 2, "campaign_id": camp_a,
        "call_outcome": "Interested", "duration_seconds": 60
    })

    # Create 10 newer 0-call draft campaigns that would otherwise push camp_a out of an un-prioritized slice
    for i in range(10):
        leader_client.post("/api/campaigns", json={"name": f"Empty Draft {i}", "status": "created", "target_calls": 10})

    # Global dashboard must still include camp_a at the top with real call/subscription counts
    res_global = leader_client.get("/api/analytics/leader-dashboard")
    assert res_global.status_code == 200
    cp = res_global.json()["analytics"]["campaign_performance"]
    found = next((c for c in cp if c["id"] == camp_a), None)
    assert found is not None
    assert found["calls_completed"] == 2
    assert found["completed_calls"] == 2
    assert found["subscriptions"] == 1
    assert found["successful_subscriptions"] == 1

    # Campaign-filtered dashboard must scope campaign_performance to camp_a
    res_filtered = leader_client.get(f"/api/analytics/leader-dashboard?campaign_id={camp_a}")
    assert res_filtered.status_code == 200
    cp_filt = res_filtered.json()["analytics"]["campaign_performance"]
    assert len(cp_filt) == 1
    assert cp_filt[0]["id"] == camp_a
    assert cp_filt[0]["calls_completed"] == 2
    assert cp_filt[0]["subscriptions"] == 1


def test_swagger_apidocs_and_complete_openapi_spec(client):
    """
    Verifies FastAPI Swagger UI (/docs), ReDoc (/redoc), OpenAPI JSON (/openapi.json),
    and confirms frontend SPA at / and static assets remain unaffected.
    """
    # 1. Swagger UI & ReDoc pages load cleanly
    res_docs = client.get("/docs")
    assert res_docs.status_code == 200
    assert "swagger-ui" in res_docs.text.lower()

    res_redoc = client.get("/redoc")
    assert res_redoc.status_code == 200
    assert "redoc" in res_redoc.text.lower()

    # 2. OpenAPI JSON spec includes all 10 categories and all /api routes
    res_spec = client.get("/openapi.json")
    assert res_spec.status_code == 200
    spec = res_spec.json()
    assert "paths" in spec

    expected_tags = {
        "Dashboard APIs",
        "Customer Management APIs",
        "Campaign Management APIs",
        "Machine Learning / Prediction APIs",
        "Customer Prioritization APIs",
        "Agent Management APIs",
        "Workload Assignment APIs",
        "Call Logs APIs",
        "Follow-up Management APIs",
        "Reports and Analytics APIs",
    }
    present_tags = set()
    for path_item in spec["paths"].values():
        for op in path_item.values():
            if isinstance(op, dict) and "tags" in op:
                present_tags.update(op["tags"])
    assert expected_tags.issubset(present_tags)

    # Verify representative paths across categories exist in OpenAPI spec
    for path in [
        "/api",
        "/api/health",
        "/api/customers",
        "/api/customers/{customer_id}",
        "/api/customers/import",
        "/api/customers/score-and-assign-unassigned",
        "/api/campaigns",
        "/api/campaigns/{campaign_id}/status",
        "/api/campaigns/{campaign_id}/prioritized-customers",
        "/api/campaigns/{campaign_id}/performance",
        "/api/predict/single",
        "/api/agents",
        "/api/assignments/preview",
        "/api/assignments/distribute",
        "/api/assignments/{assignment_id}/reassign",
        "/api/calls/log",
        "/api/followups",
        "/api/analytics/leader-dashboard",
        "/api/analytics/agent-dashboard",
    ]:
        assert path in spec["paths"], f"Missing Swagger path: {path}"

    # 3. Frontend SPA & static assets unaffected
    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "CampaignIQ" in res_home.text
    assert client.get("/css/style.css").status_code == 200
    assert client.get("/js/app.js").status_code == 200



