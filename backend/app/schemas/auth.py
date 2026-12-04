"""Pydantic schemas for authentication and agent management."""

from typing import List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., examples=["leader"])
    password: str = Field(..., examples=["leader123"])


class RoleSelectRequest(BaseModel):
    role: str = Field(..., examples=["leader"])


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    email: Optional[str] = None
    is_active: bool
    max_capacity: int
    created_at: Optional[str] = None


class AuthResponse(BaseModel):
    status: str = "success"
    message: str
    user: UserOut


class AgentUpdateRequest(BaseModel):
    is_active: Optional[bool] = Field(default=None, examples=[True])
    max_capacity: Optional[int] = Field(default=None, ge=1, le=1000, examples=[50])


class AgentMetricsOut(UserOut):
    pending_load: int
    in_progress_load: int
    active_workload: int
    available_capacity: int
    total_assigned: int
    calls_completed: int
    subscriptions: int
    conversion_rate: float


class AgentsListResponse(BaseModel):
    status: str = "success"
    agents: List[AgentMetricsOut]
