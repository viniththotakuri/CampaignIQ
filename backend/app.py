"""
CampaignIQ — Flask Application & API Server
PS-8 Banking Call Center Intelligence System

Central Flask application providing REST APIs for:
- System Health & Diagnostics
- Authentication & Roles
- Campaign Lifecycle & Batch ML Prioritization
- Workload Assignment & Call Queues
- Call Outcome Disposition & Follow-ups
- Real Database Operational Analytics
"""

import os
from pathlib import Path
from datetime import datetime
from flask import Flask, jsonify, request, session, send_from_directory, Response
from flask_cors import CORS
from flasgger import Swagger, swag_from

from swagger_specs import SWAGGER_CONFIG, SWAGGER_TEMPLATE, SWAGGER_SPECS

from database import engine, SessionLocal, init_db
from models import User, Customer, Campaign, Prediction, Assignment, CallLog, FollowUp, utc_now
from ml_engine import (
    original_model,
    original_preprocessor,
    v2_model,
    v2_preprocessor
)
from assignment_service import (
    preview_workload_distribution,
    execute_workload_distribution,
    auto_assign_customers_for_campaign,
    score_and_assign_unassigned_customers,
    reassign_customer_assignment,
    get_agent_calling_queue,
    get_smart_next_recommended_call,
    _get_agent_workloads
)
from analytics_service import (
    get_team_leader_analytics,
    get_agent_personal_analytics
)
from customer_service import (
    validate_customer_payload,
    find_duplicate_customer,
    compute_customer_statuses,
    enrich_customer_dict,
    generate_csv_template,
    process_csv_import,
    get_import_report,
    generate_rejected_rows_csv
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = Flask(
    __name__,
    static_folder=str(FRONTEND_DIR),
    static_url_path=""
)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "campaigniq-ps8-secret-key-2026")
app.config["JSON_SORT_KEYS"] = False

# Enable CORS for cross-origin frontend communication
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Configure interactive Swagger UI at /apidocs/
swagger = Swagger(app, config=SWAGGER_CONFIG, template=SWAGGER_TEMPLATE)


# --------------------------------------------------
# DATABASE SESSION MANAGEMENT
# --------------------------------------------------

@app.teardown_appcontext
def remove_db_session(exception=None):
    """Closes the scoped database session after each request context."""
    SessionLocal.remove()


# --------------------------------------------------
# ERROR HANDLERS
# --------------------------------------------------

@app.errorhandler(400)
def bad_request(error):
    return jsonify({
        "status": "error",
        "code": 400,
        "message": getattr(error, "description", "Bad Request")
    }), 400


@app.errorhandler(404)
def not_found(error):
    return jsonify({
        "status": "error",
        "code": 404,
        "message": getattr(error, "description", "Resource Not Found")
    }), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({
        "status": "error",
        "code": 500,
        "message": "Internal Server Error"
    }), 500


# --------------------------------------------------
# CORE SYSTEM & HEALTH ENDPOINTS
# --------------------------------------------------

@app.route("/", methods=["GET"])
def index():
    """Serves the CampaignIQ interactive single-page application."""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return send_from_directory(FRONTEND_DIR, "index.html")
    return jsonify({
        "system": "CampaignIQ — Banking Call Center Intelligence System",
        "version": "1.0.0",
        "stakeholder": "Banking Call Center Team (Team Leader & Calling Agents)",
        "framework": "Flask with SQLAlchemy & XGBoost Intelligence Engine",
        "status": "running"
    })


