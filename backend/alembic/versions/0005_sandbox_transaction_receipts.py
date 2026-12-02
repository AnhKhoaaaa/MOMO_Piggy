"""Durable Sandbox retry receipts; no changes to historical financial amounts."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0005_sandbox_receipts"
down_revision = "0004_execution_state"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table("sandbox_transaction_receipts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("demo_session_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("transaction_id", sa.String(36), nullable=False),
        sa.Column("payload_json", json_type, nullable=False),
        sa.Column("result_json", json_type, nullable=False),
        sa.Column("response_json", sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql"), nullable=True),
        sa.ForeignKeyConstraint(["demo_session_id"], ["demo_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transaction_id", "demo_session_id"],
            ["transactions.id", "transactions.demo_session_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("demo_session_id", "request_id"))
    op.create_index("ix_sandbox_transaction_receipts_demo_session_id", "sandbox_transaction_receipts", ["demo_session_id"])


def downgrade():
    op.drop_index("ix_sandbox_transaction_receipts_demo_session_id", table_name="sandbox_transaction_receipts")
    op.drop_table("sandbox_transaction_receipts")
