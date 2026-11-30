"""freeze the costs and the rebate exception of a closed flight

A closing freezes, beside the rates it already froze, the campaign's extra rate in force and the rebate exception that
priced the flight (desk-costs), and the snapshot freezes the extra cost, the flight's part of the fixed cost of its
campaign month and the fixed cost row it was split from. The ladder of `applied_rates` accepts step 0, the campaign
exception, which names its exception and is the only step that does.

A row written before this migration reads an extra rate of zero, no exception, zero costs and no fixed cost row, which
were the costs of its flight: a column added with a constant default rewrites no row, so the append-only triggers of
both tables do not fire and nothing is backfilled. The checks are added by hand: Alembic does not detect them.

Revision ID: c7a2e4f6b8d1
Revises: b5e8d1c3a9f2
Create Date: 2026-11-30 11:41:43.759015

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'c7a2e4f6b8d1'
down_revision: str | None = 'b5e8d1c3a9f2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_RATES = 'applied_rates'
_SNAPSHOTS = 'closed_flight_snapshots'
_EXCEPTION_KEY = 'applied_rates_campaign_rebate_exception_id_fkey'
_FIXED_COST_KEY = 'closed_flight_snapshots_campaign_fixed_cost_id_fkey'
_LADDER = 'ck_applied_rates_ladder_step'
_LADDER_BEFORE = 'ladder_step IN (1, 2, 3, 4, 5, 6, 8)'
_LADDER_AFTER = 'ladder_step IN (0, 1, 2, 3, 4, 5, 6, 8)'
_RATES_CHECKS = {
    'ck_applied_rates_exception_at_step_zero': '(ladder_step = 0) = (campaign_rebate_exception_id IS NOT NULL)',
    'ck_applied_rates_extra_rate_not_negative': 'extra_rate >= 0',
}
_SNAPSHOT_CHECKS = {
    'ck_closed_flight_snapshots_costs_not_negative': 'extra_cost >= 0 AND fixed_cost >= 0',
    'ck_closed_flight_snapshots_fixed_cost_with_its_row': 'fixed_cost = 0 OR campaign_fixed_cost_id IS NOT NULL',
}


def upgrade() -> None:
    op.add_column(_RATES, sa.Column('extra_rate', sa.Numeric(precision=18, scale=6), server_default=sa.text('0'), nullable=False))
    op.add_column(_RATES, sa.Column('campaign_rebate_exception_id', sa.BigInteger(), nullable=True))
    op.create_foreign_key(_EXCEPTION_KEY, _RATES, 'campaign_rebate_exceptions', ['campaign_rebate_exception_id'], ['id'])
    op.drop_constraint(_LADDER, _RATES, type_='check')
    op.create_check_constraint(_LADDER, _RATES, _LADDER_AFTER)
    for name, condition in _RATES_CHECKS.items():
        op.create_check_constraint(name, _RATES, condition)
    op.add_column(_SNAPSHOTS, sa.Column('extra_cost', sa.Numeric(precision=18, scale=2), server_default=sa.text('0'), nullable=False))
    op.add_column(_SNAPSHOTS, sa.Column('fixed_cost', sa.Numeric(precision=18, scale=2), server_default=sa.text('0'), nullable=False))
    op.add_column(_SNAPSHOTS, sa.Column('campaign_fixed_cost_id', sa.BigInteger(), nullable=True))
    op.create_foreign_key(_FIXED_COST_KEY, _SNAPSHOTS, 'campaign_fixed_costs', ['campaign_fixed_cost_id'], ['id'])
    for name, condition in _SNAPSHOT_CHECKS.items():
        op.create_check_constraint(name, _SNAPSHOTS, condition)


def downgrade() -> None:
    # A database that already froze a flight at step 0 cannot go back: the ladder of the previous revision refuses it.
    for name in _SNAPSHOT_CHECKS:
        op.drop_constraint(name, _SNAPSHOTS, type_='check')
    op.drop_constraint(_FIXED_COST_KEY, _SNAPSHOTS, type_='foreignkey')
    op.drop_column(_SNAPSHOTS, 'campaign_fixed_cost_id')
    op.drop_column(_SNAPSHOTS, 'fixed_cost')
    op.drop_column(_SNAPSHOTS, 'extra_cost')
    for name in _RATES_CHECKS:
        op.drop_constraint(name, _RATES, type_='check')
    op.drop_constraint(_LADDER, _RATES, type_='check')
    op.create_check_constraint(_LADDER, _RATES, _LADDER_BEFORE)
    op.drop_constraint(_EXCEPTION_KEY, _RATES, type_='foreignkey')
    op.drop_column(_RATES, 'campaign_rebate_exception_id')
    op.drop_column(_RATES, 'extra_rate')
