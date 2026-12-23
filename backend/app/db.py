import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, ForeignKey, CheckConstraint, String, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

URL = os.getenv("DATABASE_URL", "sqlite:///./trustpay.db")
engine = create_engine(URL, connect_args={"check_same_thread": False} if URL.startswith("sqlite") else {})
Session = sessionmaker(engine, expire_on_commit=False)
now = lambda: datetime.now(timezone.utc)

class Base(DeclarativeBase):
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)

class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="user")

class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (CheckConstraint("amount > 0"), CheckConstraint("risk_score BETWEEN 0 AND 100"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount: Mapped[float]
    payment_method: Mapped[str] = mapped_column(index=True)
    features: Mapped[dict] = mapped_column(JSON)
    prediction: Mapped[str] = mapped_column(index=True)
    probability: Mapped[float]
    risk_score: Mapped[int]
    category: Mapped[str]
    alert = relationship("FraudAlert", cascade="all, delete-orphan", uselist=False)
    logs = relationship("PredictionLog", cascade="all, delete-orphan")

class FraudAlert(Base):
    __tablename__ = "fraud_alerts"
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id"), unique=True)
    severity: Mapped[str]
    status: Mapped[str] = mapped_column(default="open", index=True)

class ModelVersion(Base):
    __tablename__ = "model_versions"
    name: Mapped[str]
    metrics: Mapped[dict] = mapped_column(JSON)

class PredictionLog(Base):
    __tablename__ = "prediction_logs"
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id"), index=True)
    model_name: Mapped[str]
    probability: Mapped[float]

class SystemActivity(Base):
    __tablename__ = "system_activity"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str]
