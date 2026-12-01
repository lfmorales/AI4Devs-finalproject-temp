"""freeze the target margin of a closed flight

A closing freezes, beside the rates it already froze, the target margin the flight was resolved, its source (`line`,
`campaign` or `default`) and whether its campaign was a measurement campaign (desk-alerts, finance/rebate-accrual).

A row written before this migration holds no target margin, no source and a measurement flag of false, so a flight
closed before this change reads `no_target`: nothing is backfilled, because the values in force today are not the ones
its closing saw. Nullable columns and a column with a constant default rewrite no row, so the append-only triggers of
`applied_rates` do not fire. The checks are added by hand: Alembic does not detect them.

Revision ID: b8e2d4f6a1c3
Revises: a3d7f1b5c9e2
Create Date: 2026-12-01 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'b8e2d4f6a1c3'
down_revision: str | None = 'a3d7f1b5c9e2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_RATES = 'applied_rates'
_CHECKS = {
    'ck_applied_rates_target_with_its_source': '(target_margin_pct IS NULL) = (target_margin_source IS NULL)',
    'ck_applied_rates_target_source':
        "target_margin_source IS NULL OR target_margin_source IN ('line', 'campaign', 'default')",
    'ck_applied_rates_target_percentage_range': 'target_margin_pct IS NULL OR target_margin_pct BETWEEN 0 AND 100',
}


def upgrade() -> None:
    op.add_column(_RATES, sa.Column('target_margin_pct', sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column(_RATES, sa.Column('target_margin_source', sa.String(length=8), nullable=True))
    op.add_column(
        _RATES, sa.Column('measurement_campaign', sa.Boolean(), server_default=sa.text('false'), nullable=False)
    )
    for name, condition in _CHECKS.items():
        op.create_check_constraint(name, _RATES, condition)


def downgrade() -> None:
    # The frozen targets are lost: a later upgrade reads every row as frozen before this change.
    for name in _CHECKS:
        op.drop_constraint(name, _RATES, type_='check')
    op.drop_column(_RATES, 'measurement_campaign')
    op.drop_column(_RATES, 'target_margin_source')
    op.drop_column(_RATES, 'target_margin_pct')
