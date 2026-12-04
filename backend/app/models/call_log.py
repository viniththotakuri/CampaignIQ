"""CallLog ORM model (operational call outcomes, durations, notes)."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class CallLog(Base):
    __tablename__ = "call_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    assignment_id = Column(Integer, ForeignKey("assignments.id"), nullable=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True, index=True)
    call_outcome = Column(String(50), nullable=False)
    duration_seconds = Column(Integer, default=0, nullable=False)
    remarks = Column(Text, nullable=True)
    called_at = Column(DateTime, default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_call_logs_campaign_outcome", "campaign_id", "call_outcome"),
        Index("ix_call_logs_agent_outcome", "agent_id", "call_outcome"),
    )

    # Relationships
    assignment = relationship("Assignment", back_populates="call_logs")
    customer = relationship("Customer", back_populates="call_logs")
    agent = relationship("User", back_populates="call_logs")
    campaign = relationship("Campaign", back_populates="call_logs")
    followup = relationship("FollowUp", back_populates="call_log", uselist=False)

    def to_dict(self):
        return {
            "id": self.id,
            "assignment_id": self.assignment_id,
            "customer_id": self.customer_id,
            "agent_id": self.agent_id,
            "campaign_id": self.campaign_id,
            "call_outcome": self.call_outcome,
            "duration_seconds": self.duration_seconds,
            "remarks": self.remarks,
            "called_at": self.called_at.isoformat() if self.called_at else None,
        }
