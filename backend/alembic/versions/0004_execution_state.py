"""Persist plan simulation snapshots and atomic execution drafts/receipts."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004_execution_state"
down_revision = "0003_cashflow_sources"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("simulation_json", "goal_contributions_json"):
        op.add_column(
            "financial_plans",
            sa.Column(
                name,
                sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                nullable=False,
                server_default=sa.text("'{}'"),
            ),
        )
    op.create_table(
        "execution_drafts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("demo_session_id", sa.String(36), nullable=False),
        sa.Column("plan_id", sa.String(36), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column(
            "payload_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "receipt_json",
            sa.JSON(none_as_null=True).with_variant(
                postgresql.JSONB(none_as_null=True), "postgresql"
            ),
            nullable=True,
        ),
        sa.Column("executed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["demo_session_id"],
            ["demo_sessions.id"],
            name=op.f("fk_execution_drafts_demo_session_id_demo_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id", "demo_session_id"],
            ["financial_plans.id", "financial_plans.demo_session_id"],
            name=op.f("fk_execution_drafts_plan_id_financial_plans"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "plan_version >= 1", name=op.f("ck_execution_drafts_version")
        ),
        sa.CheckConstraint(
            "(executed AND receipt_json IS NOT NULL) OR (NOT executed AND receipt_json IS NULL)",
            name=op.f("ck_execution_drafts_receipt_state"),
        ),
    )
    op.create_index(
        "ix_execution_drafts_demo_session_id", "execution_drafts", ["demo_session_id"]
    )
    op.create_index(
        "uq_execution_drafts_executed_plan",
        "execution_drafts",
        ["plan_id"],
        unique=True,
        sqlite_where=sa.text("executed"),
        postgresql_where=sa.text("executed"),
    )


def downgrade():
    op.drop_index("uq_execution_drafts_executed_plan", table_name="execution_drafts")
    op.drop_index("ix_execution_drafts_demo_session_id", table_name="execution_drafts")
    op.drop_table("execution_drafts")
    op.drop_column("financial_plans", "goal_contributions_json")
    op.drop_column("financial_plans", "simulation_json")
