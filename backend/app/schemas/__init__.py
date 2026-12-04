"""Pydantic schemas for CampaignIQ API."""

from .assignment import AssignmentDistributeRequest, AssignmentPreviewRequest, ReassignRequest
from .auth import AgentMetricsOut, AgentsListResponse, AgentUpdateRequest, AuthResponse, LoginRequest, UserOut
from .call import CallLogCreateRequest
from .campaign import CampaignCreateRequest, CampaignLaunchRequest, CampaignStatusRequest, CampaignUpdateRequest
from .common import ErrorResponse, StatusResponse
from .customer import CustomerPayload, ScoreUnassignedRequest
from .prediction import PredictSingleRequest, PredictSingleResponse, PredictionDetailOut

__all__ = [
    "ErrorResponse",
    "StatusResponse",
    "LoginRequest",
    "UserOut",
    "AuthResponse",
    "AgentUpdateRequest",
    "AgentMetricsOut",
    "AgentsListResponse",
    "CampaignCreateRequest",
    "CampaignUpdateRequest",
    "CampaignStatusRequest",
    "CampaignLaunchRequest",
    "CustomerPayload",
    "ScoreUnassignedRequest",
    "PredictSingleRequest",
    "PredictionDetailOut",
    "PredictSingleResponse",
    "AssignmentPreviewRequest",
    "AssignmentDistributeRequest",
    "ReassignRequest",
    "CallLogCreateRequest",
]
