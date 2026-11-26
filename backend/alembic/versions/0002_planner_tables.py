"""Six session-scoped planner tables.

Revision ID: 0002_planner_tables
Revises: 0001_sandbox_core
"""

import sqlalchemy as sa

from alembic import op

revision = "0002_planner_tables"
down_revision = "0001_sandbox_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("conversation_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "role IN ('USER', 'ASSISTANT')", name=op.f("ck_chat_messages_role")
        ),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_chat_messages_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(
        op.f("ix_chat_messages_demo_session_id"),
        "chat_messages",
        ["demo_session_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_messages_session_created",
        "chat_messages",
        ["demo_session_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "consent_records",
        sa.Column(
            "purpose", sa.String(length=20), server_default="PLANNING", nullable=False
        ),
        sa.Column("granted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('PLANNING', 'MARKETING')",
            name=op.f("ck_consent_records_purpose"),
        ),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_consent_records_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consent_records")),
        sa.UniqueConstraint(
            "demo_session_id",
            "purpose",
            name=op.f("uq_consent_records_demo_session_id"),
        ),
    )
    op.create_index(
        op.f("ix_consent_records_demo_session_id"),
        "consent_records",
        ["demo_session_id"],
        unique=False,
    )
    op.create_table(
        "financial_plans",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("parent_plan_id", sa.String(length=36), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("policy_version", sa.String(length=30), nullable=False),
        sa.Column("risk_level_input", sa.Integer(), nullable=False),
        sa.Column("effective_risk_level", sa.Integer(), nullable=False),
        sa.Column("safe_surplus_vnd", sa.BigInteger(), nullable=False),
        sa.Column("goals_json", sa.JSON(), nullable=False),
        sa.Column("allocation_json", sa.JSON(), nullable=False),
        sa.Column("projection_json", sa.JSON(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="DRAFT", nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'EXECUTED')", name=op.f("ck_financial_plans_status")
        ),
        sa.CheckConstraint(
            "effective_risk_level BETWEEN 1 AND 5",
            name=op.f("ck_financial_plans_effective_risk_level"),
        ),
        sa.CheckConstraint(
            "parent_plan_id IS NULL OR parent_plan_id != id",
            name=op.f("ck_financial_plans_parent_not_self"),
        ),
        sa.CheckConstraint(
            "risk_level_input BETWEEN 1 AND 5",
            name=op.f("ck_financial_plans_risk_level_input"),
        ),
        sa.CheckConstraint(
            "safe_surplus_vnd >= 0", name=op.f("ck_financial_plans_safe_surplus")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_financial_plans_version")),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_financial_plans_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_plan_id", "demo_session_id"],
            ["financial_plans.id", "financial_plans.demo_session_id"],
            name=op.f("fk_financial_plans_parent_plan_id_financial_plans"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_plans")),
        sa.UniqueConstraint(
            "demo_session_id",
            "version",
            name=op.f("uq_financial_plans_demo_session_id"),
        ),
        sa.UniqueConstraint(
            "id", "demo_session_id", name=op.f("uq_financial_plans_id")
        ),
    )
    op.create_index(
        op.f("ix_financial_plans_demo_session_id"),
        "financial_plans",
        ["demo_session_id"],
        unique=False,
    )
    op.create_index(
        "uq_financial_plans_active_session",
        "financial_plans",
        ["demo_session_id"],
        unique=True,
        sqlite_where=sa.text("is_active"),
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "user_category_rules",
        sa.Column("match_account_number", sa.String(length=50), nullable=False),
        sa.Column(
            "amount_min_vnd", sa.BigInteger(), server_default="0", nullable=False
        ),
        sa.Column("amount_max_vnd", sa.BigInteger(), nullable=True),
        sa.Column("day_of_month_approx", sa.Integer(), nullable=True),
        sa.Column("assigned_category", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "assigned_category IN ('INCOME_STABLE', 'INCOME_ONEOFF', 'EXPENSE_FIXED', 'EXPENSE_DINING', 'EXPENSE_SHOPPING', 'EXPENSE_OTHER', 'INTERNAL_TRANSFER', 'UNCATEGORIZED')",
            name=op.f("ck_user_category_rules_category"),
        ),
        sa.CheckConstraint(
            "amount_max_vnd >= amount_min_vnd",
            name=op.f("ck_user_category_rules_amount_range"),
        ),
        sa.CheckConstraint(
            "amount_min_vnd >= 0", name=op.f("ck_user_category_rules_min_amount")
        ),
        sa.CheckConstraint(
            "day_of_month_approx BETWEEN 1 AND 31",
            name=op.f("ck_user_category_rules_day_of_month"),
        ),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_user_category_rules_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_category_rules")),
    )
    op.create_index(
        op.f("ix_user_category_rules_demo_session_id"),
        "user_category_rules",
        ["demo_session_id"],
        unique=False,
    )
    op.create_table(
        "user_memory_facts",
        sa.Column("fact_type", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="ACTIVE", nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "fact_type IN ('PSYCHOLOGY', 'PRIORITY', 'LIFE_EVENT')",
            name=op.f("ck_user_memory_facts_fact_type"),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED')",
            name=op.f("ck_user_memory_facts_status"),
        ),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_user_memory_facts_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_memory_facts")),
    )
    op.create_index(
        op.f("ix_user_memory_facts_demo_session_id"),
        "user_memory_facts",
        ["demo_session_id"],
        unique=False,
    )
    op.create_table(
        "cashflow_transactions_meta",
        sa.Column("transaction_id", sa.String(length=36), nullable=False),
        sa.Column(
            "category",
            sa.String(length=30),
            server_default="UNCATEGORIZED",
            nullable=False,
        ),
        sa.Column("is_fixed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "needs_review", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column(
            "user_overridden", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column(
            "is_overspending", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column("confidence", sa.Float(), server_default="0", nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("demo_session_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "category IN ('INCOME_STABLE', 'INCOME_ONEOFF', 'EXPENSE_FIXED', 'EXPENSE_DINING', 'EXPENSE_SHOPPING', 'EXPENSE_OTHER', 'INTERNAL_TRANSFER', 'UNCATEGORIZED')",
            name=op.f("ck_cashflow_transactions_meta_category"),
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name=op.f("ck_cashflow_transactions_meta_confidence"),
        ),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_cashflow_transactions_meta_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id", "demo_session_id"],
            ["transactions.id", "transactions.demo_session_id"],
            name=op.f("fk_cashflow_transactions_meta_transaction_id_transactions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cashflow_transactions_meta")),
        sa.UniqueConstraint(
            "transaction_id", name=op.f("uq_cashflow_transactions_meta_transaction_id")
        ),
    )
    op.create_index(
        op.f("ix_cashflow_transactions_meta_demo_session_id"),
        "cashflow_transactions_meta",
        ["demo_session_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_cashflow_transactions_meta_demo_session_id"),
        table_name="cashflow_transactions_meta",
    )
    op.drop_table("cashflow_transactions_meta")
    op.drop_index(
        op.f("ix_user_memory_facts_demo_session_id"), table_name="user_memory_facts"
    )
    op.drop_table("user_memory_facts")
    op.drop_index(
        op.f("ix_user_category_rules_demo_session_id"), table_name="user_category_rules"
    )
    op.drop_table("user_category_rules")
    op.drop_index(
        "uq_financial_plans_active_session",
        table_name="financial_plans",
        sqlite_where=sa.text("is_active"),
        postgresql_where=sa.text("is_active"),
    )
    op.drop_index(
        op.f("ix_financial_plans_demo_session_id"), table_name="financial_plans"
    )
    op.drop_table("financial_plans")
    op.drop_index(
        op.f("ix_consent_records_demo_session_id"), table_name="consent_records"
    )
    op.drop_table("consent_records")
    op.drop_index("ix_chat_messages_session_created", table_name="chat_messages")
    op.drop_index(op.f("ix_chat_messages_demo_session_id"), table_name="chat_messages")
    op.drop_table("chat_messages")