@app.route("/api", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_info"])
def api_info():
    """Returns system metadata and operational status."""
    return jsonify({
        "system": "CampaignIQ — Banking Call Center Intelligence System",
        "version": "1.0.0",
        "stakeholder": "Banking Call Center Team (Team Leader & Calling Agents)",
        "framework": "Flask with SQLAlchemy & XGBoost Intelligence Engine",
        "status": "running"
    })


@app.route("/api/health", methods=["GET"])
@swag_from(SWAGGER_SPECS["health_check"])
def health_check():
    """
    Diagnostic endpoint verifying:
    1. Relational database connectivity and table readiness
    2. ML model artifact loading (Original & V2 XGBoost models + preprocessors)
    """
    db_ok = False
    counts = {}
    db = SessionLocal()
    try:
        counts = {
            "users": db.query(User).count(),
            "customers": db.query(Customer).count(),
            "campaigns": db.query(Campaign).count(),
            "predictions": db.query(Prediction).count(),
            "assignments": db.query(Assignment).count(),
            "call_logs": db.query(CallLog).count(),
            "followups": db.query(FollowUp).count()
        }
        db_ok = True
    except Exception as e:
        counts = {"error": str(e)}
    finally:
        db.close()

    ml_ready = (
        original_model is not None and
        original_preprocessor is not None and
        v2_model is not None and
        v2_preprocessor is not None
    )

    status_code = 200 if (db_ok and ml_ready) else 503

    return jsonify({
        "status": "healthy" if status_code == 200 else "degraded",
        "database": {
            "connected": db_ok,
            "engine": str(engine.url),
            "table_counts": counts
        },
        "ml_intelligence": {
            "ready": ml_ready,
            "original_xgboost_loaded": original_model is not None,
            "original_preprocessor_loaded": original_preprocessor is not None,
            "v2_xgboost_loaded": v2_model is not None,
            "v2_preprocessor_loaded": v2_preprocessor is not None
        }
    }), status_code


# --------------------------------------------------
# CAMPAIGN & BATCH PRIORITIZATION ENDPOINTS
# --------------------------------------------------

from campaign_service import (
    create_campaign,
    update_campaign,
    transition_campaign_status,
    compute_campaign_performance,
    score_single_customer_for_campaign,
    launch_campaign_with_batch_prioritization,
    get_campaign_prioritized_customers
)
from ml_engine import predict_single


@app.route("/api/campaigns", methods=["GET"])
@swag_from(SWAGGER_SPECS["list_campaigns"])
def list_campaigns():
    """Returns all campaigns with live database progress, goal completion, and full performance metrics."""
    status_filter = request.args.get("status", "").strip().lower()
    db = SessionLocal()
    try:
        query = db.query(Campaign).order_by(Campaign.created_at.desc())
        if status_filter:
            query = query.filter(Campaign.status == status_filter)
        campaigns = query.all()
        results = [compute_campaign_performance(c, db) for c in campaigns]
        return jsonify({"status": "success", "campaigns": results})
    finally:
        db.close()


@app.route("/api/campaigns", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_create_campaign"])
def api_create_campaign():
    """Creates a new campaign (Created or Active)."""
    data = request.get_json() or {}
    name = data.get("name")
    product = data.get("product", "Term Deposit")
    description = data.get("description", "")
    target_calls = data.get("target_calls", 50)
    start_date = data.get("start_date")
    end_date = data.get("end_date")
    status = data.get("status", "created")
    created_by = data.get("created_by")

    db = SessionLocal()
    try:
        if not created_by:
            # Default to the first team leader found in the database
            leader = db.query(User).filter_by(role="leader").first()
            if not leader:
                return jsonify({"status": "error", "message": "No team leader found in system."}), 400
            created_by = leader.id

        campaign = create_campaign(
            name=name,
            description=description,
            target_calls=target_calls,
            created_by=created_by,
            db=db,
            product=product,
            start_date=start_date,
            end_date=end_date,
            status=status
        )
        return jsonify({
            "status": "success",
            "message": f"Campaign '{campaign.name}' created ({campaign.status.upper()}).",
            "campaign": compute_campaign_performance(campaign, db)
        }), 201
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": f"Failed to create campaign: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>", methods=["GET"])
@swag_from(SWAGGER_SPECS["get_campaign_detail"])
def get_campaign_detail(campaign_id):
    """Returns single campaign details along with real DB performance metrics."""
    db = SessionLocal()
    try:
        campaign = db.query(Campaign).filter_by(id=campaign_id).first()
        if not campaign:
            return jsonify({"status": "error", "message": "Campaign not found"}), 404

        return jsonify({"status": "success", "campaign": compute_campaign_performance(campaign, db)})
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>", methods=["PUT"])
@swag_from(SWAGGER_SPECS["api_update_campaign"])
def api_update_campaign(campaign_id):
    """Edits an existing campaign's details."""
    data = request.get_json() or {}
    db = SessionLocal()
    try:
        campaign = update_campaign(campaign_id, data, db)
        return jsonify({
            "status": "success",
            "message": f"Campaign '{campaign.name}' updated successfully.",
            "campaign": compute_campaign_performance(campaign, db)
        })
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to update campaign: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>/status", methods=["POST", "PATCH"])
@swag_from(SWAGGER_SPECS["api_change_campaign_status"])
def api_change_campaign_status(campaign_id):
    """Transitions campaign lifecycle status (Created -> Active -> Paused/Completed)."""
    data = request.get_json() or {}
    new_status = data.get("status")
    if not new_status:
        return jsonify({"status": "error", "message": "New status is required."}), 400

    db = SessionLocal()
    try:
        campaign = transition_campaign_status(campaign_id, new_status, db)
        return jsonify({
            "status": "success",
            "message": f"Campaign '{campaign.name}' is now {campaign.status.upper()}.",
            "campaign": compute_campaign_performance(campaign, db)
        })
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to update campaign status: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>/performance", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_campaign_performance"])
def api_campaign_performance(campaign_id):
    """Returns detailed campaign performance and agent-wise breakdown."""
    db = SessionLocal()
    try:
        campaign = db.query(Campaign).filter_by(id=campaign_id).first()
        if not campaign:
            return jsonify({"status": "error", "message": "Campaign not found"}), 404

        perf = compute_campaign_performance(campaign, db)
        agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()
        agent_breakdown = []
        for ag in agents:
            assigned = db.query(Assignment).filter_by(campaign_id=campaign_id, agent_id=ag.id).count()
            pending = db.query(Assignment).filter(
                Assignment.campaign_id == campaign_id,
                Assignment.agent_id == ag.id,
                Assignment.status.in_(["pending", "in_progress"])
            ).count()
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
                    "conversion_rate": round((subs / calls) * 100, 2) if calls > 0 else 0.0
                })

        return jsonify({
            "status": "success",
            "performance": perf,
            "agent_breakdown": agent_breakdown
        })
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>/launch", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_launch_campaign"])
def api_launch_campaign(campaign_id):
    """
    Launches a campaign:
    1. Fetches eligible customers from DB.
    2. Runs friend's XGBoost model pipeline in batch mode.
    3. Ranks and scores customers with High/Medium/Low priority.
    4. Saves predictions to DB and transitions campaign to 'active'.
    """
    data = request.get_json() or {}
    customer_limit = data.get("customer_limit")

    db = SessionLocal()
    try:
        result = launch_campaign_with_batch_prioritization(
            campaign_id=campaign_id,
            db=db,
            customer_limit=customer_limit
        )
        return jsonify({
            "status": "success",
            "message": "Campaign launched and customers prioritized successfully.",
            "data": result
        }), 200
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": f"Launch failed: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/campaigns/<int:campaign_id>/prioritized-customers", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_campaign_prioritized_customers"])
def api_campaign_prioritized_customers(campaign_id):
    """
    Returns prioritized calling list for a campaign, ranked by probability descending.
    Query params: ?priority=High, ?limit=20, ?page=1, ?page_size=25
    """
    priority_filter = request.args.get("priority")
    limit = request.args.get("limit", type=int)
    page = request.args.get("page", type=int)
    page_size = request.args.get("page_size", type=int)

    db = SessionLocal()
    try:
        want_metadata = (page is not None) or (page_size is not None)
        res = get_campaign_prioritized_customers(
            campaign_id=campaign_id,
            db=db,
            priority_filter=priority_filter,
            limit=limit,
            page=page,
            page_size=page_size,
            return_metadata=want_metadata
        )

        if want_metadata:
            return jsonify({
                "status": "success",
                "campaign_id": campaign_id,
                "priority_filter": priority_filter,
                "total_count": res["total_count"],
                "page": res["page"],
                "page_size": res["page_size"],
                "total_pages": res["total_pages"],
                "count": len(res["customers"]),
                "customers": res["customers"]
            })
        else:
            return jsonify({
                "status": "success",
                "campaign_id": campaign_id,
                "count": len(res),
                "priority_filter": priority_filter,
                "customers": res
            })
    finally:
        db.close()


@app.route("/api/customers", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_list_customers"])
def api_list_customers():
    """
    Returns paginated list of bank customer records from the Customer table.
    Supports search (id, name, phone, job), demographic filters, and operational status filter.
    """
    import math
    page = max(1, request.args.get("page", 1, type=int))
    page_size = max(1, min(100, request.args.get("page_size", 25, type=int)))
    search = request.args.get("search", "").strip()
    job_filter = request.args.get("job", "").strip()
    education_filter = request.args.get("education", "").strip()
    marital_filter = request.args.get("marital", "").strip()
    housing_filter = request.args.get("housing", "").strip()
    loan_filter = request.args.get("loan", "").strip()
    poutcome_filter = request.args.get("poutcome", "").strip()
    status_filter = request.args.get("status", "").strip()
    campaign_filter = request.args.get("campaign_id", type=int)

    db = SessionLocal()
    try:
        total_pool = db.query(Customer).count()
        query = db.query(Customer)

        if campaign_filter:
            from sqlalchemy import select
            pred_cids = select(Prediction.customer_id).filter_by(campaign_id=campaign_filter)
            assign_cids = select(Assignment.customer_id).filter_by(campaign_id=campaign_filter)
            query = query.filter(
                (Customer.campaign_id == campaign_filter) |
                (Customer.id.in_(pred_cids)) |
                (Customer.id.in_(assign_cids))
            )

        if search:
            search_pattern = f"%{search}%"
            if search.isdigit():
                query = query.filter(
                    (Customer.id == int(search)) |
                    (Customer.name.ilike(search_pattern)) |
                    (Customer.phone.ilike(search_pattern)) |
                    (Customer.job.ilike(search_pattern))
                )
            else:
                query = query.filter(
                    (Customer.name.ilike(search_pattern)) |
                    (Customer.phone.ilike(search_pattern)) |
                    (Customer.job.ilike(search_pattern))
                )

        if job_filter:
            query = query.filter(Customer.job == job_filter)
        if education_filter:
            query = query.filter(Customer.education == education_filter)
        if marital_filter:
            query = query.filter(Customer.marital == marital_filter)
        if housing_filter:
            query = query.filter(Customer.housing == housing_filter)
        if loan_filter:
            query = query.filter(Customer.loan == loan_filter)
        if poutcome_filter:
            query = query.filter(Customer.poutcome == poutcome_filter)

        sort_order = request.args.get("sort", "id_asc").strip()
        order_col = Customer.id.desc() if sort_order == "newest" else Customer.id.asc()
        all_matching = query.order_by(order_col).all()
        matching_ids = [c.id for c in all_matching]
        status_map = compute_customer_statuses(db, matching_ids)

        if status_filter:
            filtered_customers = [
                c for c in all_matching
                if status_map.get(c.id, {}).get("customer_status", "New").lower() == status_filter.lower()
            ]
        else:
            filtered_customers = all_matching

        total_count = len(filtered_customers)
        total_pages = math.ceil(total_count / page_size) if total_count > 0 else 1
        start_idx = (page - 1) * page_size
        page_customers = filtered_customers[start_idx:start_idx + page_size]

        enriched = [
            enrich_customer_dict(c, status_map.get(c.id))
            for c in page_customers
        ]

        return jsonify({
            "status": "success",
            "page": page,
            "page_size": page_size,
            "total_pool": total_pool,
            "total_count": total_count,
            "total_pages": total_pages,
            "count": len(enriched),
            "customers": enriched
        })
    finally:
        db.close()


@app.route("/api/customers", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_create_customer"])
def api_create_customer():
    """
    Creates a single new customer record after strict validation and duplicate check.
    When campaign_id is provided:
    - Requires an active campaign.
    - Associates the customer with that campaign.
    - Automatically runs the existing XGBoost model to generate probability & priority.
    - Automatically assigns the customer to an active agent using workload balancing.
    """
    data = request.get_json(silent=True) or {}
    raw_campaign_id = data.get("campaign_id")
    campaign_id = None
    if raw_campaign_id is not None and str(raw_campaign_id).strip() != "":
        try:
            campaign_id = int(raw_campaign_id)
        except (ValueError, TypeError):
            return jsonify({
                "status": "error",
                "message": "Invalid campaign_id.",
                "errors": {"campaign_id": "Please select a valid active campaign."}
            }), 400

    cleaned, errors = validate_customer_payload(data)
    if errors:
        return jsonify({
            "status": "error",
            "message": "Customer validation failed. Please check highlighted fields.",
            "errors": errors
        }), 400

    db = SessionLocal()
    try:
        campaign_obj = None
        if campaign_id is not None:
            campaign_obj = db.query(Campaign).filter_by(id=campaign_id).first()
            if not campaign_obj:
                return jsonify({
                    "status": "error",
                    "message": f"Selected campaign (ID {campaign_id}) not found.",
                    "errors": {"campaign_id": "Campaign not found."}
                }), 400
            if campaign_obj.status != "active":
                return jsonify({
                    "status": "error",
                    "message": f"Campaign '{campaign_obj.name}' is '{campaign_obj.status}'. Only active campaigns can receive new customers.",
                    "errors": {"campaign_id": "Selected campaign must be active."}
                }), 400

        dup = find_duplicate_customer(db, cleaned["phone"])
        if dup:
            return jsonify({
                "status": "error",
                "message": f"Duplicate customer detected: phone {cleaned['phone']} is already registered (ID #{dup.id}, {dup.name}).",
                "errors": {"phone": "Phone number already exists."}
            }), 409

        if campaign_id is not None:
            cleaned["campaign_id"] = campaign_id

        customer = Customer(**cleaned)
        db.add(customer)
        db.commit()
        db.refresh(customer)

        prediction_dict = None
        assignment_result = None
        assignment_record = None

        if campaign_id is not None:
            _, prediction_dict = score_single_customer_for_campaign(customer, campaign_id, db)
            db.commit()

            assignment_result = auto_assign_customers_for_campaign(
                campaign_id=campaign_id,
                customer_ids=[customer.id],
                db=db
            )
            if assignment_result.get("assignments"):
                assignment_record = assignment_result["assignments"][0]

        status_map = compute_customer_statuses(db, [customer.id])
        enriched_cust = enrich_customer_dict(customer, status_map.get(customer.id))

        msg = f"Customer '{customer.name}' added successfully."
        if prediction_dict:
            pct = prediction_dict["subscription_percentage"]
            prio = prediction_dict["priority"]
            msg = f"Customer '{customer.name}' added & scored: {pct}% ({prio} Priority)"
            if assignment_record and assignment_record.get("agent_name"):
                msg += f" — Assigned to {assignment_record['agent_name']}."
            elif assignment_result and assignment_result.get("note"):
                msg += " — Awaiting agent assignment."

        return jsonify({
            "status": "success",
            "message": msg,
            "customer": enriched_cust,
            "prediction": prediction_dict,
            "assignment": assignment_record,
            "assignment_summary": assignment_result
        }), 201
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to create customer: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/customers/<int:customer_id>", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_get_customer"])
def api_get_customer(customer_id):
    """Returns detailed customer record with ML predictions, assignments, call history, and follow-ups."""
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter_by(id=customer_id).first()
        if not cust:
            return jsonify({"status": "error", "message": "Customer not found."}), 404

        status_map = compute_customer_statuses(db, [cust.id])
        cust_dict = enrich_customer_dict(cust, status_map.get(cust.id))

        preds = (
            db.query(Prediction, Campaign.name)
            .outerjoin(Campaign, Prediction.campaign_id == Campaign.id)
            .filter(Prediction.customer_id == customer_id)
            .order_by(Prediction.created_at.desc())
            .limit(5)
            .all()
        )
        assigns = (
            db.query(Assignment, User.full_name, Campaign.name)
            .join(User, Assignment.agent_id == User.id)
            .outerjoin(Campaign, Assignment.campaign_id == Campaign.id)
            .filter(Assignment.customer_id == customer_id)
            .order_by(Assignment.assigned_at.desc())
            .limit(5)
            .all()
        )
        calls = (
            db.query(CallLog, User, Campaign.name)
            .join(User, CallLog.agent_id == User.id)
            .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
            .filter(CallLog.customer_id == customer_id)
            .order_by(CallLog.called_at.desc())
            .limit(10)
            .all()
        )
        followups = (
            db.query(FollowUp, Campaign.name)
            .outerjoin(Campaign, FollowUp.campaign_id == Campaign.id)
            .filter(FollowUp.customer_id == customer_id)
            .order_by(FollowUp.scheduled_date.desc())
            .limit(10)
            .all()
        )

        cust_dict["predictions"] = [
            {**p.to_dict(), "campaign_name": camp_name}
            for p, camp_name in preds
        ]
        cust_dict["assignments"] = [
            {**a.to_dict(), "agent_name": agent_name, "campaign_name": camp_name}
            for a, agent_name, camp_name in assigns
        ]
        cust_dict["recent_calls"] = [
            {**log.to_dict(), "agent_name": agent.full_name, "campaign_name": camp_name}
            for log, agent, camp_name in calls
        ]
        cust_dict["followups"] = [
            {**f.to_dict(), "campaign_name": camp_name}
            for f, camp_name in followups
        ]

        return jsonify({"status": "success", "customer": cust_dict})
    finally:
        db.close()


