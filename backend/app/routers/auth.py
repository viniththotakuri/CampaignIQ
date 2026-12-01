"""Authentication & Session Endpoints Router."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas.auth import LoginRequest
from ..utils.errors import APIError

router = APIRouter(prefix="/api/auth", tags=["Agent Management APIs"])


@router.post("/login", summary="Authenticate team leader or calling agent")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Validates user credentials and initiates session."""
    username = (payload.username or "").strip()
    password = (payload.password or "").strip()

    if not username or not password:
        raise APIError("Username and password are required.", status_code=400)

    user = db.query(User).filter_by(username=username).first()
    if not user or not user.check_password(password):
        raise APIError("Invalid username or password.", status_code=401)

    if not user.is_active:
        raise APIError("User account is deactivated.", status_code=403)

    request.session["user_id"] = user.id
    request.session["role"] = user.role

    return {
        "status": "success",
        "message": f"Welcome back, {user.full_name}!",
        "user": user.to_dict(),
    }


@router.get("/me", summary="Get current authenticated user")
def current_user(
    request: Request,
    user_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Returns authenticated user profile."""
    resolved_user_id = request.session.get("user_id") or user_id
    if not resolved_user_id:
        raise APIError("Not authenticated.", status_code=401)

    user = db.query(User).filter_by(id=resolved_user_id).first()
    if not user:
        raise APIError("User not found.", status_code=404)

    return {"status": "success", "user": user.to_dict()}


@router.post("/logout", summary="Clear user session")
def logout(request: Request):
    """Clears user session."""
    request.session.clear()
    return {"status": "success", "message": "Logged out successfully."}
