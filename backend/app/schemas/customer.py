"""Pydantic schemas for customer CRUD, filtering, and scoring unassigned leads."""

from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field


class CustomerPayload(BaseModel):
    """Flexible customer payload documented for OpenAPI; validated strictly in customer_service."""

    model_config = ConfigDict(extra="allow")

    campaign_id: Optional[Any] = Field(default=None, examples=[1])
    name: Optional[Any] = Field(default=None, examples=["Asha Krishnan"])
    phone: Optional[Any] = Field(default=None, examples=["+91 98991 00001"])
    age: Optional[Any] = Field(default=None, examples=[34])
    job: Optional[Any] = Field(default=None, examples=["admin."])
    marital: Optional[Any] = Field(default=None, examples=["married"])
    education: Optional[Any] = Field(default=None, examples=["university.degree"])
    default: Optional[Any] = Field(default="no", examples=["no"])
    housing: Optional[Any] = Field(default="no", examples=["yes"])
    loan: Optional[Any] = Field(default="no", examples=["no"])
    contact: Optional[Any] = Field(default=None, examples=["cellular"])
    month: Optional[Any] = Field(default=None, examples=["may"])
    day_of_week: Optional[Any] = Field(default=None, examples=["tue"])
    campaign: Optional[Any] = Field(default=1, examples=[1])
    pdays: Optional[Any] = Field(default=999, examples=[999])
    previous: Optional[Any] = Field(default=0, examples=[0])
    poutcome: Optional[Any] = Field(default="nonexistent", examples=["nonexistent"])
    emp_var_rate: Optional[Any] = Field(default=None, examples=[1.1])
    cons_price_idx: Optional[Any] = Field(default=None, examples=[93.994])
    cons_conf_idx: Optional[Any] = Field(default=None, examples=[-36.4])
    euribor3m: Optional[Any] = Field(default=None, examples=[4.857])
    nr_employed: Optional[Any] = Field(default=None, examples=[5191.0])


class ScoreUnassignedRequest(BaseModel):
    campaign_id: Optional[Any] = Field(default=None, examples=[1])
