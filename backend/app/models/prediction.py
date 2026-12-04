"""Prediction ORM model (ML model outputs, probabilities, priority scoring)."""

from sqlalchemy import Column, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True, index=True)
    model_used = Column(String(50), nullable=False)  # 'Original XGBoost' or 'Missingness-Aware V2'
    scenario = Column(String(50), nullable=False)    # 'Complete', '10% missing', etc.
    subscription_probability = Column(Float, nullable=False)
    priority = Column(String(20), nullable=False)    # 'High', 'Medium', 'Low'
    predicted_outcome = Column(Integer, nullable=False)  # 1 or 0
    missing_features_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_predictions_campaign_priority", "campaign_id", "priority"),
        Index("ix_predictions_campaign_customer", "campaign_id", "customer_id"),
    )

    # Relationships
    customer = relationship("Customer", back_populates="predictions")
    campaign = relationship("Campaign", back_populates="predictions")

    def to_dict(self):
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "campaign_id": self.campaign_id,
            "model_used": self.model_used,
            "scenario": self.scenario,
            "subscription_probability": round(self.subscription_probability, 4),
            "subscription_percentage": round(self.subscription_probability * 100, 2),
            "priority": self.priority,
            "predicted_outcome": self.predicted_outcome,
            "missing_features_count": self.missing_features_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
