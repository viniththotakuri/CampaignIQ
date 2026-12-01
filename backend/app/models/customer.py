"""Customer ORM model (UCI Bank Marketing features & contact metadata)."""

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from ..database import Base
from .base import utc_now


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(30), nullable=False)

    # Demographic features (UCI Bank Marketing)
    age = Column(Integer, nullable=False)
    job = Column(String(50), nullable=False)
    marital = Column(String(30), nullable=False)
    education = Column(String(50), nullable=False)
    default = Column(String(10), nullable=False, default="no")
    housing = Column(String(10), nullable=False, default="no")
    loan = Column(String(10), nullable=False, default="no")

    # Campaign contact features
    contact = Column(String(20), nullable=True)
    month = Column(String(10), nullable=True)
    day_of_week = Column(String(10), nullable=True)
    campaign = Column(Integer, nullable=True, default=1)
    pdays = Column(Integer, nullable=True, default=999)
    previous = Column(Integer, nullable=True, default=0)
    poutcome = Column(String(30), nullable=True, default="nonexistent")

    # Macroeconomic indicators
    emp_var_rate = Column(Float, nullable=True)
    cons_price_idx = Column(Float, nullable=True)
    cons_conf_idx = Column(Float, nullable=True)
    euribor3m = Column(Float, nullable=True)
    nr_employed = Column(Float, nullable=True)

    # Campaign association (nullable for legacy/global pool customers)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True, index=True)

    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    source_campaign = relationship("Campaign", foreign_keys=[campaign_id])
    predictions = relationship("Prediction", back_populates="customer", cascade="all, delete-orphan")
    assignments = relationship("Assignment", back_populates="customer", cascade="all, delete-orphan")
    call_logs = relationship("CallLog", back_populates="customer")
    followups = relationship("FollowUp", back_populates="customer")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "phone": self.phone,
            "age": self.age,
            "job": self.job,
            "marital": self.marital,
            "education": self.education,
            "default": self.default,
            "housing": self.housing,
            "loan": self.loan,
            "contact": self.contact,
            "month": self.month,
            "day_of_week": self.day_of_week,
            "campaign": self.campaign,
            "pdays": self.pdays,
            "previous": self.previous,
            "poutcome": self.poutcome,
            "emp_var_rate": self.emp_var_rate,
            "cons_price_idx": self.cons_price_idx,
            "cons_conf_idx": self.cons_conf_idx,
            "euribor3m": self.euribor3m,
            "nr_employed": self.nr_employed,
            "campaign_id": self.campaign_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
