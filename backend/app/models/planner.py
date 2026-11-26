"""Planner persistence, scoped to the existing Sandbox DemoSession."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, VndAmount, new_id, utc_now

CATEGORIES = (
    "'INCOME_STABLE', 'INCOME_ONEOFF', 'EXPENSE_FIXED', 'EXPENSE_DINING', "
    "'EXPENSE_SHOPPING', 'EXPENSE_OTHER', 'INTERNAL_TRANSFER', 'UNCATEGORIZED'"
)


class PlannerRecord:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    demo_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("demo_sessions.id", ondelete="CASCADE"),
        index=True,
    )


class ConsentRecord(PlannerRecord, Base):
    __tablename__ = "consent_records"
    __table_args__ = (
        UniqueConstraint("demo_session_id", "purpose"),
        CheckConstraint("purpose IN ('PLANNING', 'MARKETING')", name="purpose"),
    )

    purpose: Mapped[str] = mapped_column(
        String(20), default="PLANNING", server_default="PLANNING"
    )
    granted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    configuration_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        default=dict,
        server_default=text("'{}'"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class CashflowTransactionMeta(PlannerRecord, Base):
    __tablename__ = "cashflow_transactions_meta"
    __table_args__ = (
        UniqueConstraint("transaction_id"),
        ForeignKeyConstraint(
            ["transaction_id", "demo_session_id"],
            ["transactions.id", "transactions.demo_session_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(f"category IN ({CATEGORIES})", name="category"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),
    )

    transaction_id: Mapped[str] = mapped_column(String(36))
    category: Mapped[str] = mapped_column(
        String(30), default="UNCATEGORIZED", server_default="UNCATEGORIZED"
    )
    is_fixed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    needs_review: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    user_overridden: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    is_overspending: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")


class UserCategoryRule(PlannerRecord, Base):
    __tablename__ = "user_category_rules"
    __table_args__ = (
        CheckConstraint(f"assigned_category IN ({CATEGORIES})", name="category"),
        CheckConstraint("amount_min_vnd >= 0", name="min_amount"),
        CheckConstraint("amount_max_vnd >= amount_min_vnd", name="amount_range"),
        CheckConstraint("day_of_month_approx BETWEEN 1 AND 31", name="day_of_month"),
    )

    match_account_number: Mapped[str] = mapped_column(String(50))
    amount_min_vnd: Mapped[int] = mapped_column(
        VndAmount(), default=0, server_default="0"
    )
    amount_max_vnd: Mapped[int | None] = mapped_column(VndAmount())
    day_of_month_approx: Mapped[int | None] = mapped_column(Integer)
    assigned_category: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class FinancialPlan(PlannerRecord, Base):
    __tablename__ = "financial_plans"
    __table_args__ = (
        UniqueConstraint("demo_session_id", "version"),
        UniqueConstraint("id", "demo_session_id"),
        ForeignKeyConstraint(
            ["parent_plan_id", "demo_session_id"],
            ["financial_plans.id", "financial_plans.demo_session_id"],
        ),
        Index(
            "uq_financial_plans_active_session",
            "demo_session_id",
            unique=True,
            sqlite_where=text("is_active"),
            postgresql_where=text("is_active"),
        ),
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint(
            "parent_plan_id IS NULL OR parent_plan_id != id", name="parent_not_self"
        ),
        CheckConstraint("risk_level_input BETWEEN 1 AND 5", name="risk_level_input"),
        CheckConstraint(
            "effective_risk_level BETWEEN 1 AND 5", name="effective_risk_level"
        ),
        CheckConstraint("safe_surplus_vnd >= 0", name="safe_surplus"),
        CheckConstraint("status IN ('DRAFT', 'EXECUTED')", name="status"),
    )

    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true()
    )
    parent_plan_id: Mapped[str | None] = mapped_column(String(36))
    change_reason: Mapped[str | None] = mapped_column(Text)
    policy_version: Mapped[str] = mapped_column(String(30))
    risk_level_input: Mapped[int] = mapped_column(Integer)
    effective_risk_level: Mapped[int] = mapped_column(Integer)
    safe_surplus_vnd: Mapped[int] = mapped_column(VndAmount())
    goals_json: Mapped[list] = mapped_column(JSON, default=list)
    allocation_json: Mapped[list] = mapped_column(JSON, default=list)
    projection_json: Mapped[list] = mapped_column(JSON, default=list)
    simulation_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        default=dict,
        server_default=text("'{}'"),
    )
    goal_contributions_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        default=dict,
        server_default=text("'{}'"),
    )
    status: Mapped[str] = mapped_column(
        String(20), default="DRAFT", server_default="DRAFT"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ExecutionDraftRecord(PlannerRecord, Base):
    __tablename__ = "execution_drafts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "demo_session_id"],
            ["financial_plans.id", "financial_plans.demo_session_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("plan_version >= 1", name="version"),
        CheckConstraint(
            "(executed AND receipt_json IS NOT NULL) OR (NOT executed AND receipt_json IS NULL)",
            name="receipt_state",
        ),
        Index(
            "uq_execution_drafts_executed_plan",
            "plan_id",
            unique=True,
            sqlite_where=text("executed"),
            postgresql_where=text("executed"),
        ),
    )
    plan_id: Mapped[str] = mapped_column(String(36))
    plan_version: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql")
    )
    receipt_json: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
    )
    executed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ChatMessage(PlannerRecord, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('USER', 'ASSISTANT')", name="role"),
        Index(
            "ix_chat_messages_session_created", "demo_session_id", "created_at", "id"
        ),
    )

    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    conversation_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class UserMemoryFact(PlannerRecord, Base):
    __tablename__ = "user_memory_facts"
    __table_args__ = (
        CheckConstraint(
            "fact_type IN ('PSYCHOLOGY', 'PRIORITY', 'LIFE_EVENT')", name="fact_type"
        ),
        CheckConstraint("status IN ('ACTIVE', 'SUPERSEDED')", name="status"),
    )

    fact_type: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20), default="ACTIVE", server_default="ACTIVE"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
