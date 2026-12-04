"""
Comprehensive Security, Authentication, Authorization, Validation, and ML Bounds Tests.
Covers all Phase 12 requirements using the isolated test database.
"""

from fastapi.testclient import TestClient

from app.main import app
from app.models import Assignment, CallLog, Campaign, FollowUp, User


# ============================================================================
# 1. AUTHENTICATION TESTS
# ============================================================================


def test_auth_missing_credentials(client):
    res = client.post("/api/auth/login", json={"username": "", "password": ""})
    assert res.status_code == 400
    assert res.json()["status"] == "error"


def test_auth_invalid_credentials(client):
    res = client.post("/api/auth/login", json={"username": "leader", "password": "wrong-password"})
    assert res.status_code == 401
    assert "password_hash" not in res.text


def test_auth_inactive_account_rejected(client, db_session):
    inactive_user = User(
        username="inactive_test_user",
        full_name="Inactive Test",
        role="agent",
        is_active=False,
    )
    inactive_user.set_password("Pass1234!")
    db_session.add(inactive_user)
    db_session.commit()

    res = client.post("/api/auth/login", json={"username": "inactive_test_user", "password": "Pass1234!"})
    assert res.status_code == 403
    assert "deactivated" in res.json()["message"].lower()


def test_auth_session_restoration_and_no_password_hash(client):
    # Unauthenticated /api/auth/me must return 401
    res_unauth = client.get("/api/auth/me")
    assert res_unauth.status_code == 401

    # Login
    res_login = client.post("/api/auth/login", json={"username": "leader", "password": "leader123"})
    assert res_login.status_code == 200
    login_data = res_login.json()
    assert "password_hash" not in login_data["user"]

    # Session restoration via /api/auth/me
    res_me = client.get("/api/auth/me")
    assert res_me.status_code == 200
    me_user = res_me.json()["user"]
    assert me_user["username"] == "leader"
    assert me_user["role"] == "leader"
    assert "password_hash" not in me_user


def test_auth_user_id_query_bypass_blocked(client):
    """GET /api/auth/me?user_id=1 must NOT authenticate an unauthenticated caller."""
    res = client.get("/api/auth/me?user_id=1")
    assert res.status_code == 401


