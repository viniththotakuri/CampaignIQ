"""Pydantic schemas for call logging and outcomes."""

from typing import Optional
from pydantic import BaseModel, Field


class CallLogCreateRequest(BaseModel):
    assignment_id: Optional[int] = Field(default=None, examples=[1])
    customer_id: int = Field(..., examples=[1])
    agent_id: Optional[int] = Field(default=None, examples=[2])
    campaign_id: Optional[int] = Field(default=None, examples=[1])
    call_outcome: str = Field(..., examples=["Subscribed"])
    duration_seconds: Optional[int] = Field(default=0, ge=0, examples=[120])
    remarks: Optional[str] = Field(default="", examples=["Customer opened term deposit."])
    followup_date: Optional[str] = Field(default=None, examples=["2026-12-10T14:00:00"])
