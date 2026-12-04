"""Shared Pydantic response schemas."""

from typing import Any, Dict, Optional
from pydantic import BaseModel


class ErrorResponse(BaseModel):
    status: str = "error"
    message: str
    errors: Optional[Dict[str, Any]] = None


class StatusResponse(BaseModel):
    status: str = "success"
    message: Optional[str] = None
