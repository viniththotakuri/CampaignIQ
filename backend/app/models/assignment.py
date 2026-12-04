"""Assignment ORM model (workload distribution linking Customer to Agent)."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")  # 'pending', 'in_progress', 'completed'
    priority = Column(String(20), nullable=False, default="Medium")  # 'High', 'Medium', 'Low'
    assigned_at = Column(DateTime, default=utc_now, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("campaign_id", "customer_id", name="uq_campaign_customer"),
        Index("ix_assignments_agent_status", "agent_id", "status"),
        Index("ix_assignments_campaign_status", "campaign_id", "status"),
    )

    # Relationships
    campaign = relationship("Campaign", back_populates="assignments")
    customer = relationship("Customer", back_populates="assignments")
    agent = relationship("User", back_populates="assignments")
    call_logs = relationship("CallLog", back_populates="assignment")

    def to_dict(self):
        return {
            "id": self.id,
            "campaign_id": self.campaign_id,
            "customer_id": self.customer_id,
            "agent_id": self.agent_id,
            "status": self.status,
            "priority": self.priority,
            "assigned_at": self.assigned_at.isoformat() if self.assigned_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