@app.route("/api/customers/<int:customer_id>", methods=["PUT"])
@swag_from(SWAGGER_SPECS["api_update_customer"])
def api_update_customer(customer_id):
    """Updates an existing customer record after validation and duplicate detection."""
    data = request.get_json(silent=True) or {}
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter_by(id=customer_id).first()
        if not cust:
            return jsonify({"status": "error", "message": "Customer not found."}), 404

        # Merge existing customer attributes with incoming updates so partial or full PUT both work
        merged = cust.to_dict()
        merged.update(data)
        cleaned, errors = validate_customer_payload(merged)
        if errors:
            return jsonify({
                "status": "error",
                "message": "Customer validation failed.",
                "errors": errors
            }), 400

        dup = find_duplicate_customer(db, cleaned["phone"], exclude_customer_id=customer_id)
        if dup:
            return jsonify({
                "status": "error",
                "message": f"Duplicate phone number: {cleaned['phone']} is already assigned to customer #{dup.id}.",
                "errors": {"phone": "Phone number already exists."}
            }), 409

        for field, value in cleaned.items():
            setattr(cust, field, value)

        db.commit()
        db.refresh(cust)
        status_map = compute_customer_statuses(db, [cust.id])

        return jsonify({
            "status": "success",
            "message": f"Customer '{cust.name}' updated successfully.",
            "customer": enrich_customer_dict(cust, status_map.get(cust.id))
        })
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to update customer: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/customers/<int:customer_id>", methods=["DELETE"])
@swag_from(SWAGGER_SPECS["api_delete_customer"])
def api_delete_customer(customer_id):
    """
    Deletes a customer record if they have no historical call logs or follow-ups,
    preserving operational audit integrity.
    """
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter_by(id=customer_id).first()
        if not cust:
            return jsonify({"status": "error", "message": "Customer not found."}), 404

        has_calls = db.query(CallLog).filter_by(customer_id=customer_id).count() > 0
        has_followups = db.query(FollowUp).filter_by(customer_id=customer_id).count() > 0
        if has_calls or has_followups:
            return jsonify({
                "status": "error",
                "message": "Cannot delete customer with existing call logs or scheduled follow-ups. Historical records are preserved."
            }), 409

        cust_name = cust.name
        db.delete(cust)
        db.commit()

        return jsonify({
            "status": "success",
            "message": f"Customer '{cust_name}' deleted successfully."
        })
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to delete customer: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/customers/template", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_download_customer_template"])
def api_download_customer_template():
    """Downloads a pre-formatted CSV template matching the DB and XGBoost ML schema."""
    csv_content = generate_csv_template()
    return Response(
        csv_content,
        status=200,
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=campaigniq_customer_template.csv"
        }
    )


