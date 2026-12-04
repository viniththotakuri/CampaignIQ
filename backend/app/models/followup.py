"""FollowUp ORM model (scheduled follow-ups and resolution status)."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class FollowUp(Base):
    __tablename__ = "followups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True, index=True)
    call_log_id = Column(Integer, ForeignKey("call_logs.id"), nullable=True, index=True)
    scheduled_date = Column(DateTime, nullable=False)
    notes = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # 'pending', 'completed', 'overdue', 'cancelled'
    created_at = Column(DateTime, default=utc_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_followups_status_sched", "status", "scheduled_date"),
        Index("ix_followups_agent_status", "agent_id", "status"),
    )

    # Relationships
    customer = relationship("Customer", back_populates="followups")
    agent = relationship("User", back_populates="followups")
    call_log = relationship("CallLog", back_populates="followup")

    def to_dict(self):
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "agent_id": self.agent_id,
            "campaign_id": self.campaign_id,
            "call_log_id": self.call_log_id,
            "scheduled_date": self.scheduled_date.isoformat() if self.scheduled_date else None,
            "notes": self.notes,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }
