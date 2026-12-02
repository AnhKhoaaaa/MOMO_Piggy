"""Replay logical command results after lost responses; no changes to money tables."""
from alembic import op
import sqlalchemy as sa
revision = '0007_command_receipts'
down_revision = '0006_expense_cases'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('command_receipts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('demo_session_id', sa.String(36), sa.ForeignKey('demo_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('operation', sa.String(40), nullable=False),
        sa.Column('command_key', sa.String(128), nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('response_json', sa.JSON(), nullable=False),
        sa.UniqueConstraint('demo_session_id', 'operation', 'command_key'))
    op.create_index('ix_command_receipts_demo_session_id', 'command_receipts', ['demo_session_id'])


def downgrade():
    op.drop_table('command_receipts')