def test_auth_logout_clears_session_and_blocks_protected_routes(client):
    assert client.post("/api/auth/login", json={"username": "leader", "password": "leader123"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    res_logout = client.post("/api/auth/logout")
    assert res_logout.status_code == 200

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/campaigns").status_code == 401
    assert client.get("/api/analytics/leader-dashboard").status_code == 401


# ============================================================================
# 2. AUTHORIZATION & OWNERSHIP TESTS
# ============================================================================


def test_unauthenticated_access_blocked_on_protected_routes(client):
    assert client.post("/api/campaigns", json={"name": "Unauth Camp"}).status_code == 401
    assert client.get("/api/customers").status_code == 401
    assert client.get("/api/agents").status_code == 401
    assert client.get("/api/assignments").status_code == 401
    assert client.get("/api/calls").status_code == 401
    assert client.get("/api/followups").status_code == 401
    assert client.get("/api/analytics/leader-dashboard").status_code == 401
    assert client.get("/api/analytics/agent-dashboard").status_code == 401
    assert client.post("/api/predict/single", json={}).status_code == 401


def test_agent_cannot_perform_leader_actions(agent_client):
    assert agent_client.post("/api/campaigns", json={"name": "Agent Camp"}).status_code == 403
    assert agent_client.get("/api/analytics/leader-dashboard").status_code == 403
    assert agent_client.get("/api/customers").status_code == 403
    assert agent_client.post("/api/customers", json={"name": "Test"}).status_code == 403
    assert agent_client.get("/api/agents").status_code == 403
    assert agent_client.put("/api/agents/2", json={"max_capacity": 99}).status_code == 403
    assert agent_client.get("/api/assignments").status_code == 403
    assert agent_client.post("/api/assignments/preview", json={"campaign_id": 1}).status_code == 403
    assert agent_client.post("/api/assignments/distribute", json={"campaign_id": 1}).status_code == 403


def test_agent_cannot_access_or_modify_another_agents_records(agent_client, agent2_client, leader_client, db_session):
    # Agent1 (id=2) cannot query Agent2 (id=3) queue, next-call, calls, followups, or analytics
    assert agent_client.get("/api/agent/queue?agent_id=3").status_code == 403
    assert agent_client.get("/api/agent/next-call?agent_id=3").status_code == 403
    assert agent_client.get("/api/calls?agent_id=3").status_code == 403
    assert agent_client.get("/api/followups?agent_id=3").status_code == 403
    assert agent_client.get("/api/analytics/agent-dashboard?agent_id=3").status_code == 403

    # Agent1 cannot log a call claiming agent_id=3
    res_spoof = agent_client.post("/api/calls/log", json={
        "customer_id": 1,
        "agent_id": 3,
        "call_outcome": "Interested",
        "duration_seconds": 30,
    })
    assert res_spoof.status_code == 403

    # Create a follow-up owned by agent2 (id=3)
    res_fu = agent2_client.post("/api/calls/log", json={
        "customer_id": 3,
        "call_outcome": "Follow-up Required",
        "duration_seconds": 45,
        "followup_date": "2026-12-15T10:00:00",
    })
    assert res_fu.status_code == 201
    fu_id = res_fu.json()["followup"]["id"]

    # Agent1 cannot complete Agent2's follow-up
    res_cross_fu = agent_client.post(f"/api/followups/{fu_id}/complete")
    assert res_cross_fu.status_code == 403

    # Agent2 can complete their own follow-up
    res_own_fu = agent2_client.post(f"/api/followups/{fu_id}/complete")
    assert res_own_fu.status_code == 200
    assert res_own_fu.json()["followup"]["status"] == "completed"


# ============================================================================
# 3. CAMPAIGN VALIDATION & LIFECYCLE TESTS
# ============================================================================


def test_campaign_validation_defaults_and_spoofed_creator(leader_client, db_session):
    # Default status must be 'created' and created_by must ignore spoofed payload
    res_ok = leader_client.post("/api/campaigns", json={
        "name": "Security Audit Campaign",
        "target_calls": 40,
        "created_by": 999,
    })
    assert res_ok.status_code == 201
    camp = res_ok.json()["campaign"]
    assert camp["status"] == "created"
    assert camp["created_by"] == 1  # Leader's session user_id

    # Duplicate campaign name rejected (case-insensitive)
    res_dup = leader_client.post("/api/campaigns", json={
        "name": "security audit campaign",
        "target_calls": 10,
    })
    assert res_dup.status_code == 409

    # Empty name rejected
    assert leader_client.post("/api/campaigns", json={"name": "   ", "target_calls": 10}).status_code == 400

    # Name > 120 chars rejected
    assert leader_client.post("/api/campaigns", json={"name": "X" * 121, "target_calls": 10}).status_code == 400

    # Invalid target_calls rejected
    assert leader_client.post("/api/campaigns", json={"name": "Bad Target 0", "target_calls": 0}).status_code == 400
    assert leader_client.post("/api/campaigns", json={"name": "Bad Target Neg", "target_calls": -5}).status_code == 400

    # Invalid dates & end_date before start_date rejected
    assert leader_client.post("/api/campaigns", json={
        "name": "Bad Date Format",
        "start_date": "not-a-date",
        "target_calls": 10,
    }).status_code == 400

    assert leader_client.post("/api/campaigns", json={
        "name": "Inverted Dates",
        "start_date": "2026-12-20",
        "end_date": "2026-12-10",
        "target_calls": 10,
    }).status_code == 400

    # Invalid status transition rejected
    camp_id = camp["id"]
    assert leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "completed"}).status_code == 200
    assert leader_client.post(f"/api/campaigns/{camp_id}/status", json={"status": "active"}).status_code == 400

    # Nonexistent campaign returns 404
    assert leader_client.get("/api/campaigns/999999").status_code == 404
    assert leader_client.get("/api/campaigns/999999/prioritized-customers").status_code == 404


