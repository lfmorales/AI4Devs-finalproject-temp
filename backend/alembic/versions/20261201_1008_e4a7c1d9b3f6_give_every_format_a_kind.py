"""give every format a kind

A format has a kind, `display` or `video`, which decides the quality thresholds the lines of the format take
(desk-alerts). It is mandatory and defaults to `display`, so that a master loaded without one is display. The formats
named Vídeo or Video, in any case, become `video`; every other stored format keeps `display`. The names are compared
in Python, not with `lower()`: in a database with the C locale `lower()` leaves an accented capital as it is, and
«VÍDEO» would stay display.

Revision ID: e4a7c1d9b3f6
Revises: d9b3f5a7c2e4
Create Date: 2026-12-01 10:08:55.248944

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'e4a7c1d9b3f6'
down_revision: str | None = 'd9b3f5a7c2e4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_VIDEO_NAMES = ('vídeo', 'video')


def upgrade() -> None:
    op.add_column('formats', sa.Column('kind', sa.String(length=8), server_default=sa.text("'display'"), nullable=False))
    connection = op.get_bind()
    formats = connection.execute(sa.text("SELECT id, name FROM formats")).all()
    for format_id, name in formats:
        if name.strip().casefold() in _VIDEO_NAMES:
            connection.execute(sa.text("UPDATE formats SET kind = 'video' WHERE id = :id"), {"id": format_id})
    op.create_check_constraint('ck_formats_kind', 'formats', "kind IN ('display', 'video')")


def downgrade() -> None:
    op.drop_constraint('ck_formats_kind', 'formats', type_='check')
    op.drop_column('formats', 'kind')
