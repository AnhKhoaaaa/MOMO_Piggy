"""Atomic responses for retried logical commands, separate from money receipts."""
from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base
from app.models.planner import PlannerRecord


class CommandReceipt(PlannerRecord, Base):
    __tablename__ = 'command_receipts'
    __table_args__ = (UniqueConstraint('demo_session_id', 'operation', 'command_key'),)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)
    command_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_json: Mapped[dict] = mapped_column(JSON, nullable=False)