# ============================================================================
# 4. CALLS, ASSIGNMENTS, AND ML BOUNDS TESTS
# ============================================================================


def test_call_logging_validation_and_404s(agent_client):
    # Invalid outcome
    assert agent_client.post("/api/calls/log", json={
        "customer_id": 1,
        "call_outcome": "InvalidOutcome",
        "duration_seconds": 10,
    }).status_code == 400

    # Negative duration
    assert agent_client.post("/api/calls/log", json={
        "customer_id": 1,
        "call_outcome": "Interested",
        "duration_seconds": -5,
    }).status_code == 400

    # Nonexistent customer -> 404
    assert agent_client.post("/api/calls/log", json={
        "customer_id": 999999,
        "call_outcome": "Interested",
        "duration_seconds": 10,
    }).status_code == 404

    # Invalid followup date -> 400
    assert agent_client.post("/api/calls/log", json={
        "customer_id": 1,
        "call_outcome": "Follow-up Required",
        "duration_seconds": 10,
        "followup_date": "invalid-iso-date",
    }).status_code == 400


def test_assignment_validation_and_reassignment_errors(leader_client):
    # Nonexistent campaign -> 404
    assert leader_client.post("/api/assignments/preview", json={"campaign_id": 999999}).status_code == 404
    assert leader_client.post("/api/assignments/distribute", json={"campaign_id": 999999}).status_code == 404
    # Nonexistent assignment -> 404
    assert leader_client.post("/api/assignments/999999/reassign", json={"agent_id": 2}).status_code == 404


def test_ml_prediction_bounds_and_invalid_json(leader_client):
    # Invalid JSON payload
    res_bad_json = leader_client.post(
        "/api/predict/single",
        content="{bad json",
        headers={"Content-Type": "application/json"},
    )
    assert res_bad_json.status_code == 400
    assert res_bad_json.json()["status"] == "error"

    # Valid prediction bounds
    res_ok = leader_client.post("/api/predict/single", json={
        "age": 35,
        "job": "admin.",
        "marital": "married",
        "education": "university.degree",
        "default": "no",
        "housing": "yes",
        "loan": "no",
    })
    assert res_ok.status_code == 200
    pred = res_ok.json()["prediction"]
    assert 0.0 <= pred["subscription_probability"] <= 1.0
    assert 0.0 <= pred["subscription_percentage"] <= 100.0
    assert pred["selected_model"] in {"Original XGBoost", "Missingness-Aware V2"}


# ============================================================================
# 5. DEMONSTRATION ROLE-SELECTION FLOW TESTS
# ============================================================================


def test_role_selection_screen_has_no_login_form(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.text
    assert 'id="roleSelectScreen"' in html
    assert 'id="btnSelectLeader"' in html
    assert 'id="btnSelectAgent"' in html
    assert 'id="btnSwitchRole"' in html
    assert 'id="loginForm"' not in html
    assert 'type="password"' not in html


def test_select_role_leader_and_agent_switching(client):
    # Invalid role rejected
    res_bad = client.post("/api/auth/select-role", json={"role": "admin"})
    assert res_bad.status_code == 400

    # Select Leader -> Leader dashboard accessible
    res_leader = client.post("/api/auth/select-role", json={"role": "leader"})
    assert res_leader.status_code == 200
    assert res_leader.json()["user"]["role"] == "leader"
    assert client.get("/api/analytics/leader-dashboard").status_code == 200

    # Switch directly to Agent without login -> Agent dashboard & queue accessible
    res_agent = client.post("/api/auth/select-role", json={"role": "agent"})
    assert res_agent.status_code == 200
    assert res_agent.json()["user"]["role"] == "agent"
    assert client.get("/api/agent/queue").status_code == 200
    assert client.get("/api/analytics/agent-dashboard").status_code == 200
