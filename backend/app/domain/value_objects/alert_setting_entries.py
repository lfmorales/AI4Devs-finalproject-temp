"""The settings as they are stored and read: every row with its author and its moment, and the views the reads answer
(campaign/alert-settings). Rows are only added; the latest of a key is the one in force."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.domain.value_objects.alert_settings import (
    ChannelFamily,
    FormatKind,
    QualityMetric,
    ResolvedSetting,
)


@dataclass(frozen=True)
class TargetMarginEntry:
    """A row of the target margins: a family's default (`channel_family`), a campaign's or a line's. A `value` of None
    is «Volver al valor heredado». `created_by` is None only for a default the migration inserted."""

    entry_id: int
    channel_family: ChannelFamily | None
    campaign_id: int | None
    campaign_line_id: int | None
    value: Decimal | None
    created_by: int | None
    created_at: datetime


@dataclass(frozen=True)
class ThresholdEntry:
    """A row of the quality thresholds: a default (kind and metric), a campaign's (campaign, kind and metric) or a
    line's (line and metric, no kind)."""

    entry_id: int
    format_kind: FormatKind | None
    metric: QualityMetric
    campaign_id: int | None
    campaign_line_id: int | None
    value: Decimal | None
    created_by: int | None
    created_at: datetime


@dataclass(frozen=True)
class MeasurementEntry:
    entry_id: int
    campaign_id: int
    measurement: bool
    created_by: int
    created_at: datetime


@dataclass(frozen=True)
class LineInfo:
    """A line of a campaign as the settings need it: where it sits, its channel's name and its format's kind."""

    campaign_line_id: int
    line_number: int
    channel_name: str
    format_kind: FormatKind


@dataclass(frozen=True)
class DefaultSettings:
    """Every default with its history, latest first: one target margin per family, one threshold per kind and metric."""

    target_margins: tuple[tuple[ChannelFamily, tuple[TargetMarginEntry, ...]], ...]
    thresholds: tuple[tuple[FormatKind, QualityMetric, tuple[ThresholdEntry, ...]], ...]


@dataclass(frozen=True)
class LineThreshold:
    metric: QualityMetric
    history: tuple[ThresholdEntry, ...]
    resolved: ResolvedSetting | None


@dataclass(frozen=True)
class LineValues:
    line: LineInfo
    target_margin: tuple[TargetMarginEntry, ...]
    target_margin_resolved: ResolvedSetting | None
    thresholds: tuple[LineThreshold, ...]


@dataclass(frozen=True)
class CampaignValues:
    """The values of a campaign and of each of its lines, every history latest first."""

    campaign_id: int
    target_margin: tuple[TargetMarginEntry, ...]
    thresholds: tuple[tuple[FormatKind, QualityMetric, tuple[ThresholdEntry, ...]], ...]
    measurement: tuple[MeasurementEntry, ...]
    lines: tuple[LineValues, ...]
