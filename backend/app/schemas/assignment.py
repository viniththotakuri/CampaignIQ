"""Pydantic schemas for workload distribution and manual reassignment."""

from typing import List, Optional
from pydantic import BaseModel, Field


class AssignmentPreviewRequest(BaseModel):
    campaign_id: int = Field(..., examples=[1])
    agent_ids: Optional[List[int]] = Field(default=None, examples=[[2, 3, 4]])
    max_per_agent: Optional[int] = Field(default=None, ge=1, examples=[15])


class AssignmentDistributeRequest(BaseModel):
    campaign_id: int = Field(..., examples=[1])
    agent_ids: Optional[List[int]] = Field(default=None, examples=[[2, 3, 4]])
    max_per_agent: Optional[int] = Field(default=None, ge=1, examples=[15])


class ReassignRequest(BaseModel):
    agent_id: int = Field(..., examples=[3])
