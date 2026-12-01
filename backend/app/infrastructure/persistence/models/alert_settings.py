"""The settings the control desk's warnings are computed from (campaign/alert-settings).

Three append-only tables: the target margins, the quality thresholds and the measurement flags. A row is never updated or
deleted; the row with the highest id of its key is the one in force. A campaign or line row without a value returns its key
to the next level. The migration inserts the eight initial defaults with no author.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base

_PERCENTAGE = Numeric(5, 2)


class TargetMarginSettingRecord(Base):
    """The target margin of a channel family (default), of a campaign or of a line, in percentage points."""

    __tablename__ = "target_margin_settings"
    __table_args__ = (
        CheckConstraint("level IN ('default', 'campaign', 'line')", name="ck_target_margin_settings_level"),
        CheckConstraint("channel_family IN ('display', 'dooh', 'ctv')", name="ck_target_margin_settings_family"),
        CheckConstraint(
            "(level = 'default' AND channel_family IS NOT NULL AND campaign_id IS NULL AND campaign_line_id IS NULL)"
            " OR (level = 'campaign' AND campaign_id IS NOT NULL AND channel_family IS NULL"
            " AND campaign_line_id IS NULL)"
            " OR (level = 'line' AND campaign_line_id IS NOT NULL AND channel_family IS NULL AND campaign_id IS NULL)",
            name="ck_target_margin_settings_level_key",
        ),
        CheckConstraint(
            "target_margin_pct BETWEEN 0 AND 100", name="ck_target_margin_settings_percentage_range"
        ),
        CheckConstraint(
            "level <> 'default' OR target_margin_pct IS NOT NULL", name="ck_target_margin_settings_default_has_value"
        ),
        CheckConstraint("level = 'default' OR created_by IS NOT NULL", name="ck_target_margin_settings_author"),
        Index("ix_target_margin_settings_campaign", "campaign_id", "id"),
        Index("ix_target_margin_settings_line", "campaign_line_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    channel_family: Mapped[str | None] = mapped_column(String(8), nullable=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), nullable=True)
    campaign_line_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_lines.id"), nullable=True)
    target_margin_pct: Mapped[Decimal | None] = mapped_column(_PERCENTAGE, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class QualityThresholdSettingRecord(Base):
    """The threshold of a format kind and metric (default), of a campaign's kind and metric or of a line's metric."""

    __tablename__ = "quality_threshold_settings"
    __table_args__ = (
        CheckConstraint("level IN ('default', 'campaign', 'line')", name="ck_quality_threshold_settings_level"),
        CheckConstraint("format_kind IN ('display', 'video')", name="ck_quality_threshold_settings_kind"),
        CheckConstraint("metric IN ('ctr', 'viewability', 'vtr')", name="ck_quality_threshold_settings_metric"),
        CheckConstraint(
            "(level = 'default' AND format_kind IS NOT NULL AND campaign_id IS NULL AND campaign_line_id IS NULL)"
            " OR (level = 'campaign' AND format_kind IS NOT NULL AND campaign_id IS NOT NULL"
            " AND campaign_line_id IS NULL)"
            " OR (level = 'line' AND format_kind IS NULL AND campaign_line_id IS NOT NULL AND campaign_id IS NULL)",
            name="ck_quality_threshold_settings_level_key",
        ),
        CheckConstraint(
            "NOT (format_kind = 'display' AND metric = 'vtr')", name="ck_quality_threshold_settings_no_display_vtr"
        ),
        CheckConstraint(
            "threshold_pct BETWEEN 0 AND 100", name="ck_quality_threshold_settings_percentage_range"
        ),
        CheckConstraint(
            "level <> 'default' OR threshold_pct IS NOT NULL", name="ck_quality_threshold_settings_default_has_value"
        ),
        CheckConstraint("level = 'default' OR created_by IS NOT NULL", name="ck_quality_threshold_settings_author"),
        Index("ix_quality_threshold_settings_campaign", "campaign_id", "id"),
        Index("ix_quality_threshold_settings_line", "campaign_line_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    format_kind: Mapped[str | None] = mapped_column(String(8), nullable=True)
    metric: Mapped[str] = mapped_column(String(16), nullable=False)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), nullable=True)
    campaign_line_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_lines.id"), nullable=True)
    threshold_pct: Mapped[Decimal | None] = mapped_column(_PERCENTAGE, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class CampaignMeasurementSettingRecord(Base):
    """Whether a campaign is a measurement campaign. The latest of a campaign is in force."""

    __tablename__ = "campaign_measurement_settings"
    __table_args__ = (Index("ix_campaign_measurement_settings_campaign", "campaign_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    measurement: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