@app.route("/api/customers/import", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_import_customers_csv"])
def api_import_customers_csv():
    """
    Handles bulk CSV upload, validation, duplicate detection, transactional import,
    and automatic batch ML prediction + balanced agent assignment when campaign_id is provided.
    """
    if "file" not in request.files:
        return jsonify({"status": "error", "message": "No CSV file uploaded under 'file' field."}), 400

    uploaded = request.files["file"]
    filename = uploaded.filename or ""
    file_bytes = uploaded.read()

    raw_camp_id = request.form.get("campaign_id") or request.args.get("campaign_id")
    campaign_id = None
    if raw_camp_id is not None and str(raw_camp_id).strip() != "":
        try:
            campaign_id = int(raw_camp_id)
        except (ValueError, TypeError):
            return jsonify({"status": "error", "message": "Invalid campaign_id."}), 400

    db = SessionLocal()
    try:
        report = process_csv_import(
            file_bytes=file_bytes,
            filename=filename,
            db=db,
            campaign_id=campaign_id
        )
        msg = (
            f"CSV processed: {report['imported_count']} imported, "
            f"{report['duplicates_skipped']} duplicates skipped, "
            f"{report['invalid_rows_count']} invalid"
        )
        if campaign_id is not None:
            assigned_cnt = (report.get("assignment_summary") or {}).get("total_assignments_created", 0)
            msg += f", {report['predicted_count']} predicted, {assigned_cnt} assigned."
        else:
            msg += "."

        return jsonify({
            "status": "success",
            "message": msg,
            "import_report": report
        }), 200
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": f"Unexpected CSV import error: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/customers/import/<string:import_id>", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_get_import_report"])
def api_get_import_report(import_id):
    """Returns summary report for a completed CSV bulk import."""
    report = get_import_report(import_id)
    if not report:
        return jsonify({"status": "error", "message": "Import report not found."}), 404
    return jsonify({"status": "success", "import_report": report})


@app.route("/api/customers/import/<string:import_id>/rejected", methods=["GET"])
@swag_from(SWAGGER_SPECS["api_download_rejected_csv"])
def api_download_rejected_csv(import_id):
    """Downloads rejected/duplicate rows and error reasons as a CSV file."""
    csv_content = generate_rejected_rows_csv(import_id)
    if csv_content is None:
        return jsonify({"status": "error", "message": "Import report not found."}), 404

    return Response(
        csv_content,
        status=200,
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=campaigniq_rejected_rows_{import_id[:8]}.csv"
        }
    )


