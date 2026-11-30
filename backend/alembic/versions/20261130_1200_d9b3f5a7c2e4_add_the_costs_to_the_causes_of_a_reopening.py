"""add the costs of a campaign to the causes of a reopening

A fixed cost, an extra cost and a rebate exception of a campaign reopen its reviewed months (desk-costs). They are edits
of the campaign, not of a flight, so they name none: the check that ties a flight to the three edits of a flight already
says so and does not change. Only the list of causes grows.

A downgrade is refused while an event holds one of the new causes, since the previous list cannot hold it: restoring
that check fails on such a row and nothing is changed.

Revision ID: d9b3f5a7c2e4
Revises: c7a2e4f6b8d1
Create Date: 2026-11-30 12:00:00.000000

"""
from collections.abc import Sequence

from alembic import op


revision: str = 'd9b3f5a7c2e4'
down_revision: str | None = 'c7a2e4f6b8d1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_TABLE = 'campaign_period_reviews'
_CHECK = 'ck_campaign_period_reviews_cause'
_BEFORE = "cause IS NULL OR cause IN ('withdrawn', 'adjustment', 'carryover', 'carryover_billable')"
_AFTER = (
    "cause IS NULL OR cause IN ('withdrawn', 'adjustment', 'carryover', 'carryover_billable', 'fixed_cost',"
    " 'extra_cost', 'rebate_exception')"
)


def upgrade() -> None:
    op.drop_constraint(_CHECK, _TABLE, type_='check')
    op.create_check_constraint(_CHECK, _TABLE, _AFTER)


def downgrade() -> None:
    op.drop_constraint(_CHECK, _TABLE, type_='check')
    op.create_check_constraint(_CHECK, _TABLE, _BEFORE)
