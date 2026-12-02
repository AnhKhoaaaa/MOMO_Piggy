"""Versioned urgent-expense previews and atomic sandbox receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0006_expense_cases"
down_revision = "0005_sandbox_receipts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "expense_cases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("demo_session_id", sa.String(36), sa.ForeignKey("demo_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("review", sa.JSON(), nullable=False),
        sa.Column("refills", sa.JSON(), nullable=False),
        sa.Column("receipt", sa.JSON(none_as_null=True), nullable=True),
    )
    op.create_index("ix_expense_cases_demo_session_id", "expense_cases", ["demo_session_id"])


def downgrade():
    op.drop_table("expense_cases")
