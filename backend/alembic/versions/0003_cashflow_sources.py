"""Persist cashflow setup and historical transaction observations."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003_cashflow_sources"
down_revision = "0002_planner_tables"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "consent_records",
        sa.Column(
            "configuration_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "transactions",
        sa.Column("memo", sa.Text(), nullable=False, server_default=sa.text("''")),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "cashflow_source", sa.String(80), nullable=False, server_default="SANDBOX"
        ),
    )


def downgrade():
    op.drop_column("transactions", "cashflow_source")
    op.drop_column("transactions", "memo")
    op.drop_column("consent_records", "configuration_json")
