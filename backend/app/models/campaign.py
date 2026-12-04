"""Campaign ORM model (metadata & operational lifecycle status)."""

from datetime import date, datetime
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    product = Column(String(100), nullable=True, default="Term Deposit")
    description = Column(Text, nullable=True)
    target_calls = Column(Integer, nullable=False, default=100)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="created")  # 'created', 'draft', 'active', 'paused', 'completed'
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    creator = relationship("User", back_populates="campaigns_created")
    predictions = relationship("Prediction", back_populates="campaign", cascade="all, delete-orphan")
    assignments = relationship("Assignment", back_populates="campaign", cascade="all, delete-orphan")
    call_logs = relationship("CallLog", back_populates="campaign")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "product": self.product or "Term Deposit",
            "description": self.description,
            "target_calls": self.target_calls,
            "start_date": self.start_date.isoformat() if isinstance(self.start_date, (date, datetime)) else self.start_date,
            "end_date": self.end_date.isoformat() if isinstance(self.end_date, (date, datetime)) else self.end_date,
            "status": self.status,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
