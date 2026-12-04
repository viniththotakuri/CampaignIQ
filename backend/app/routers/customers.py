"""Customer Management, Bulk CSV Import, & Unassigned Scoring Router."""

import math
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Assignment, CallLog, Campaign, Customer, FollowUp, Prediction, User
from ..schemas.customer import CustomerPayload, ScoreUnassignedRequest
from ..services.assignment_service import (
    auto_assign_customers_for_campaign,
    score_and_assign_unassigned_customers,
)
from ..services.campaign_service import score_single_customer_for_campaign
from ..services.customer_service import (
    compute_customer_statuses,
    enrich_customer_dict,
    find_duplicate_customer,
    generate_csv_template,
    generate_rejected_rows_csv,
    get_import_report,
    process_csv_import,
    validate_customer_payload,
)
from ..utils.errors import APIError

router = APIRouter(prefix="/api/customers", tags=["Customer Management APIs"])


def _opt_int(val: Optional[str]) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


@router.get("", summary="List customers with search, filters, and pagination")
def api_list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str = Query(default=""),
    job: str = Query(default=""),
    education: str = Query(default=""),
    marital: str = Query(default=""),
    housing: str = Query(default=""),
    loan: str = Query(default=""),
    poutcome: str = Query(default=""),
    status: str = Query(default=""),
    campaign_id: Optional[str] = Query(default=None),
    sort: str = Query(default="id_asc"),
    db: Session = Depends(get_db),
):
    """Returns paginated list of bank customer records with search and operational status enrichment."""
    campaign_filter = _opt_int(campaign_id)
    search_term = search.strip()
    job_filter = job.strip()
    education_filter = education.strip()
    marital_filter = marital.strip()
    housing_filter = housing.strip()
    loan_filter = loan.strip()
    poutcome_filter = poutcome.strip()
    status_filter = status.strip()

    has_filters = any([
        campaign_filter, search_term, job_filter, education_filter,
        marital_filter, housing_filter, loan_filter, poutcome_filter,
    ])

    query = db.query(Customer)

    if campaign_filter:
        pred_cids = select(Prediction.customer_id).filter_by(campaign_id=campaign_filter)
        assign_cids = select(Assignment.customer_id).filter_by(campaign_id=campaign_filter)
        query = query.filter(
            (Customer.campaign_id == campaign_filter)
            | (Customer.id.in_(pred_cids))
            | (Customer.id.in_(assign_cids))
        )

    if search_term:
        search_pattern = f"%{search_term}%"
        if search_term.isdigit():
            query = query.filter(
                (Customer.id == int(search_term))
                | (Customer.name.ilike(search_pattern))
                | (Customer.phone.ilike(search_pattern))
                | (Customer.job.ilike(search_pattern))
            )
        else:
            query = query.filter(
                (Customer.name.ilike(search_pattern))
                | (Customer.phone.ilike(search_pattern))
                | (Customer.job.ilike(search_pattern))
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

    order_col = Customer.id.desc() if sort.strip() == "newest" else Customer.id.asc()

    if status_filter:
        total_pool = int(db.query(func.count(Customer.id)).scalar() or 0)
        all_matching = query.order_by(order_col).all()
        matching_ids = [c.id for c in all_matching]
        status_map = compute_customer_statuses(db, matching_ids)
        filtered_customers = [
            c for c in all_matching
            if status_map.get(c.id, {}).get("customer_status", "New").lower() == status_filter.lower()
        ]
        total_count = len(filtered_customers)
        total_pages = math.ceil(total_count / page_size) if total_count > 0 else 1
        start_idx = (page - 1) * page_size
        page_customers = filtered_customers[start_idx:start_idx + page_size]
    else:
        total_count = int(query.count() or 0)
        total_pool = total_count if not has_filters else int(db.query(func.count(Customer.id)).scalar() or 0)
        total_pages = math.ceil(total_count / page_size) if total_count > 0 else 1
        start_idx = (page - 1) * page_size
        page_customers = query.order_by(order_col).offset(start_idx).limit(page_size).all()
        status_map = compute_customer_statuses(db, [c.id for c in page_customers])

    enriched = [
        enrich_customer_dict(c, status_map.get(c.id))
        for c in page_customers
    ]

    return {
        "status": "success",
        "page": page,
        "page_size": page_size,
        "total_pool": total_pool,
        "total_count": total_count,
        "total_pages": total_pages,
        "count": len(enriched),
        "customers": enriched,
    }


@router.post("", summary="Create a single customer (with optional active-campaign ML scoring & assignment)", status_code=201)
def api_create_customer(payload: CustomerPayload, db: Session = Depends(get_db)):
    """
    Creates a single new customer record after strict validation and duplicate check.
    When campaign_id is provided:
    - Requires an active campaign.
    - Associates the customer with that campaign.
    - Automatically runs the existing XGBoost model to generate probability & priority.
    - Automatically assigns the customer to an active agent using workload balancing.
    """
    data = payload.model_dump()
    raw_campaign_id = data.get("campaign_id")
    campaign_id = None
    if raw_campaign_id is not None and str(raw_campaign_id).strip() != "":
        try:
            campaign_id = int(raw_campaign_id)
        except (ValueError, TypeError):
            raise APIError(
                "Invalid campaign_id.",
                status_code=400,
                errors={"campaign_id": "Please select a valid active campaign."},
            )

    cleaned, errors = validate_customer_payload(data)
    if errors:
        raise APIError(
            "Customer validation failed. Please check highlighted fields.",
            status_code=400,
            errors=errors,
        )

    try:
        if campaign_id is not None:
            campaign_obj = db.query(Campaign).filter_by(id=campaign_id).first()
            if not campaign_obj:
                raise APIError(
                    f"Selected campaign (ID {campaign_id}) not found.",
                    status_code=400,
                    errors={"campaign_id": "Campaign not found."},
                )
            if campaign_obj.status != "active":
                raise APIError(
                    f"Campaign '{campaign_obj.name}' is '{campaign_obj.status}'. Only active campaigns can receive new customers.",
                    status_code=400,
                    errors={"campaign_id": "Selected campaign must be active."},
                )

        dup = find_duplicate_customer(db, cleaned["phone"])
        if dup:
            raise APIError(
                f"Duplicate customer detected: phone {cleaned['phone']} is already registered (ID #{dup.id}, {dup.name}).",
                status_code=409,
                errors={"phone": "Phone number already exists."},
            )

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
                db=db,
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

        return JSONResponse(
            status_code=201,
            content={
                "status": "success",
                "message": msg,
                "customer": enriched_cust,
                "prediction": prediction_dict,
                "assignment": assignment_record,
                "assignment_summary": assignment_result,
            },
        )
    except APIError:
        raise
    except Exception as exc:
        db.rollback()
        raise APIError(f"Failed to create customer: {str(exc)}", status_code=500)


@router.get("/template", summary="Download CSV customer import template")
def api_download_customer_template():
    """Downloads a pre-formatted CSV template matching the DB and XGBoost ML schema."""
    csv_content = generate_csv_template()
    return Response(
        content=csv_content,
        status_code=200,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=campaigniq_customer_template.csv"},
    )


@router.post("/import", summary="Bulk import customers via CSV with automatic ML scoring & assignment")
async def api_import_customers_csv(
    file: Optional[UploadFile] = File(default=None),
    campaign_id_form: Optional[str] = Form(default=None, alias="campaign_id"),
    campaign_id_query: Optional[str] = Query(default=None, alias="campaign_id"),
    db: Session = Depends(get_db),
):
    """Handles bulk CSV upload, validation, duplicate detection, transactional import, and ML scoring."""
    if file is None:
        raise APIError("No CSV file uploaded under 'file' field.", status_code=400)

    filename = file.filename or ""
    file_bytes = await file.read()

    raw_camp_id = campaign_id_form if (campaign_id_form is not None and str(campaign_id_form).strip() != "") else campaign_id_query
    campaign_id = None
    if raw_camp_id is not None and str(raw_camp_id).strip() != "":
        try:
            campaign_id = int(raw_camp_id)
        except (ValueError, TypeError):
            raise APIError("Invalid campaign_id.", status_code=400)

    try:
        report = process_csv_import(
            file_bytes=file_bytes,
            filename=filename,
            db=db,
            campaign_id=campaign_id,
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

        return {
            "status": "success",
            "message": msg,
            "import_report": report,
        }
    except ValueError as exc:
        raise APIError(str(exc), status_code=400)
    except RuntimeError as exc:
        raise APIError(str(exc), status_code=500)
    except Exception as exc:
        raise APIError(f"Unexpected CSV import error: {str(exc)}", status_code=500)


@router.get("/import/{import_id}", summary="Get CSV import summary report")
def api_get_import_report(import_id: str):
    """Returns summary report for a completed CSV bulk import."""
    report = get_import_report(import_id)
    if not report:
        raise APIError("Import report not found.", status_code=404)
    return {"status": "success", "import_report": report}


@router.get("/import/{import_id}/rejected", summary="Download rejected CSV rows report")
def api_download_rejected_csv(import_id: str):
    """Downloads rejected/duplicate rows and error reasons as a CSV file."""
    csv_content = generate_rejected_rows_csv(import_id)
    if csv_content is None:
        raise APIError("Import report not found.", status_code=404)

    return Response(
        content=csv_content,
        status_code=200,
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=campaigniq_rejected_rows_{import_id[:8]}.csv"
        },
    )


@router.post("/score-and-assign-unassigned", summary="Score unassigned customers with ML & balance across agents")
def api_score_and_assign_unassigned(
    payload: Optional[ScoreUnassignedRequest] = Body(default=None),
    db: Session = Depends(get_db),
):
    """Passes unassigned customers through XGBoost ML and assigns them to active agents."""
    raw_camp_id = payload.campaign_id if payload else None
    campaign_id = None
    if raw_camp_id is not None and str(raw_camp_id).strip() != "":
        try:
            campaign_id = int(raw_camp_id)
        except (ValueError, TypeError):
            raise APIError("Invalid campaign_id.", status_code=400)

    try:
        res = score_and_assign_unassigned_customers(db=db, campaign_id=campaign_id)
        msg = (
            f"Processed {res['customers_found']} unassigned customer(s) in '{res['campaign_name']}': "
            f"{res['predictions_created']} scored by ML, {res['total_assignments_created']} assigned to agents."
        )
        return {
            "status": "success",
            "message": msg,
            "data": res,
        }
    except ValueError as exc:
        raise APIError(str(exc), status_code=400)
    except Exception as exc:
        db.rollback()
        raise APIError(f"Failed to score and assign unassigned customers: {str(exc)}", status_code=500)


@router.get("/{customer_id}", summary="Get customer detail with predictions, assignments, calls, and follow-ups")
def api_get_customer(customer_id: int, db: Session = Depends(get_db)):
    """Returns detailed customer record with ML predictions, assignments, call history, and follow-ups."""
    cust = db.query(Customer).filter_by(id=customer_id).first()
    if not cust:
        raise APIError("Customer not found.", status_code=404)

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

    return {"status": "success", "customer": cust_dict}


@router.put("/{customer_id}", summary="Update an existing customer")
def api_update_customer(customer_id: int, payload: CustomerPayload, db: Session = Depends(get_db)):
    """Updates an existing customer record after validation and duplicate detection."""
    data = payload.model_dump(exclude_unset=True)
    cust = db.query(Customer).filter_by(id=customer_id).first()
    if not cust:
        raise APIError("Customer not found.", status_code=404)

    try:
        merged = cust.to_dict()
        merged.update(data)
        cleaned, errors = validate_customer_payload(merged)
        if errors:
            raise APIError(
                "Customer validation failed.",
                status_code=400,
                errors=errors,
            )

        dup = find_duplicate_customer(db, cleaned["phone"], exclude_customer_id=customer_id)
        if dup:
            raise APIError(
                f"Duplicate phone number: {cleaned['phone']} is already assigned to customer #{dup.id}.",
                status_code=409,
                errors={"phone": "Phone number already exists."},
            )

        for field, value in cleaned.items():
            setattr(cust, field, value)

        db.commit()
        db.refresh(cust)
        status_map = compute_customer_statuses(db, [cust.id])

        return {
            "status": "success",
            "message": f"Customer '{cust.name}' updated successfully.",
            "customer": enrich_customer_dict(cust, status_map.get(cust.id)),
        }
    except APIError:
        raise
    except Exception as exc:
        db.rollback()
        raise APIError(f"Failed to update customer: {str(exc)}", status_code=500)


@router.delete("/{customer_id}", summary="Delete a customer without historical call logs or follow-ups")
def api_delete_customer(customer_id: int, db: Session = Depends(get_db)):
    """Deletes a customer record if they have no historical call logs or follow-ups."""
    cust = db.query(Customer).filter_by(id=customer_id).first()
    if not cust:
        raise APIError("Customer not found.", status_code=404)

    has_calls = db.query(CallLog).filter_by(customer_id=customer_id).count() > 0
    has_followups = db.query(FollowUp).filter_by(customer_id=customer_id).count() > 0
    if has_calls or has_followups:
        raise APIError(
            "Cannot delete customer with existing call logs or scheduled follow-ups. Historical records are preserved.",
            status_code=409,
        )

    try:
        cust_name = cust.name
        db.delete(cust)
        db.commit()
        return {
            "status": "success",
            "message": f"Customer '{cust_name}' deleted successfully.",
        }
    except Exception as exc:
        db.rollback()
        raise APIError(f"Failed to delete customer: {str(exc)}", status_code=500)
