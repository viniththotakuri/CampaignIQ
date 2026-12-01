"""User ORM model (Team Leader & Calling Agent)."""

from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.orm import relationship
from werkzeug.security import check_password_hash, generate_password_hash

from ..database import Base
from .base import utc_now


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False, default="agent")  # 'leader' or 'agent'
    email = Column(String(120), unique=True, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    max_capacity = Column(Integer, default=50, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    campaigns_created = relationship("Campaign", back_populates="creator")
    assignments = relationship("Assignment", back_populates="agent", cascade="all, delete-orphan")
    call_logs = relationship("CallLog", back_populates="agent")
    followups = relationship("FollowUp", back_populates="agent")

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "full_name": self.full_name,
            "role": self.role,
            "email": self.email,
            "is_active": self.is_active,
            "max_capacity": self.max_capacity if self.max_capacity is not None else 50,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
