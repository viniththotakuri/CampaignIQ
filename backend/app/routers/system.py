"""Core System, SPA Serving, & Health Diagnostics Router."""

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db, get_masked_database_url
from ..ml.model_loader import (
    original_model,
    original_preprocessor,
    v2_model,
    v2_preprocessor,
)
from ..models import Assignment, CallLog, Campaign, Customer, FollowUp, Prediction, User

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

router = APIRouter()


@router.get("/", include_in_schema=False)
def index():
    """Serves the CampaignIQ interactive single-page application."""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "system": "CampaignIQ — Banking Call Center Intelligence System",
        "version": "2.2.0",
        "stakeholder": "Banking Call Center Team (Team Leader & Calling Agents)",
        "framework": "FastAPI with SQLAlchemy & XGBoost Intelligence Engine",
        "status": "running",
    }


@router.get("/api", tags=["Dashboard APIs"], summary="Get system metadata and API status")
def api_info():
    """Returns CampaignIQ application metadata, version, stakeholder info, and running status."""
    return {
        "system": "CampaignIQ — Banking Call Center Intelligence System",
        "version": "2.2.0",
        "stakeholder": "Banking Call Center Team (Team Leader & Calling Agents)",
        "framework": "FastAPI with SQLAlchemy & XGBoost Intelligence Engine",
        "status": "running",
    }


@router.get("/api/health", tags=["Dashboard APIs"], summary="System health & ML readiness diagnostics")
def health_check(db: Session = Depends(get_db)):
    """
    Diagnostic endpoint verifying:
    1. Relational database connectivity and table readiness
    2. ML model artifact loading (Original & V2 XGBoost models + preprocessors)
    """
    db_ok = False
    counts = {}
    try:
        row = db.execute(
            select(
                select(func.count(User.id)).scalar_subquery(),
                select(func.count(Customer.id)).scalar_subquery(),
                select(func.count(Campaign.id)).scalar_subquery(),
                select(func.count(Prediction.id)).scalar_subquery(),
                select(func.count(Assignment.id)).scalar_subquery(),
                select(func.count(CallLog.id)).scalar_subquery(),
                select(func.count(FollowUp.id)).scalar_subquery(),
            )
        ).one()
        counts = {
            "users": int(row[0] or 0),
            "customers": int(row[1] or 0),
            "campaigns": int(row[2] or 0),
            "predictions": int(row[3] or 0),
            "assignments": int(row[4] or 0),
            "call_logs": int(row[5] or 0),
            "followups": int(row[6] or 0),
        }
        db_ok = True
    except Exception as exc:
        counts = {"error": str(exc)}

    ml_ready = (
        original_model is not None
        and original_preprocessor is not None
        and v2_model is not None
        and v2_preprocessor is not None
    )

    status_code = 200 if (db_ok and ml_ready) else 503
    payload = {
        "status": "healthy" if status_code == 200 else "degraded",
        "database": {
            "connected": db_ok,
            "engine": get_masked_database_url(),
            "table_counts": counts,
        },
        "ml_intelligence": {
            "ready": ml_ready,
            "original_xgboost_loaded": original_model is not None,
            "original_preprocessor_loaded": original_preprocessor is not None,
            "v2_xgboost_loaded": v2_model is not None,
            "v2_preprocessor_loaded": v2_preprocessor is not None,
        },
    }
    return JSONResponse(status_code=status_code, content=payload)
