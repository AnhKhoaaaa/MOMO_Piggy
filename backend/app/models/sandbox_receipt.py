"""Atomic, durable receipts for retries of a Sandbox transaction request."""
from sqlalchemy import JSON, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.planner import PlannerRecord


class SandboxTransactionReceipt(PlannerRecord, Base):
    __tablename__ = "sandbox_transaction_receipts"
    __table_args__ = (
        UniqueConstraint("demo_session_id", "request_id"),
        ForeignKeyConstraint(["transaction_id", "demo_session_id"],
            ["transactions.id", "transactions.demo_session_id"], ondelete="CASCADE"),
    )
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    result_json: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    response_json: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=True)
