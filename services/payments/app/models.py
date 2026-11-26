from datetime import datetime
from sqlalchemy import String, Integer, BigInteger, Text, DateTime, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class Gateway(Base):
    __tablename__ = "gateways"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config_json: Mapped[str] = mapped_column(Text, default="{}")

class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer)
    amount_toman: Mapped[int] = mapped_column(BigInteger)
    gateway_code: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="initiated")
    authority: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    raw_callback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
