"""Pydantic schemas for campaign lifecycle and batch scoring."""

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class CampaignCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, examples=["Q4 Term Deposit Drive"])
    product: Optional[str] = Field(default="Term Deposit", max_length=100, examples=["Term Deposit"])
    description: Optional[str] = Field(default="", examples=["Targeted outreach for high-propensity savers."])
    target_calls: Optional[int] = Field(default=50, ge=1, examples=[100])
    start_date: Optional[str] = Field(default=None, examples=["2026-12-01"])
    end_date: Optional[str] = Field(default=None, examples=["2026-12-31"])
    status: Optional[str] = Field(default="created", examples=["created"])


class CampaignUpdateRequest(BaseModel):
    name: Optional[str] = None
    product: Optional[str] = None
    description: Optional[str] = None
    target_calls: Optional[int] = None
    start_date: Optional[Any] = None
    end_date: Optional[Any] = None
    status: Optional[str] = None


class CampaignStatusRequest(BaseModel):
    status: str = Field(..., examples=["active"])


class CampaignLaunchRequest(BaseModel):
    customer_limit: Optional[int] = Field(default=None, ge=1, examples=[50])
