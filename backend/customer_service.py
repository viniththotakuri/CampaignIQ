"""
Customer Management & Bulk CSV Import Service for CampaignIQ
PS-8 Banking Call Center Intelligence System

Provides:
1. Strict schema & ML-feature validation for manual entry and CSV import
2. Duplicate customer detection (normalized phone matching)
3. Safe transactional CSV bulk import with detailed row-level error reporting
4. Downloadable CSV template and rejected-rows error report generation
5. Dynamic customer status resolution from operational tables (CallLog, Assignment, Prediction)
"""

import csv
import io
import math
import re
import uuid
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session
from sqlalchemy import desc

from models import Customer, Campaign, Prediction, Assignment, CallLog, FollowUp, User
from ml_engine import batch_score_customers
from assignment_service import auto_assign_customers_for_campaign

# ---------------------------------------------------------------------------
# VALIDATION CONSTANTS (Aligned strictly with trained XGBoost preprocessor)
# ---------------------------------------------------------------------------

VALID_JOBS = {
    "admin.", "blue-collar", "entrepreneur", "housemaid", "management",
    "retired", "self-employed", "services", "student", "technician",
    "unemployed", "unknown"
}

VALID_MARITAL = {"divorced", "married", "single", "unknown"}

VALID_EDUCATION = {
    "basic.4y", "basic.6y", "basic.9y", "high.school", "illiterate",
    "professional.course", "university.degree", "unknown"
}

VALID_YES_NO_UNKNOWN = {"no", "yes", "unknown"}

VALID_CONTACT = {"cellular", "telephone"}

VALID_MONTHS = {"mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"}

VALID_DAYS = {"mon", "tue", "wed", "thu", "fri"}

VALID_POUTCOME = {"failure", "nonexistent", "success"}

PLACEHOLDER_STRINGS = {"string", "none", "null", "undefined", "nan", "n/a", "na"}

REQUIRED_FIELDS = [
    "name", "phone", "age", "job", "marital",
    "education", "default", "housing", "loan"
]

OPTIONAL_FIELDS = [
    "contact", "month", "day_of_week", "campaign", "pdays", "previous", "poutcome",
    "emp_var_rate", "cons_price_idx", "cons_conf_idx", "euribor3m", "nr_employed"
]

TEMPLATE_HEADERS = REQUIRED_FIELDS + OPTIONAL_FIELDS

CSV_COLUMN_ALIASES = {
    "emp.var.rate": "emp_var_rate",
    "cons.price.idx": "cons_price_idx",
    "cons.conf.idx": "cons_conf_idx",
    "nr.employed": "nr_employed",
    "customer_name": "name",
    "full_name": "name",
    "phone_number": "phone",
    "mobile": "phone",
}

MAX_CSV_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_CSV_ROWS = 2000
MAX_STORED_IMPORT_REPORTS = 50

# Bounded in-memory store for CSV import reports & rejected row downloads
_IMPORT_REPORTS: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()


# ---------------------------------------------------------------------------
# HELPER UTILITIES
# ---------------------------------------------------------------------------

def normalize_phone(phone: str) -> str:
    """Normalizes a phone string for duplicate detection."""
    if not phone:
        return ""
    return re.sub(r"[\s\-\(\)\.]+", "", str(phone).strip())


def _is_missing(val: Any) -> bool:
    """Checks whether an optional input value is blank or missing."""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    s = str(val).strip()
    return s == "" or s.lower() in {"none", "null", "na", "n/a", "nan", "undefined"}


def _parse_int(val: Any, field_name: str, min_val: int, max_val: int) -> int:
    """Parses and range-checks an integer field."""
    try:
        if isinstance(val, bool):
            raise ValueError()
        if isinstance(val, str):
            val = val.strip()
            float_val = float(val)
            if not float_val.is_integer():
                raise ValueError()
            parsed = int(float_val)
        elif isinstance(val, float):
            if not math.isfinite(val) or not val.is_integer():
                raise ValueError()
            parsed = int(val)
        else:
            parsed = int(val)
    except (ValueError, TypeError):
        raise ValueError(f"{field_name} must be a whole number between {min_val} and {max_val}.")

    if parsed < min_val or parsed > max_val:
        raise ValueError(f"{field_name} must be between {min_val} and {max_val}.")
    return parsed


