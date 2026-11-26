"""Transaction and double-entry ledger database models."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, VndAmount


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("id", "demo_session_id"),
        CheckConstraint("amount_vnd > 0", name="positive_amount"),
        CheckConstraint("fee_vnd >= 0", name="nonnegative_fee"),
        UniqueConstraint("demo_session_id", "idempotency_key"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    demo_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("demo_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    payment_intent_id: Mapped[str | None] = mapped_column(
        String(36), unique=True, nullable=True
    )
    source_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    destination_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    amount_vnd: Mapped[int] = mapped_column(VndAmount(), nullable=False)
    memo: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    cashflow_source: Mapped[str] = mapped_column(
        String(80), default="SANDBOX", server_default="SANDBOX"
    )
    fee_vnd: Mapped[int] = mapped_column(VndAmount(), default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="SUCCESS", nullable=False
    )  # SUCCESS, FAILED
    idempotency_key: Mapped[str | None] = mapped_column(
        String(100), index=True, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    source_account = relationship("Account", foreign_keys=[source_account_id])
    destination_account = relationship("Account", foreign_keys=[destination_account_id])
    ledger_entries = relationship(
        "LedgerEntry", back_populates="transaction", cascade="all, delete-orphan"
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("direction IN ('DEBIT', 'CREDIT')", name="direction"),
        CheckConstraint("amount_vnd > 0", name="positive_amount"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # DEBIT, CREDIT
    amount_vnd: Mapped[int] = mapped_column(VndAmount(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )

    transaction = relationship("Transaction", back_populates="ledger_entries")
    account = relationship("Account", back_populates="ledger_entries")
