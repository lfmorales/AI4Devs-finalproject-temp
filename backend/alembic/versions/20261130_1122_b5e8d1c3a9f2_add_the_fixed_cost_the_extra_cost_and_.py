"""add the fixed cost, the extra cost and the rebate exception of a campaign

The fixed cost of a campaign month, the extra cost per thousand delivered impressions of a campaign and its rebate
exception (finance/campaign-costs, finance/rebate-exception), each with its concept or reason, its author and its moment.
Rows are only added and the latest of a key is in force, so each table gets the append-only trigger of the closing's
tables, whose function comes from the margin migration. The checks are generated from the models.

Revision ID: b5e8d1c3a9f2
Revises: f1c6d2b84a57
Create Date: 2026-11-30 11:22:52.354882

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'b5e8d1c3a9f2'
down_revision: str | None = 'f1c6d2b84a57'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APPEND_ONLY = ("campaign_fixed_costs", "campaign_extra_costs", "campaign_rebate_exceptions")


def upgrade() -> None:
    op.create_table('campaign_extra_costs',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('campaign_id', sa.Integer(), nullable=False),
    sa.Column('rate_per_thousand', sa.Numeric(precision=18, scale=6), nullable=False),
    sa.Column('concept', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(btrim(concept)) > 0', name='ck_campaign_extra_costs_concept_not_blank'),
    sa.CheckConstraint('rate_per_thousand >= 0', name='ck_campaign_extra_costs_rate_not_negative'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_campaign_extra_costs_campaign', 'campaign_extra_costs', ['campaign_id', 'id'], unique=False)
    op.create_table('campaign_rebate_exceptions',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('campaign_id', sa.Integer(), nullable=False),
    sa.Column('mode', sa.String(length=16), nullable=False),
    sa.Column('rate', sa.Numeric(precision=7, scale=6), nullable=True),
    sa.Column('counts_towards_counter', sa.Boolean(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(mode = 'fixed_rate') = (rate IS NOT NULL)", name='ck_campaign_rebate_exceptions_rate_with_fixed_rate'),
    sa.CheckConstraint("(mode = 'schedule') = (counts_towards_counter IS NULL)", name='ck_campaign_rebate_exceptions_flag_without_schedule'),
    sa.CheckConstraint("mode IN ('schedule', 'none', 'fixed_rate')", name='ck_campaign_rebate_exceptions_mode'),
    sa.CheckConstraint('length(btrim(reason)) > 0', name='ck_campaign_rebate_exceptions_reason_not_blank'),
    sa.CheckConstraint('rate IS NULL OR rate BETWEEN 0 AND 1', name='ck_campaign_rebate_exceptions_rate_range'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_campaign_rebate_exceptions_campaign', 'campaign_rebate_exceptions', ['campaign_id', 'id'], unique=False)
    op.create_table('campaign_fixed_costs',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('campaign_period_id', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('concept', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('amount >= 0', name='ck_campaign_fixed_costs_amount_not_negative'),
    sa.CheckConstraint('length(btrim(concept)) > 0', name='ck_campaign_fixed_costs_concept_not_blank'),
    sa.ForeignKeyConstraint(['campaign_period_id'], ['campaign_periods.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_campaign_fixed_costs_period', 'campaign_fixed_costs', ['campaign_period_id', 'id'], unique=False)
    for table in _APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_append_only_change()"
        )


def downgrade() -> None:
    for table in _APPEND_ONLY:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.drop_index('ix_campaign_fixed_costs_period', table_name='campaign_fixed_costs')
    op.drop_table('campaign_fixed_costs')
    op.drop_index('ix_campaign_rebate_exceptions_campaign', table_name='campaign_rebate_exceptions')
    op.drop_table('campaign_rebate_exceptions')
    op.drop_index('ix_campaign_extra_costs_campaign', table_name='campaign_extra_costs')
    op.drop_table('campaign_extra_costs')