def _parse_float(val: Any, field_name: str, min_val: float, max_val: float) -> float:
    """Parses and range-checks a float field."""
    try:
        if isinstance(val, bool):
            raise ValueError()
        parsed = float(str(val).strip()) if isinstance(val, str) else float(val)
        if not math.isfinite(parsed):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError(f"{field_name} must be a valid number between {min_val} and {max_val}.")

    if parsed < min_val or parsed > max_val:
        raise ValueError(f"{field_name} must be between {min_val} and {max_val}.")
    return parsed


# ---------------------------------------------------------------------------
# CUSTOMER PAYLOAD VALIDATION
# ---------------------------------------------------------------------------

def validate_customer_payload(raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """
    Validates and normalizes a single customer record against DB and ML pipeline rules.
    Explicitly ignores 'duration' to prevent target leakage.
    Returns (cleaned_dict, errors_dict). If errors_dict is non-empty, cleaned_dict is None.
    """
    errors: Dict[str, str] = {}
    data: Dict[str, Any] = {}

    # Normalize alias keys if present
    normalized_raw: Dict[str, Any] = {}
    for k, v in (raw or {}).items():
        if k is None:
            continue
        clean_k = str(k).strip().lower()
        mapped_k = CSV_COLUMN_ALIASES.get(clean_k, clean_k)
        if mapped_k == "duration":
            # Strictly exclude duration from customer records / ML features
            continue
        normalized_raw[mapped_k] = v

    # 1. Name
    name_val = normalized_raw.get("name")
    if name_val is None or str(name_val).strip() == "":
        errors["name"] = "Customer name is required."
    else:
        name_str = str(name_val).strip()
        if name_str.lower() in PLACEHOLDER_STRINGS or len(name_str) < 2 or len(name_str) > 100:
            errors["name"] = "Customer name must be 2-100 valid characters."
        else:
            data["name"] = name_str

    # 2. Phone
    phone_val = normalized_raw.get("phone")
    if phone_val is None or str(phone_val).strip() == "":
        errors["phone"] = "Phone number is required."
    else:
        phone_str = str(phone_val).strip()
        digits_only = re.sub(r"\D", "", phone_str)
        if len(phone_str) > 30 or len(digits_only) < 7 or len(digits_only) > 15:
            errors["phone"] = "Phone number must contain 7-15 digits (max 30 chars)."
        elif not re.match(r"^[+\d\s\-\(\)\.]+$", phone_str):
            errors["phone"] = "Phone number contains invalid characters."
        else:
            data["phone"] = phone_str

    # 3. Age
    age_val = normalized_raw.get("age")
    if _is_missing(age_val):
        errors["age"] = "Age is required."
    else:
        try:
            data["age"] = _parse_int(age_val, "age", 17, 100)
        except ValueError as exc:
            errors["age"] = str(exc)

    # 4. Required Categoricals
    cat_specs = [
        ("job", VALID_JOBS),
        ("marital", VALID_MARITAL),
        ("education", VALID_EDUCATION),
        ("default", VALID_YES_NO_UNKNOWN),
        ("housing", VALID_YES_NO_UNKNOWN),
        ("loan", VALID_YES_NO_UNKNOWN),
    ]
    for field, allowed in cat_specs:
        val = normalized_raw.get(field)
        if _is_missing(val):
            errors[field] = f"{field} is required."
        else:
            cleaned = str(val).strip().lower()
            if cleaned not in allowed:
                errors[field] = f"Invalid {field} '{val}'. Allowed: {', '.join(sorted(allowed))}."
            else:
                data[field] = cleaned

    # 5. Optional Categoricals
    opt_cat_specs = [
        ("contact", VALID_CONTACT),
        ("month", VALID_MONTHS),
        ("day_of_week", VALID_DAYS),
        ("poutcome", VALID_POUTCOME),
    ]
    for field, allowed in opt_cat_specs:
        val = normalized_raw.get(field)
        if _is_missing(val):
            data[field] = "nonexistent" if field == "poutcome" and field not in normalized_raw else None
        else:
            cleaned = str(val).strip().lower()
            if cleaned not in allowed:
                errors[field] = f"Invalid {field} '{val}'. Allowed: {', '.join(sorted(allowed))}."
            else:
                data[field] = cleaned

    # 6. Optional Numerics
    opt_int_specs = [
        ("campaign", 1, 100, 1),
        ("pdays", 0, 999, 999),
        ("previous", 0, 100, 0),
    ]
    for field, min_v, max_v, default_v in opt_int_specs:
        val = normalized_raw.get(field)
        if _is_missing(val):
            data[field] = default_v if field not in normalized_raw else None
        else:
            try:
                data[field] = _parse_int(val, field, min_v, max_v)
            except ValueError as exc:
                errors[field] = str(exc)

    opt_float_specs = [
        ("emp_var_rate", -10.0, 10.0),
        ("cons_price_idx", 80.0, 110.0),
        ("cons_conf_idx", -60.0, 0.0),
        ("euribor3m", 0.0, 15.0),
        ("nr_employed", 4000.0, 6000.0),
    ]
    for field, min_v, max_v in opt_float_specs:
        val = normalized_raw.get(field)
        if _is_missing(val):
            data[field] = None
        else:
            try:
                data[field] = _parse_float(val, field, min_v, max_v)
            except ValueError as exc:
                errors[field] = str(exc)

    if errors:
        return None, errors
    return data, {}


def find_duplicate_customer(
    db: Session,
    phone: str,
    exclude_customer_id: Optional[int] = None
) -> Optional[Customer]:
    """Finds an existing customer matching the normalized phone number."""
    target_norm = normalize_phone(phone)
    if not target_norm:
        return None

    query = db.query(Customer)
    if exclude_customer_id is not None:
        query = query.filter(Customer.id != exclude_customer_id)

    for existing in query.all():
        if normalize_phone(existing.phone) == target_norm:
            return existing
    return None


# ---------------------------------------------------------------------------
# CUSTOMER STATUS & ENRICHMENT
# ---------------------------------------------------------------------------

def compute_customer_statuses(db: Session, customer_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """
    Computes live operational status, campaign context, and latest ML priority
    for a batch of customer IDs using CallLog, Assignment, Prediction, and Campaign tables.
    """
    if not customer_ids:
        return {}

    status_map: Dict[int, Dict[str, Any]] = {
        cid: {
            "customer_status": "New",
            "latest_priority": None,
            "latest_probability": None,
            "assigned_agent_name": None,
            "campaign_id": None,
            "campaign_name": None,
            "pending_followups": 0,
            "calls_count": 0
        }
        for cid in customer_ids
    }

    # Seed campaign context from Customer.campaign_id if present
    cust_camps = (
        db.query(Customer.id, Customer.campaign_id, Campaign.name)
        .outerjoin(Campaign, Customer.campaign_id == Campaign.id)
        .filter(Customer.id.in_(customer_ids))
        .all()
    )
    for cid, camp_id, camp_name in cust_camps:
        if camp_id:
            status_map[cid]["campaign_id"] = camp_id
            status_map[cid]["campaign_name"] = camp_name

    # Call logs (latest per customer)
    calls = (
        db.query(CallLog, Campaign.name)
        .outerjoin(Campaign, CallLog.campaign_id == Campaign.id)
        .filter(CallLog.customer_id.in_(customer_ids))
        .order_by(desc(CallLog.called_at), desc(CallLog.id))
        .all()
    )
    for log, camp_name in calls:
        entry = status_map[log.customer_id]
        entry["calls_count"] += 1
        if entry["customer_status"] == "New":
            entry["customer_status"] = log.call_outcome
        if entry["campaign_id"] is None and log.campaign_id:
            entry["campaign_id"] = log.campaign_id
            entry["campaign_name"] = camp_name

    # Assignments (latest per customer)
    assignments = (
        db.query(Assignment, User, Campaign.name)
        .join(User, Assignment.agent_id == User.id)
        .outerjoin(Campaign, Assignment.campaign_id == Campaign.id)
        .filter(Assignment.customer_id.in_(customer_ids))
        .order_by(desc(Assignment.assigned_at), desc(Assignment.id))
        .all()
    )
    for assign, agent, camp_name in assignments:
        entry = status_map[assign.customer_id]
        if entry["assigned_agent_name"] is None:
            entry["assigned_agent_name"] = agent.full_name
        if entry["campaign_id"] is None and assign.campaign_id:
            entry["campaign_id"] = assign.campaign_id
            entry["campaign_name"] = camp_name
        if entry["customer_status"] == "New":
            if assign.status == "in_progress":
                entry["customer_status"] = "In Progress"
            elif assign.status == "pending":
                entry["customer_status"] = "Assigned"
            elif assign.status == "completed":
                entry["customer_status"] = "Completed"

    # Predictions (latest per customer)
    preds = (
        db.query(Prediction, Campaign.name)
        .outerjoin(Campaign, Prediction.campaign_id == Campaign.id)
        .filter(Prediction.customer_id.in_(customer_ids))
        .order_by(desc(Prediction.created_at), desc(Prediction.id))
        .all()
    )
    for pred, camp_name in preds:
        entry = status_map[pred.customer_id]
        if entry["latest_priority"] is None:
            entry["latest_priority"] = pred.priority
            entry["latest_probability"] = round(pred.subscription_probability * 100, 2)
        if entry["campaign_id"] is None and pred.campaign_id:
            entry["campaign_id"] = pred.campaign_id
            entry["campaign_name"] = camp_name
        if entry["customer_status"] == "New":
            entry["customer_status"] = "Prioritized"

    # Pending follow-ups count
    followups = (
        db.query(FollowUp)
        .filter(FollowUp.customer_id.in_(customer_ids), FollowUp.status == "pending")
        .all()
    )
    for fu in followups:
        status_map[fu.customer_id]["pending_followups"] += 1

    return status_map


def enrich_customer_dict(cust: Customer, status_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Serializes a Customer model with computed operational status fields."""
    d = cust.to_dict()
    info = status_info or {
        "customer_status": "New",
        "latest_priority": None,
        "latest_probability": None,
        "assigned_agent_name": None,
        "campaign_id": cust.campaign_id,
        "campaign_name": None,
        "pending_followups": 0,
        "calls_count": 0
    }
    d.update(info)
    if d.get("campaign_id") is None and cust.campaign_id is not None:
        d["campaign_id"] = cust.campaign_id
    return d


# ---------------------------------------------------------------------------
# CSV TEMPLATE & BULK IMPORT
# ---------------------------------------------------------------------------

def generate_csv_template() -> str:
    """Generates a downloadable CSV template with headers matching the DB and ML schema."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(TEMPLATE_HEADERS)
    writer.writerow([
        "Anjali Menon", "+91 98201 22001", 34, "admin.", "married",
        "university.degree", "no", "yes", "no", "cellular", "may", "tue",
        1, 999, 0, "nonexistent", 1.1, 93.994, -36.4, 4.857, 5191.0
    ])
    writer.writerow([
        "Rajesh Khanna", "+91 98201 22002", 52, "management", "married",
        "university.degree", "no", "no", "no", "cellular", "aug", "thu",
        2, 6, 1, "success", -1.7, 94.027, -38.3, 0.899, 4991.6
    ])
    return output.getvalue()


def _store_import_report(report: Dict[str, Any]) -> None:
    """Stores an import report in a bounded OrderedDict for retrieval/download."""
    _IMPORT_REPORTS[report["import_id"]] = report
    while len(_IMPORT_REPORTS) > MAX_STORED_IMPORT_REPORTS:
        _IMPORT_REPORTS.popitem(last=False)


def get_import_report(import_id: str) -> Optional[Dict[str, Any]]:
    """Retrieves a previously generated CSV import summary report."""
    return _IMPORT_REPORTS.get(import_id)


def generate_rejected_rows_csv(import_id: str) -> Optional[str]:
    """Generates a CSV containing rejected and duplicate rows with error reasons."""
    report = get_import_report(import_id)
    if not report:
        return None

    rejected = report.get("rejected_rows", [])
    headers = ["row_number", "rejection_type", "error_reason"] + TEMPLATE_HEADERS

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)

    for item in rejected:
        raw_row = item.get("raw_data", {})
        row_values = [
            item.get("row_number"),
            item.get("type"),
            item.get("reason"),
        ] + [raw_row.get(col, "") for col in TEMPLATE_HEADERS]
        writer.writerow(row_values)

    return output.getvalue()


def process_csv_import(
    file_bytes: bytes,
    filename: str,
    db: Session,
    campaign_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    Validates and imports customer records from an uploaded CSV file inside a safe transaction.
    When campaign_id is provided:
    - Requires an active campaign.
    - Associates imported customers with that campaign.
    - Automatically runs batch XGBoost prediction in chunks and saves non-duplicate Predictions.
    - Automatically assigns prioritized customers to active agents with workload balancing.
    Returns an import, prediction, and assignment summary report.
    """
    campaign_obj = None
    if campaign_id is not None:
        campaign_obj = db.query(Campaign).filter_by(id=campaign_id).first()
        if not campaign_obj:
            raise ValueError(f"Selected campaign (ID {campaign_id}) does not exist.")
        if campaign_obj.status != "active":
            raise ValueError(
                f"Campaign '{campaign_obj.name}' is currently '{campaign_obj.status}'. "
                "Please select an active campaign before importing customers."
            )

    if not filename or not filename.lower().endswith(".csv"):
        raise ValueError("Invalid file type. Only .csv files are accepted.")

    if not file_bytes or len(file_bytes.strip()) == 0:
        raise ValueError("Uploaded CSV file is empty.")

    if len(file_bytes) > MAX_CSV_SIZE_BYTES:
        raise ValueError("CSV file exceeds the maximum allowed size of 5 MB.")

    # Reject binary content (null bytes)
    if b"\x00" in file_bytes:
        raise ValueError("Invalid CSV content: binary data detected.")

    try:
        text_content = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text_content = file_bytes.decode("latin-1")
        except UnicodeDecodeError:
            raise ValueError("Could not decode CSV file. Please save it as UTF-8.")

    reader = csv.DictReader(io.StringIO(text_content))
    if not reader.fieldnames:
        raise ValueError("CSV file is missing a header row.")

    # Normalize header names using aliases
    normalized_headers = []
    for h in reader.fieldnames:
        if h is None:
            continue
        clean_h = h.strip().lower()
        normalized_headers.append(CSV_COLUMN_ALIASES.get(clean_h, clean_h))

    missing_required_cols = [col for col in REQUIRED_FIELDS if col not in normalized_headers]
    if missing_required_cols:
        raise ValueError(
            f"Missing required CSV column(s): {', '.join(missing_required_cols)}."
        )

    rows = list(reader)
    if len(rows) == 0:
        raise ValueError("CSV file contains headers but no customer data rows.")

    if len(rows) > MAX_CSV_ROWS:
        raise ValueError(f"CSV file exceeds the maximum limit of {MAX_CSV_ROWS} rows per upload.")

    # Preload existing normalized phones from DB for fast duplicate detection
    existing_phones = {
        normalize_phone(p[0])
        for p in db.query(Customer.phone).all()
        if p[0]
    }
    seen_in_csv = set()

    valid_customers: List[Customer] = []
    rejected_rows: List[Dict[str, Any]] = []
    duplicates_skipped = 0
    invalid_rows_count = 0

    for idx, raw_row in enumerate(rows, start=2):  # Row 1 is CSV header
        # Map keys via alias and strip values
        mapped_row: Dict[str, Any] = {}
        for k, v in raw_row.items():
            if k is None:
                continue
            clean_k = k.strip().lower()
            mapped_k = CSV_COLUMN_ALIASES.get(clean_k, clean_k)
            if mapped_k == "duration":
                continue
            mapped_row[mapped_k] = v.strip() if isinstance(v, str) else v

        cleaned, errors = validate_customer_payload(mapped_row)
        if errors:
            invalid_rows_count += 1
            reason = "; ".join(f"{k}: {v}" for k, v in errors.items())
            rejected_rows.append({
                "row_number": idx,
                "type": "invalid",
                "reason": reason,
                "raw_data": mapped_row
            })
            continue

        norm_phone = normalize_phone(cleaned["phone"])
        if norm_phone in existing_phones:
            duplicates_skipped += 1
            rejected_rows.append({
                "row_number": idx,
                "type": "duplicate",
                "reason": f"Duplicate phone number already exists in database ({cleaned['phone']}).",
                "raw_data": mapped_row
            })
            continue

        if norm_phone in seen_in_csv:
            duplicates_skipped += 1
            rejected_rows.append({
                "row_number": idx,
                "type": "duplicate",
                "reason": f"Duplicate phone number repeated within CSV ({cleaned['phone']}).",
                "raw_data": mapped_row
            })
            continue

        seen_in_csv.add(norm_phone)
        if campaign_id is not None:
            cleaned["campaign_id"] = campaign_id
        valid_customers.append(Customer(**cleaned))

    # Safe transactional chunked bulk insert
    imported_count = 0
    BATCH_SIZE = 100
    if valid_customers:
        try:
            for start in range(0, len(valid_customers), BATCH_SIZE):
                chunk = valid_customers[start:start + BATCH_SIZE]
                db.add_all(chunk)
                db.flush()
            db.commit()
            for cust in valid_customers:
                db.refresh(cust)
            imported_count = len(valid_customers)
        except Exception as exc:
            db.rollback()
            raise RuntimeError(f"Database transaction failed during CSV import: {str(exc)}")

    # Automatic batch ML prediction & balanced agent assignment when campaign_id is active
    predicted_count = 0
    failed_predictions = 0
    prediction_failures: List[Dict[str, Any]] = []
    priority_breakdown = {"High": 0, "Medium": 0, "Low": 0}
    assignment_summary: Optional[Dict[str, Any]] = None

    if campaign_id is not None and valid_customers:
        predicted_customer_ids: List[int] = []
        existing_pred_cust_ids = {
            row[0]
            for row in db.query(Prediction.customer_id).filter_by(campaign_id=campaign_id).all()
        }

        for start in range(0, len(valid_customers), BATCH_SIZE):
            chunk = valid_customers[start:start + BATCH_SIZE]
            scored_chunk, chunk_failures = batch_score_customers(
                chunk, campaign_id=campaign_id, return_failures=True
            )
            failed_predictions += len(chunk_failures)
            prediction_failures.extend(chunk_failures)

            for item in scored_chunk:
                cid = item["customer_id"]
                if cid in existing_pred_cust_ids:
                    continue
                existing_pred_cust_ids.add(cid)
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
                predicted_count += 1
                predicted_customer_ids.append(cid)
                priority_breakdown[item["priority"]] = priority_breakdown.get(item["priority"], 0) + 1

        db.commit()

        if predicted_customer_ids:
            assignment_summary = auto_assign_customers_for_campaign(
                campaign_id=campaign_id,
                customer_ids=predicted_customer_ids,
                db=db
            )

    import_id = str(uuid.uuid4())
    report = {
        "import_id": import_id,
        "filename": filename,
        "campaign_id": campaign_id,
        "campaign_name": campaign_obj.name if campaign_obj else None,
        "total_rows": len(rows),
        "imported_count": imported_count,
        "duplicates_skipped": duplicates_skipped,
        "invalid_rows_count": invalid_rows_count,
        "predicted_count": predicted_count,
        "failed_predictions": failed_predictions,
        "prediction_failures": prediction_failures,
        "priority_breakdown": priority_breakdown,
        "assignment_summary": assignment_summary,
        "rejected_rows": rejected_rows
    }
    _store_import_report(report)
    return report
