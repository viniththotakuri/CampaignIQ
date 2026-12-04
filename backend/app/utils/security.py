"""
Authentication and Role-Based Access Control (RBAC) Dependencies for CampaignIQ.
Enforces session-backed authentication and role/ownership verification.
"""

from typing import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from .errors import APIError


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """
    Resolves the currently authenticated user strictly from the signed server-side
    session cookie. Never trusts query parameters or request body user IDs.
    """
    user_id = request.session.get("user_id")
    if not user_id:
        raise APIError("Authentication required. Please sign in.", status_code=401)

    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        request.session.clear()
        raise APIError("Authenticated user no longer exists. Please sign in again.", status_code=401)

    if not user.is_active:
        request.session.clear()
        raise APIError("User account is deactivated.", status_code=403)

    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """
    FastAPI dependency factory enforcing that the authenticated user has one of
    the specified roles (e.g. 'leader', 'agent').
    """
    normalized_roles = {r.strip().lower() for r in allowed_roles if r and r.strip()}

    def _role_dependency(current_user: User = Depends(get_current_user)) -> User:
        user_role = (current_user.role or "").strip().lower()
        if user_role not in normalized_roles:
            raise APIError(
                "You do not have permission to perform this action.",
                status_code=403,
            )
        return current_user

    return _role_dependency


require_leader = require_roles("leader")
require_agent = require_roles("agent")
require_authenticated = require_roles("leader", "agent")
