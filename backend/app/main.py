"""
CampaignIQ — FastAPI Application & API Server
PS-8 Banking Call Center Intelligence System

Central FastAPI application providing REST APIs for:
- System Health & Diagnostics
- Authentication & Roles
- Campaign Lifecycle & Batch ML Prioritization
- Workload Assignment & Call Queues
- Call Outcome Disposition & Follow-ups
- Real Database Operational Analytics
- Interactive Swagger UI (/docs), ReDoc (/redoc), and OpenAPI JSON (/openapi.json)
"""

from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .database import ROOT_DIR, init_db
from .routers import (
    agents,
    analytics,
    assignments,
    auth,
    calls,
    campaigns,
    customers,
    followups,
    predictions,
    system,
)
from .utils.errors import register_exception_handlers

load_dotenv(ROOT_DIR / ".env", override=False)

FRONTEND_DIR = ROOT_DIR / "frontend"

OPENAPI_TAGS = [
    {"name": "Dashboard APIs", "description": "System metadata, database connectivity, and ML model readiness diagnostics."},
    {"name": "Customer Management APIs", "description": "Customer CRUD, search/filtering, validation, duplicate checks, and CSV bulk import."},
    {"name": "Campaign Management APIs", "description": "Campaign creation, editing, lifecycle transitions, and batch scoring launches."},
    {"name": "Machine Learning / Prediction APIs", "description": "Real-time XGBoost and Missingness-Aware V2 inference endpoints."},
    {"name": "Customer Prioritization APIs", "description": "Ranked High/Medium/Low customer calling queues by subscription propensity."},
    {"name": "Agent Management APIs", "description": "Team authentication, calling agent capacity/status, personalized queues, and Smart Next Call."},
    {"name": "Workload Assignment APIs", "description": "Balanced workload preview, distribution, listing, and manual reassignment."},
    {"name": "Call Logs APIs", "description": "Telemarketing call outcome disposition logging and call history retrieval."},
    {"name": "Follow-up Management APIs", "description": "Scheduled callback tracking, overdue detection, and follow-up resolution."},
    {"name": "Reports and Analytics APIs", "description": "Database-driven Team Leader, Calling Agent, and Campaign Performance analytics."},
]


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    """Initializes relational database tables on server startup."""
    init_db()
    yield


app = FastAPI(
    title="CampaignIQ — Banking Call Center Intelligence API",
    description=(
        "Interactive REST API documentation for CampaignIQ (FastAPI + MySQL/SQLAlchemy + XGBoost ML). "
        "Supports live Try-It-Out execution against the relational database and pre-trained XGBoost models."
    ),
    version="2.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

# Environment & Security Configuration
IS_PRODUCTION = (
    os.environ.get("RENDER", "").strip().lower() == "true"
    or os.environ.get("ENVIRONMENT", "").strip().lower() == "production"
    or os.environ.get("ENV", "").strip().lower() == "production"
)

_raw_secret = os.environ.get("SECRET_KEY", "").strip()
_weak_placeholders = {
    "",
    "change-this-secret-key-in-production",
    "campaigniq-ps8-secret-key-2026",
    "secret",
}
if IS_PRODUCTION and _raw_secret in _weak_placeholders:
    raise RuntimeError(
        "SECRET_KEY environment variable must be set to a strong secret in production."
    )

SESSION_SECRET_KEY = _raw_secret if _raw_secret not in _weak_placeholders else secrets.token_urlsafe(32)
SESSION_HTTPS_ONLY = IS_PRODUCTION or (os.environ.get("SESSION_HTTPS_ONLY", "").strip().lower() == "true")
SESSION_MAX_AGE = int(os.environ.get("SESSION_MAX_AGE", "86400"))

# Middleware: CORS (never combine wildcard '*' with allow_credentials=True)
cors_raw = os.environ.get("CORS_ORIGINS", "").strip()
cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip() and o.strip() != "*"]

if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET_KEY,
    session_cookie="campaigniq_session",
    max_age=SESSION_MAX_AGE,
    same_site="lax",
    https_only=SESSION_HTTPS_ONLY,
)

# Global error handlers
register_exception_handlers(app)

# Register API & SPA routers
app.include_router(system.router)
app.include_router(auth.router)
app.include_router(campaigns.router)
app.include_router(customers.router)
app.include_router(predictions.router)
app.include_router(agents.router)
app.include_router(assignments.router)
app.include_router(calls.router)
app.include_router(followups.router)
app.include_router(analytics.router)

# Serve frontend CSS & JS static assets
if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