@app.route("/api/customers/score-and-assign-unassigned", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_score_and_assign_unassigned"])
def api_score_and_assign_unassigned():
    """
    Passes any unassigned customers through the XGBoost ML model to generate
    their subscription probability percentage and priority, then assigns them
    to active agents via workload balancing.
    """
    data = request.get_json(silent=True) or {}
    raw_camp_id = data.get("campaign_id")
    campaign_id = None
    if raw_camp_id is not None and str(raw_camp_id).strip() != "":
        try:
            campaign_id = int(raw_camp_id)
        except (ValueError, TypeError):
            return jsonify({"status": "error", "message": "Invalid campaign_id."}), 400

    db = SessionLocal()
    try:
        res = score_and_assign_unassigned_customers(db=db, campaign_id=campaign_id)
        msg = (
            f"Processed {res['customers_found']} unassigned customer(s) in '{res['campaign_name']}': "
            f"{res['predictions_created']} scored by ML, {res['total_assignments_created']} assigned to agents."
        )
        return jsonify({
            "status": "success",
            "message": msg,
            "data": res
        }), 200
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to score and assign unassigned customers: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/predict/single", methods=["POST"])
@swag_from(SWAGGER_SPECS["api_predict_single"])
def api_predict_single():
    """Scores a single customer JSON without creating a campaign."""
    data = request.get_json() or {}
    try:
        result = predict_single(data)
        return jsonify({"status": "success", "prediction": result})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400


# --------------------------------------------------
# AUTHENTICATION & AGENT MANAGEMENT ENDPOINTS
# --------------------------------------------------

@app.route("/api/auth/login", methods=["POST"])
@swag_from(SWAGGER_SPECS["login"])
def login():
    """Validates user credentials and initiates session."""
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify({"status": "error", "message": "Username and password are required."}), 400

    db = SessionLocal()
    try:
        user = db.query(User).filter_by(username=username).first()
        if not user or not user.check_password(password):
            return jsonify({"status": "error", "message": "Invalid username or password."}), 401

        if not user.is_active:
            return jsonify({"status": "error", "message": "User account is deactivated."}), 403

        session["user_id"] = user.id
        session["role"] = user.role

        return jsonify({
            "status": "success",
            "message": f"Welcome back, {user.full_name}!",
            "user": user.to_dict()
        })
    finally:
        db.close()


@app.route("/api/auth/me", methods=["GET"])
@swag_from(SWAGGER_SPECS["current_user"])
def current_user():
    """Returns authenticated user profile."""
    user_id = session.get("user_id")
    # Also support ?user_id= query param for API clients/testing
    if not user_id:
        user_id = request.args.get("user_id", type=int)

    if not user_id:
        return jsonify({"status": "error", "message": "Not authenticated."}), 401

    db = SessionLocal()
    try:
        user = db.query(User).filter_by(id=user_id).first()
        if not user:
            return jsonify({"status": "error", "message": "User not found."}), 404
        return jsonify({"status": "success", "user": user.to_dict()})
    finally:
        db.close()


@app.route("/api/auth/logout", methods=["POST"])
@swag_from(SWAGGER_SPECS["logout"])
def logout():
    """Clears user session."""
    session.clear()
    return jsonify({"status": "success", "message": "Logged out successfully."})


@app.route("/api/agents", methods=["GET"])
@swag_from(SWAGGER_SPECS["list_agents"])
def list_agents():
    """Lists calling agents with live workload, capacity, and performance metrics."""
    db = SessionLocal()
    try:
        agents = db.query(User).filter_by(role="agent").order_by(User.id.asc()).all()
        results = []
        for agent in agents:
            a_dict = agent.to_dict()
            pending_load = db.query(Assignment).filter_by(agent_id=agent.id, status="pending").count()
            in_progress_load = db.query(Assignment).filter_by(agent_id=agent.id, status="in_progress").count()
            active_workload = pending_load + in_progress_load
            max_cap = agent.max_capacity if (agent.max_capacity and agent.max_capacity > 0) else 50
            calls_completed = db.query(CallLog).filter_by(agent_id=agent.id).count()
            subscriptions = db.query(CallLog).filter_by(agent_id=agent.id, call_outcome="Subscribed").count()

            a_dict["pending_load"] = pending_load
            a_dict["in_progress_load"] = in_progress_load
            a_dict["active_workload"] = active_workload
            a_dict["max_capacity"] = max_cap
            a_dict["available_capacity"] = max(0, max_cap - active_workload) if agent.is_active else 0
            a_dict["total_assigned"] = db.query(Assignment).filter_by(agent_id=agent.id).count()
            a_dict["calls_completed"] = calls_completed
            a_dict["subscriptions"] = subscriptions
            a_dict["conversion_rate"] = round((subscriptions / calls_completed) * 100, 2) if calls_completed > 0 else 0.0
            results.append(a_dict)
        return jsonify({"status": "success", "agents": results})
    finally:
        db.close()


@app.route("/api/agents/<int:agent_id>", methods=["PUT", "PATCH"])
@swag_from(SWAGGER_SPECS["update_agent_settings"])
def update_agent_settings(agent_id):
    """Updates an agent's active status or workload capacity."""
    data = request.get_json() or {}
    db = SessionLocal()
    try:
        agent = db.query(User).filter_by(id=agent_id, role="agent").first()
        if not agent:
            return jsonify({"status": "error", "message": "Agent not found."}), 404

        if "is_active" in data:
            agent.is_active = bool(data["is_active"])
        if "max_capacity" in data and data["max_capacity"] is not None:
            try:
                cap = int(data["max_capacity"])
                if cap < 1 or cap > 1000:
                    raise ValueError()
                agent.max_capacity = cap
            except (ValueError, TypeError):
                return jsonify({"status": "error", "message": "max_capacity must be between 1 and 1000."}), 400

        db.commit()
        db.refresh(agent)
        return jsonify({
            "status": "success",
            "message": f"Agent '{agent.full_name}' updated.",
            "agent": agent.to_dict()
        })
    finally:
        db.close()


# --------------------------------------------------
# WORKLOAD DISTRIBUTION ENDPOINTS (Team Leader)
# --------------------------------------------------

@app.route("/api/assignments/preview", methods=["POST"])
@swag_from(SWAGGER_SPECS["preview_assignments"])
def preview_assignments():
    """Previews smart workload distribution across agents without saving."""
    data = request.get_json() or {}
    campaign_id = data.get("campaign_id")
    agent_ids = data.get("agent_ids")
    max_per_agent = data.get("max_per_agent")

    if not campaign_id:
        return jsonify({"status": "error", "message": "campaign_id is required."}), 400

    db = SessionLocal()
    try:
        preview = preview_workload_distribution(
            campaign_id=campaign_id,
            db=db,
            agent_ids=agent_ids,
            max_per_agent=max_per_agent
        )
        return jsonify({"status": "success", "preview": preview})
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        db.close()


@app.route("/api/assignments/distribute", methods=["POST"])
@swag_from(SWAGGER_SPECS["distribute_assignments"])
def distribute_assignments():
    """Commits workload distribution to database."""
    data = request.get_json() or {}
    campaign_id = data.get("campaign_id")
    agent_ids = data.get("agent_ids")
    max_per_agent = data.get("max_per_agent")

    if not campaign_id:
        return jsonify({"status": "error", "message": "campaign_id is required."}), 400

    db = SessionLocal()
    try:
        result = execute_workload_distribution(
            campaign_id=campaign_id,
            db=db,
            agent_ids=agent_ids,
            max_per_agent=max_per_agent
        )
        preds_cnt = result.get("predictions_created", 0)
        assigned_cnt = result.get("total_assignments_created", 0)
        msg = (
            f"Scored {preds_cnt} unpredicted customer(s) via ML and assigned {assigned_cnt} customer(s) to agents."
            if preds_cnt > 0
            else f"Workload distributed: {assigned_cnt} customer(s) assigned to agents."
        )
        return jsonify({
            "status": "success",
            "message": msg,
            "data": result
        })
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        db.close()


@app.route("/api/assignments", methods=["GET"])
@swag_from(SWAGGER_SPECS["list_assignments"])
def list_assignments():
    """Lists assignments with campaign context, summary counts, and agent workload."""
    campaign_id = request.args.get("campaign_id", type=int)
    agent_id = request.args.get("agent_id", type=int)
    status_filter = request.args.get("status")

    db = SessionLocal()
    try:
        query = (
            db.query(Assignment, Customer, User, Campaign)
            .join(Customer, Assignment.customer_id == Customer.id)
            .join(User, Assignment.agent_id == User.id)
            .join(Campaign, Assignment.campaign_id == Campaign.id)
        )
        if campaign_id:
            query = query.filter(Assignment.campaign_id == campaign_id)
        if agent_id:
            query = query.filter(Assignment.agent_id == agent_id)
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

        # Compute summary and agent workload
        if campaign_id:
            total_preds = db.query(Prediction).filter_by(campaign_id=campaign_id).count()
            total_assigned_camp = db.query(Assignment).filter_by(campaign_id=campaign_id).count()
            awaiting = max(0, total_preds - total_assigned_camp)
        else:
            from sqlalchemy import func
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
                db.query(Assignment).filter_by(campaign_id=campaign_id, agent_id=aid).count()
                if campaign_id else w["pending_load"] + w["in_progress_load"] + w["completed_load"]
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

        return jsonify({
            "status": "success",
            "count": len(results),
            "summary": {
                "total_assigned": len(results),
                "pending": pending_cnt,
                "in_progress": in_prog_cnt,
                "completed": completed_cnt,
                "awaiting_assignment": awaiting
            },
            "agent_workload": agent_workload,
            "assignments": results
        })
    finally:
        db.close()


@app.route("/api/assignments/<int:assignment_id>/reassign", methods=["POST", "PUT", "PATCH"])
@swag_from(SWAGGER_SPECS["api_reassign_assignment"])
def api_reassign_assignment(assignment_id):
    """Allows the Team Leader to manually reassign a customer assignment to another active agent."""
    data = request.get_json() or {}
    new_agent_id = data.get("agent_id")
    if not new_agent_id:
        return jsonify({"status": "error", "message": "agent_id is required."}), 400

    db = SessionLocal()
    try:
        updated = reassign_customer_assignment(
            assignment_id=assignment_id,
            new_agent_id=int(new_agent_id),
            db=db
        )
        return jsonify({
            "status": "success",
            "message": f"Customer reassigned to {updated['agent_name']} successfully.",
            "assignment": updated
        })
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Reassignment failed: {str(e)}"}), 500
    finally:
        db.close()


# --------------------------------------------------
# CALLING AGENT WORKSPACE ENDPOINTS
# --------------------------------------------------

@app.route("/api/agent/queue", methods=["GET"])
@swag_from(SWAGGER_SPECS["agent_calling_queue"])
def agent_calling_queue():
    """Returns the logged-in agent's calling queue sorted by priority."""
    agent_id = request.args.get("agent_id", type=int) or session.get("user_id")
    status_filter = request.args.get("status", "pending")
    campaign_id = request.args.get("campaign_id", type=int)

    if not agent_id:
        return jsonify({"status": "error", "message": "agent_id is required."}), 400

    db = SessionLocal()
    try:
        queue = get_agent_calling_queue(
            agent_id=agent_id,
            db=db,
            status_filter=status_filter,
            campaign_id=campaign_id
        )
        return jsonify({"status": "success", "agent_id": agent_id, "count": len(queue), "queue": queue})
    finally:
        db.close()


@app.route("/api/agent/next-call", methods=["GET"])
@swag_from(SWAGGER_SPECS["smart_next_call"])
def smart_next_call():
    """Smart Next Call recommendation based on due follow-ups and ML priority."""
    agent_id = request.args.get("agent_id", type=int) or session.get("user_id")

    if not agent_id:
        return jsonify({"status": "error", "message": "agent_id is required."}), 400

    db = SessionLocal()
    try:
        next_call = get_smart_next_recommended_call(agent_id=agent_id, db=db)
        if not next_call:
            return jsonify({
                "status": "success",
                "message": "No pending calls remaining in queue. Great job!",
                "next_customer": None
            })
        return jsonify({
            "status": "success",
            "next_customer": next_call
        })
    finally:
        db.close()


# --------------------------------------------------
# CALL LOGGING & OUTCOME DISPOSITION ENDPOINTS
# --------------------------------------------------

@app.route("/api/calls/log", methods=["POST"])
@swag_from(SWAGGER_SPECS["log_call_outcome"])
def log_call_outcome():
    """
    Records customer contact result:
    1. Validates call outcome ('Interested', 'Not Interested', 'Unreachable', 'Follow-up Required', 'Subscribed').
    2. Inserts record into call_logs table.
    3. Updates assignment status to 'completed' or 'in_progress'.
    4. Automatically creates FollowUp record if outcome is 'Follow-up Required'.
    """
    data = request.get_json() or {}
    assignment_id = data.get("assignment_id")
    customer_id = data.get("customer_id")
    agent_id = data.get("agent_id") or session.get("user_id")
    campaign_id = data.get("campaign_id")
    call_outcome = data.get("call_outcome")
    duration_seconds = int(data.get("duration_seconds", 0))
    remarks = data.get("remarks", "")
    followup_date_str = data.get("followup_date")

    valid_outcomes = ["Interested", "Not Interested", "Unreachable", "Follow-up Required", "Subscribed"]
    if not call_outcome or call_outcome not in valid_outcomes:
        return jsonify({
            "status": "error",
            "message": f"Invalid call outcome. Must be one of: {', '.join(valid_outcomes)}"
        }), 400

    if not customer_id or not agent_id:
        return jsonify({"status": "error", "message": "customer_id and agent_id are required."}), 400

    db = SessionLocal()
    try:
        # Create CallLog entry
        log_entry = CallLog(
            assignment_id=assignment_id,
            customer_id=customer_id,
            agent_id=agent_id,
            campaign_id=campaign_id,
            call_outcome=call_outcome,
            duration_seconds=duration_seconds,
            remarks=remarks,
            called_at=utc_now()
        )
        db.add(log_entry)
        db.flush()

        # Resolve prior pending follow-ups for this customer (scoped by campaign if provided)
        prior_fu_q = db.query(FollowUp).filter_by(customer_id=customer_id, status="pending")
        if campaign_id:
            prior_fu_q = prior_fu_q.filter_by(campaign_id=campaign_id)
        for pfu in prior_fu_q.all():
            pfu.status = "completed"
            pfu.resolved_at = utc_now()

        # Update assignment status scoped strictly to this campaign (or explicit assignment_id)
        assign_q = (
            db.query(Assignment)
            .filter_by(customer_id=customer_id)
            .filter(Assignment.status != "completed")
        )
        if campaign_id:
            assign_q = assign_q.filter(Assignment.campaign_id == campaign_id)
        elif assignment_id:
            assign_q = assign_q.filter(Assignment.id == assignment_id)

        customer_assignments = assign_q.all()
        for ca in customer_assignments:
            if call_outcome == "Follow-up Required":
                if ca.agent_id == agent_id:
                    ca.status = "in_progress"
                else:
                    ca.status = "completed"
                    ca.completed_at = utc_now()
            else:
                ca.status = "completed"
                ca.completed_at = utc_now()

        # If assignment_id was explicitly provided and not in customer_assignments, update it too
        if assignment_id:
            specific_assign = db.query(Assignment).filter_by(id=assignment_id).first()
            if specific_assign and specific_assign not in customer_assignments:
                if call_outcome == "Follow-up Required":
                    specific_assign.status = "in_progress"
                else:
                    specific_assign.status = "completed"
                    specific_assign.completed_at = utc_now()

        # Create Follow-up if needed
        followup_created = None
        if call_outcome == "Follow-up Required" or followup_date_str:
            try:
                if followup_date_str:
                    sched_dt = datetime.fromisoformat(followup_date_str.replace("Z", "+00:00")).replace(tzinfo=None)
                else:
                    # Default callback: tomorrow same time
                    from datetime import timedelta
                    sched_dt = utc_now() + timedelta(days=1)

                followup = FollowUp(
                    customer_id=customer_id,
                    agent_id=agent_id,
                    campaign_id=campaign_id,
                    call_log_id=log_entry.id,
                    scheduled_date=sched_dt,
                    notes=remarks or "Scheduled callback requested by customer.",
                    status="pending"
                )
                db.add(followup)
                db.flush()
                followup_created = followup.to_dict()
            except Exception as fe:
                print(f"Warning: could not parse followup date: {fe}")

        db.commit()
        db.refresh(log_entry)

        return jsonify({
            "status": "success",
            "message": "Call outcome logged successfully.",
            "call_log": log_entry.to_dict(),
            "followup": followup_created
        }), 201

    except Exception as e:
        db.rollback()
        return jsonify({"status": "error", "message": f"Failed to log call: {str(e)}"}), 500
    finally:
        db.close()


@app.route("/api/calls", methods=["GET"])
@swag_from(SWAGGER_SPECS["list_calls"])
def list_calls():
    """Lists call history with customer and campaign details."""
    agent_id = request.args.get("agent_id", type=int)
    campaign_id = request.args.get("campaign_id", type=int)

    db = SessionLocal()
    try:
        query = (
            db.query(CallLog, Customer, User, Campaign.name)
            .join(Customer, CallLog.customer_id == Customer.id)
            .join(User, CallLog.agent_id == User.id)
            .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
        )
        if agent_id:
            query = query.filter(CallLog.agent_id == agent_id)
        if campaign_id:
            query = query.filter(CallLog.campaign_id == campaign_id)

        records = query.order_by(CallLog.called_at.desc()).limit(100).all()
        results = []
        for log, cust, agent, camp_name in records:
            item = log.to_dict()
            item["customer_name"] = cust.name
            item["customer_phone"] = cust.phone
            item["agent_name"] = agent.full_name
            item["campaign_name"] = camp_name
            results.append(item)
        return jsonify({"status": "success", "count": len(results), "calls": results})
    finally:
        db.close()


# --------------------------------------------------
# FOLLOW-UP MANAGEMENT ENDPOINTS
# --------------------------------------------------

@app.route("/api/followups", methods=["GET"])
@swag_from(SWAGGER_SPECS["list_followups"])
def list_followups():
    """Lists pending and overdue follow-ups."""
    agent_id = request.args.get("agent_id", type=int)
    campaign_id = request.args.get("campaign_id", type=int)
    status_filter = request.args.get("status")

    db = SessionLocal()
    try:
        query = (
            db.query(FollowUp, Customer, User, Campaign.name)
            .join(Customer, FollowUp.customer_id == Customer.id)
            .join(User, FollowUp.agent_id == User.id)
            .outerjoin(Campaign, FollowUp.campaign_id == Campaign.id)
        )

        if agent_id:
            query = query.filter(FollowUp.agent_id == agent_id)
        if campaign_id:
            query = query.filter(FollowUp.campaign_id == campaign_id)
        if status_filter:
            query = query.filter(FollowUp.status == status_filter)

        records = query.order_by(FollowUp.scheduled_date.asc()).all()
        now = utc_now()
        results = []
        for fu, cust, agent, camp_name in records:
            item = fu.to_dict()
            item["customer_name"] = cust.name
            item["customer_phone"] = cust.phone
            item["agent_name"] = agent.full_name
            item["campaign_name"] = camp_name
            item["is_overdue"] = (fu.status == "pending" and fu.scheduled_date < now)
            results.append(item)
        return jsonify({"status": "success", "count": len(results), "followups": results})
    finally:
        db.close()


@app.route("/api/followups/<int:followup_id>/complete", methods=["POST"])
@swag_from(SWAGGER_SPECS["resolve_followup"])
def resolve_followup(followup_id):
    """Marks a follow-up as completed."""
    db = SessionLocal()
    try:
        fu = db.query(FollowUp).filter_by(id=followup_id).first()
        if not fu:
            return jsonify({"status": "error", "message": "Follow-up not found."}), 404

        fu.status = "completed"
        fu.resolved_at = utc_now()
        db.commit()
        return jsonify({"status": "success", "message": "Follow-up completed.", "followup": fu.to_dict()})
    finally:
        db.close()


# --------------------------------------------------
# OPERATIONAL ANALYTICS & DASHBOARD KPI ENDPOINTS
# --------------------------------------------------

@app.route("/api/analytics/leader-dashboard", methods=["GET"])
@swag_from(SWAGGER_SPECS["leader_dashboard_analytics"])
def leader_dashboard_analytics():
    """Returns dynamic, database-driven KPIs for the Team Leader Dashboard."""
    campaign_id = request.args.get("campaign_id", type=int)
    db = SessionLocal()
    try:
        data = get_team_leader_analytics(db=db, campaign_id=campaign_id)
        return jsonify({"status": "success", "analytics": data})
    finally:
        db.close()


@app.route("/api/analytics/agent-dashboard", methods=["GET"])
@swag_from(SWAGGER_SPECS["agent_dashboard_analytics"])
def agent_dashboard_analytics():
    """Returns personal metrics and calling history for a Calling Agent."""
    agent_id = request.args.get("agent_id", type=int) or session.get("user_id")

    if not agent_id:
        return jsonify({"status": "error", "message": "agent_id is required."}), 400

    db = SessionLocal()
    try:
        data = get_agent_personal_analytics(agent_id=agent_id, db=db)
        return jsonify({"status": "success", "agent_id": agent_id, "analytics": data})
    finally:
        db.close()


# Initialize database schema upon module load
with app.app_context():
    init_db()


if __name__ == "__main__":
    print("\nStarting CampaignIQ Flask Server on http://127.0.0.1:5000 ...")
    app.run(host="127.0.0.1", port=5000, debug=True)


