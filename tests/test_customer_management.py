"""
Test Suite: Customer Management, Bulk CSV Import, Dashboard & End-to-End ML Integration
Covers manual CRUD, validation, duplicate detection, CSV import & rejected report,
ML scoring on imported customers, and operational dashboard APIs.
"""

import io
import csv
import pytest
from models import Customer


def test_dashboard_html_and_overview_analytics(client):
    """Verifies main SPA loads and overview analytics return real DB-backed metrics."""
    res_html = client.get("/")
    assert res_html.status_code == 200
    html = res_html.data.decode("utf-8")
    for nav_label in [
        "Overview", "Customers", "Campaigns", "Prioritization",
        "Agent Management", "Call Activities", "Follow-ups", "Analytics"
    ]:
        assert nav_label in html

    res_dash = client.get("/api/analytics/leader-dashboard")
    assert res_dash.status_code == 200
    analytics = res_dash.get_json()["analytics"]
    assert analytics["kpis"]["total_pool"] >= 25
    assert "active_campaigns" in analytics["kpis"]
    assert "high_priority_leads" in analytics["kpis"]
    assert "priority_distribution" in analytics
    assert "campaign_performance" in analytics
    assert "recent_calls" in analytics
    assert "customer_summary" in analytics


def test_manual_customer_crud_and_validation(client, db_session):
    """Verifies manual customer creation, validation, duplicate rejection, edit, view, and delete."""
    # 1. Invalid payloads rejected
    res_bad_age = client.post("/api/customers", json={
        "name": "Invalid Age",
        "phone": "+91 90000 00001",
        "age": 12,
        "job": "student",
        "marital": "single",
        "education": "high.school",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    assert res_bad_age.status_code == 400
    assert "age" in res_bad_age.get_json()["errors"]

    res_bad_cat = client.post("/api/customers", json={
        "name": "Invalid Job",
        "phone": "+91 90000 00002",
        "age": 35,
        "job": "astronaut",
        "marital": "single",
        "education": "university.degree",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    assert res_bad_cat.status_code == 400
    assert "job" in res_bad_cat.get_json()["errors"]

    # 2. Valid customer insertion
    res_create = client.post("/api/customers", json={
        "name": "Meenakshi Sundaram",
        "phone": "+91 98111 22334",
        "age": 38,
        "job": "management",
        "marital": "married",
        "education": "university.degree",
        "default": "no",
        "housing": "yes",
        "loan": "no",
        "contact": "cellular",
        "month": "may",
        "day_of_week": "tue",
        "campaign": 1,
        "pdays": 999,
        "previous": 0,
        "poutcome": "nonexistent"
    })
    assert res_create.status_code == 201
    created = res_create.get_json()["customer"]
    cust_id = created["id"]
    assert created["name"] == "Meenakshi Sundaram"
    assert created["customer_status"] == "New"

    # Verify in SQLite
    db_cust = db_session.query(Customer).filter_by(id=cust_id).first()
    assert db_cust is not None
    assert db_cust.name == "Meenakshi Sundaram"

    # 3. Duplicate phone detection (different formatting)
    res_dup = client.post("/api/customers", json={
        "name": "Duplicate Phone Person",
        "phone": "+919811122334",
        "age": 40,
        "job": "admin.",
        "marital": "single",
        "education": "high.school",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    assert res_dup.status_code == 409

    # 4. View customer detail
    res_get = client.get(f"/api/customers/{cust_id}")
    assert res_get.status_code == 200
    assert res_get.get_json()["customer"]["name"] == "Meenakshi Sundaram"

    # 5. Edit customer
    res_put = client.put(f"/api/customers/{cust_id}", json={
        "job": "entrepreneur",
        "age": 39
    })
    assert res_put.status_code == 200
    updated = res_put.get_json()["customer"]
    assert updated["job"] == "entrepreneur"
    assert updated["age"] == 39

    # 6. Search & filter finds customer
    res_filter = client.get("/api/customers?search=Meenakshi&job=entrepreneur&housing=yes")
    assert res_filter.status_code == 200
    assert any(c["id"] == cust_id for c in res_filter.get_json()["customers"])

    # 7. Delete customer
    res_del = client.delete(f"/api/customers/{cust_id}")
    assert res_del.status_code == 200
    assert client.get(f"/api/customers/{cust_id}").status_code == 404


def test_delete_protection_for_customer_with_call_logs(client):
    """Ensures customers with historical call logs cannot be deleted (audit preservation)."""
    res_create = client.post("/api/customers", json={
        "name": "Protected Audit Customer",
        "phone": "+91 98111 77889",
        "age": 45,
        "job": "services",
        "marital": "married",
        "education": "high.school",
        "default": "no",
        "housing": "no",
        "loan": "no"
    })
    cust_id = res_create.get_json()["customer"]["id"]

    res_call = client.post("/api/calls/log", json={
        "customer_id": cust_id,
        "agent_id": 2,
        "campaign_id": 1,
        "call_outcome": "Interested",
        "duration_seconds": 45,
        "remarks": "Wants rate sheet."
    })
    assert res_call.status_code == 201

    res_del = client.delete(f"/api/customers/{cust_id}")
    assert res_del.status_code == 409


def test_csv_template_download(client):
    """Verifies CSV template downloads with valid headers matching DB and ML schema."""
    res = client.get("/api/customers/template")
    assert res.status_code == 200
    assert "text/csv" in res.content_type
    text = res.data.decode("utf-8")
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) >= 2
    headers = rows[0]
    for required_col in ["name", "phone", "age", "job", "marital", "education", "default", "housing", "loan"]:
        assert required_col in headers
    assert "duration" not in headers


def test_csv_bulk_import_validation_duplicates_and_ml_scoring(client, db_session):
    """
    Verifies:
    - Missing column CSV rejected
    - Non-CSV extension rejected
    - Mixed valid / duplicate / invalid CSV processes transactionally
    - Rejected rows report downloads accurately
    - Imported customers can be scored in a campaign using the existing ML pipeline
    """
    # 1. Invalid extension rejected
    res_ext = client.post(
        "/api/customers/import",
        data={"file": (io.BytesIO(b"name,phone\nA,123"), "customers.txt")},
        content_type="multipart/form-data"
    )
    assert res_ext.status_code == 400

    # 2. Missing required columns rejected
    res_missing_col = client.post(
        "/api/customers/import",
        data={"file": (io.BytesIO(b"name,phone,age\nJohn,+919999900001,30\n"), "bad_cols.csv")},
        content_type="multipart/form-data"
    )
    assert res_missing_col.status_code == 400
    assert "Missing required CSV column" in res_missing_col.get_json()["message"]

    # 3. Mixed valid, duplicate (against DB & intra-CSV), and invalid rows
    csv_payload = "\n".join([
        "name,phone,age,job,marital,education,default,housing,loan,contact,month,day_of_week,campaign,pdays,previous,poutcome,emp_var_rate,cons_price_idx,cons_conf_idx,euribor3m,nr_employed,duration",
        # Valid complete row (duration included in CSV should be safely ignored)
        "Kavya Nair,+91 98333 44001,27,student,single,university.degree,no,no,no,cellular,aug,wed,1,4,2,success,-1.7,94.027,-38.3,0.899,4991.6,999",
        # Valid sparse row (missing macro indicators -> tests Missingness-Aware V2 compatibility)
        "Devendra Kulkarni,+91 98333 44002,44,technician,married,professional.course,no,yes,no,,,,,,,,,,,," ,
        # Intra-CSV duplicate phone
        "Kavya Duplicate,+919833344001,27,student,single,university.degree,no,no,no,,,,,,,,,,,,",
        # DB duplicate phone (seeded customer #1)
        "Seeded Duplicate,+91 98201 11201,56,housemaid,married,basic.4y,no,no,no,,,,,,,,,,,,",
        # Invalid row (bad age + bad job)
        "Invalid Row,+91 98333 44005,10,space_pilot,single,high.school,no,no,no,,,,,,,,,,,,"
    ])

    res_imp = client.post(
        "/api/customers/import",
        data={"file": (io.BytesIO(csv_payload.encode("utf-8")), "batch.csv")},
        content_type="multipart/form-data"
    )
    assert res_imp.status_code == 200
    report = res_imp.get_json()["import_report"]
    assert report["total_rows"] == 5
    assert report["imported_count"] == 2
    assert report["duplicates_skipped"] == 2
    assert report["invalid_rows_count"] == 1
    assert len(report["rejected_rows"]) == 3

    import_id = report["import_id"]

    # Check report endpoint
    res_rep = client.get(f"/api/customers/import/{import_id}")
    assert res_rep.status_code == 200
    assert res_rep.get_json()["import_report"]["imported_count"] == 2

    # Check rejected CSV download
    res_rej = client.get(f"/api/customers/import/{import_id}/rejected")
    assert res_rej.status_code == 200
    rej_text = res_rej.data.decode("utf-8")
    assert "duplicate" in rej_text
    assert "invalid" in rej_text
    assert "space_pilot" in rej_text

    # Verify imported customers exist in SQLite
    imported_kavya = db_session.query(Customer).filter_by(phone="+91 98333 44001").first()
    imported_dev = db_session.query(Customer).filter_by(phone="+91 98333 44002").first()
    assert imported_kavya is not None
    assert imported_dev is not None
    kavya_id = imported_kavya.id
    dev_id = imported_dev.id

    # 4. Launch a new campaign and verify imported customers are scored by ML pipeline
    res_camp = client.post("/api/campaigns", json={
        "name": "Post-CSV Import ML Campaign",
        "target_calls": 30
    })
    assert res_camp.status_code == 201
    camp_id = res_camp.get_json()["campaign"]["id"]

    res_launch = client.post(f"/api/campaigns/{camp_id}/launch", json={})
    assert res_launch.status_code == 200
    launch_data = res_launch.get_json()["data"]
    assert launch_data["total_customers_scored"] >= 27

    res_prio = client.get(f"/api/campaigns/{camp_id}/prioritized-customers?page=1&page_size=100")
    assert res_prio.status_code == 200
    prio_customers = res_prio.get_json()["customers"]
    scored_ids = {c["customer_id"]: c for c in prio_customers}

    assert kavya_id in scored_ids
    assert dev_id in scored_ids
    assert scored_ids[kavya_id]["model_used"] == "Original XGBoost"
    assert scored_ids[dev_id]["model_used"] == "Missingness-Aware V2"
