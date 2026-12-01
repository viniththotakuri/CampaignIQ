"""Pydantic schemas for single-customer ML prediction endpoints."""

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PredictSingleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    age: int = Field(..., ge=17, le=100, examples=[28])
    job: str = Field(..., examples=["student"])
    marital: str = Field(..., examples=["single"])
    education: str = Field(..., examples=["university.degree"])
    default: str = Field(..., examples=["no"])
    housing: str = Field(..., examples=["no"])
    loan: str = Field(..., examples=["no"])

    contact: Optional[str] = Field(default=None, examples=["cellular"])
    month: Optional[str] = Field(default=None, examples=["apr"])
    day_of_week: Optional[str] = Field(default=None, examples=["thu"])
    campaign: Optional[int] = Field(default=None, examples=[1])
    pdays: Optional[int] = Field(default=None, examples=[3])
    previous: Optional[int] = Field(default=None, examples=[2])
    poutcome: Optional[str] = Field(default=None, examples=["success"])

    emp_var_rate: Optional[float] = Field(default=None, examples=[-1.8])
    cons_price_idx: Optional[float] = Field(default=None, examples=[93.075])
    cons_conf_idx: Optional[float] = Field(default=None, examples=[-47.1])
    euribor3m: Optional[float] = Field(default=None, examples=[1.405])
    nr_employed: Optional[float] = Field(default=None, examples=[5099.1])

    @field_validator("job", "marital", "education", "default", "housing", "loan")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value or value.strip().lower() in {"string", "none", "null", "undefined"}:
            raise ValueError("Valid customer information is required; placeholder values are not accepted.")
        return value.strip()

    @field_validator("contact", "month", "day_of_week", "poutcome")
    @classmethod
    def validate_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if value.strip().lower() in {"string", "none", "null", "undefined"}:
            raise ValueError("Use null for missing information instead of placeholder values.")
        return value.strip() or None


class PredictionDetailOut(BaseModel):
    selected_model: str
    scenario: str
    missing_features_count: int
    missing_percentage: float
    subscription_probability: float
    subscription_percentage: float
    predicted_outcome: int
    priority: str
    validation_threshold: float


class PredictSingleResponse(BaseModel):
    status: str = "success"
    prediction: PredictionDetailOut
