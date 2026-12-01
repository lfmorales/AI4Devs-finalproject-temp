"""add the target margins, the quality thresholds and the measurement flags

The settings the control desk's warnings are computed from (campaign/alert-settings): the target margins, the quality
thresholds and the measurement flags, each row with its author and its moment. Rows are only added and the latest of a key
is in force, so each table gets the append-only trigger of the closing's tables, whose function comes from the margin
migration. The migration inserts the eight initial defaults with no author; they key on a channel family and a format kind,
not on a row of the channel or format catalogues, so a database whose masters are loaded afterwards has them. The tables
and their checks are generated from the models.

Revision ID: a3d7f1b5c9e2
Revises: e4a7c1d9b3f6
Create Date: 2026-12-01 13:36:41.043062

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'a3d7f1b5c9e2'
down_revision: str | None = 'e4a7c1d9b3f6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APPEND_ONLY = ("target_margin_settings", "quality_threshold_settings", "campaign_measurement_settings")

# The initial defaults, as the table of campaign/alert-settings gives them: (channel family, target margin in points).
_TARGET_MARGINS = (("display", "40.00"), ("dooh", "25.00"), ("ctv", "25.00"))
# (format kind, metric, threshold in points). There is no display VTR.
_THRESHOLDS = (
    ("display", "ctr", "0.40"),
    ("display", "viewability", "65.00"),
    ("video", "ctr", "0.10"),
    ("video", "viewability", "65.00"),
    ("video", "vtr", "75.00"),
)


def upgrade() -> None:
    op.create_table('campaign_measurement_settings',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('campaign_id', sa.Integer(), nullable=False),
    sa.Column('measurement', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_campaign_measurement_settings_campaign', 'campaign_measurement_settings', ['campaign_id', 'id'], unique=False)
    op.create_table('quality_threshold_settings',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('level', sa.String(length=16), nullable=False),
    sa.Column('format_kind', sa.String(length=8), nullable=True),
    sa.Column('metric', sa.String(length=16), nullable=False),
    sa.Column('campaign_id', sa.Integer(), nullable=True),
    sa.Column('campaign_line_id', sa.Integer(), nullable=True),
    sa.Column('threshold_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(level = 'default' AND format_kind IS NOT NULL AND campaign_id IS NULL AND campaign_line_id IS NULL) OR (level = 'campaign' AND format_kind IS NOT NULL AND campaign_id IS NOT NULL AND campaign_line_id IS NULL) OR (level = 'line' AND format_kind IS NULL AND campaign_line_id IS NOT NULL AND campaign_id IS NULL)", name='ck_quality_threshold_settings_level_key'),
    sa.CheckConstraint("NOT (format_kind = 'display' AND metric = 'vtr')", name='ck_quality_threshold_settings_no_display_vtr'),
    sa.CheckConstraint("format_kind IN ('display', 'video')", name='ck_quality_threshold_settings_kind'),
    sa.CheckConstraint("level <> 'default' OR threshold_pct IS NOT NULL", name='ck_quality_threshold_settings_default_has_value'),
    sa.CheckConstraint("level = 'default' OR created_by IS NOT NULL", name='ck_quality_threshold_settings_author'),
    sa.CheckConstraint("level IN ('default', 'campaign', 'line')", name='ck_quality_threshold_settings_level'),
    sa.CheckConstraint("metric IN ('ctr', 'viewability', 'vtr')", name='ck_quality_threshold_settings_metric'),
    sa.CheckConstraint('threshold_pct BETWEEN 0 AND 100', name='ck_quality_threshold_settings_percentage_range'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], ),
    sa.ForeignKeyConstraint(['campaign_line_id'], ['campaign_lines.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_quality_threshold_settings_campaign', 'quality_threshold_settings', ['campaign_id', 'id'], unique=False)
    op.create_index('ix_quality_threshold_settings_line', 'quality_threshold_settings', ['campaign_line_id', 'id'], unique=False)
    op.create_table('target_margin_settings',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('level', sa.String(length=16), nullable=False),
    sa.Column('channel_family', sa.String(length=8), nullable=True),
    sa.Column('campaign_id', sa.Integer(), nullable=True),
    sa.Column('campaign_line_id', sa.Integer(), nullable=True),
    sa.Column('target_margin_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(level = 'default' AND channel_family IS NOT NULL AND campaign_id IS NULL AND campaign_line_id IS NULL) OR (level = 'campaign' AND campaign_id IS NOT NULL AND channel_family IS NULL AND campaign_line_id IS NULL) OR (level = 'line' AND campaign_line_id IS NOT NULL AND channel_family IS NULL AND campaign_id IS NULL)", name='ck_target_margin_settings_level_key'),
    sa.CheckConstraint("channel_family IN ('display', 'dooh', 'ctv')", name='ck_target_margin_settings_family'),
    sa.CheckConstraint("level <> 'default' OR target_margin_pct IS NOT NULL", name='ck_target_margin_settings_default_has_value'),
    sa.CheckConstraint("level = 'default' OR created_by IS NOT NULL", name='ck_target_margin_settings_author'),
    sa.CheckConstraint("level IN ('default', 'campaign', 'line')", name='ck_target_margin_settings_level'),
    sa.CheckConstraint('target_margin_pct BETWEEN 0 AND 100', name='ck_target_margin_settings_percentage_range'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], ),
    sa.ForeignKeyConstraint(['campaign_line_id'], ['campaign_lines.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_target_margin_settings_campaign', 'target_margin_settings', ['campaign_id', 'id'], unique=False)
    op.create_index('ix_target_margin_settings_line', 'target_margin_settings', ['campaign_line_id', 'id'], unique=False)
    for table in _APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_append_only_change()"
        )
    for family, pct in _TARGET_MARGINS:
        op.execute(
            "INSERT INTO target_margin_settings (level, channel_family, target_margin_pct) "
            f"VALUES ('default', '{family}', {pct})"
        )
    for kind, metric, pct in _THRESHOLDS:
        op.execute(
            "INSERT INTO quality_threshold_settings (level, format_kind, metric, threshold_pct) "
            f"VALUES ('default', '{kind}', '{metric}', {pct})"
        )


def downgrade() -> None:
    for table in _APPEND_ONLY:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.drop_index('ix_target_margin_settings_line', table_name='target_margin_settings')
    op.drop_index('ix_target_margin_settings_campaign', table_name='target_margin_settings')
    op.drop_table('target_margin_settings')
    op.drop_index('ix_quality_threshold_settings_line', table_name='quality_threshold_settings')
    op.drop_index('ix_quality_threshold_settings_campaign', table_name='quality_threshold_settings')
    op.drop_table('quality_threshold_settings')
    op.drop_index('ix_campaign_measurement_settings_campaign', table_name='campaign_measurement_settings')
    op.drop_table('campaign_measurement_settings')
