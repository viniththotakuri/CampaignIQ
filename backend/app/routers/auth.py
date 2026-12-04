"""Authentication & Session Endpoints Router."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas.auth import LoginRequest, RoleSelectRequest
from ..utils.errors import APIError
from ..utils.security import get_current_user

router = APIRouter(prefix="/api/auth", tags=["Agent Management APIs"])


@router.post("/select-role", summary="Demonstration-only role selector (Leader or Agent)")
def select_role(payload: RoleSelectRequest, request: Request, db: Session = Depends(get_db)):
    """
    Demonstration-only role selector (NOT real authentication).
    Anyone can select Leader or Agent without credentials.
    """
    requested_role = (payload.role or "").strip().lower()
    if requested_role not in {"leader", "agent"}:
        raise APIError("Role must be either 'leader' or 'agent'.", status_code=400)

    user = (
        db.query(User)
        .filter_by(role=requested_role, is_active=True)
        .order_by(User.id.asc())
        .first()
    )
    if not user:
        raise APIError(
            f"No active '{requested_role}' user found in the database.",
            status_code=404,
        )

    request.session.clear()
    request.session["user_id"] = user.id
    request.session["role"] = user.role

    return {
        "status": "success",
        "message": f"Entered {requested_role.title()} workspace as {user.full_name}.",
        "user": user.to_dict(),
    }


@router.post("/login", summary="Authenticate team leader or calling agent")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Validates user credentials against the database and initiates a clean session."""
    username = (payload.username or "").strip()
    password = payload.password or ""

    if not username or not password.strip():
        raise APIError("Username and password are required.", status_code=400)

    user = db.query(User).filter_by(username=username).first()
    if not user or not user.check_password(password):
        raise APIError("Invalid username or password.", status_code=401)

    if not user.is_active:
        raise APIError("User account is deactivated.", status_code=403)

    # Rotate/clear any pre-existing session to prevent session fixation
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["role"] = user.role

    return {
        "status": "success",
        "message": f"Welcome back, {user.full_name}!",
        "user": user.to_dict(),
    }


@router.get("/me", summary="Get current authenticated user")
def current_user(user: User = Depends(get_current_user)):
    """Returns the authenticated user profile from the active session."""
    return {"status": "success", "user": user.to_dict()}


@router.post("/logout", summary="Clear user session")
def logout(request: Request):
    """Clears the authenticated user session."""
    request.session.clear()
    return {"status": "success", "message": "Logged out successfully."}
