"""The families, the kinds, the metrics and the values the control desk's warnings are computed from
(campaign/alert-settings).

This module names the channels of the catalogue, because a channel's family is derived from its name; the margin
model itself never does. Percentages are `Decimal` in percentage points, the unit of `margin_pct`.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType


class ChannelFamily(StrEnum):
    """The group of channels that shares a default target margin."""

    DISPLAY = "display"
    DOOH = "dooh"
    CTV = "ctv"


class FormatKind(StrEnum):
    """The kind of a format, which decides the quality thresholds its lines take."""

    DISPLAY = "display"
    VIDEO = "video"


class QualityMetric(StrEnum):
    CTR = "ctr"
    VIEWABILITY = "viewability"
    VTR = "vtr"


class SettingSource(StrEnum):
    """The level that supplied a resolved value."""

    LINE = "line"
    CAMPAIGN = "campaign"
    DEFAULT = "default"


# The families of the four channels of the catalogue. Any other name, such as a DEMO channel, has none.
CHANNEL_FAMILIES: Mapping[str, ChannelFamily] = MappingProxyType(
    {
        "Directo": ChannelFamily.DISPLAY,
        "Deal": ChannelFamily.DISPLAY,
        "DOOH": ChannelFamily.DOOH,
        "CTV": ChannelFamily.CTV,
    }
)
_CTV = "CTV"


@dataclass(frozen=True)
class SettingValue:
    """The row in force of one key. A `value` of None is «Volver al valor heredado»."""

    value: Decimal | None
    setting_id: int


@dataclass(frozen=True)
class ResolvedSetting:
    """A value in percentage points, and the level that supplied it."""

    value: Decimal
    source: SettingSource


@dataclass(frozen=True)
class AlertSettings:
    """The rows in force of the three settings tables, read once."""

    target_margins_by_line: Mapping[int, SettingValue]
    target_margins_by_campaign: Mapping[int, SettingValue]
    target_margins_by_family: Mapping[ChannelFamily, Decimal]
    thresholds_by_line: Mapping[tuple[int, QualityMetric], SettingValue]
    thresholds_by_campaign: Mapping[tuple[int, FormatKind, QualityMetric], SettingValue]
    thresholds_by_kind: Mapping[tuple[FormatKind, QualityMetric], Decimal]
    measurement_by_campaign: Mapping[int, bool]

    def default_target_margin(self, channel_name: str) -> Decimal | None:
        """The default target margin of the channel's family; None for a channel with no family."""
        family = channel_family(channel_name)
        return None if family is None else self.target_margins_by_family.get(family)

    def default_threshold(self, kind: FormatKind, metric: QualityMetric) -> Decimal | None:
        """The default threshold of a kind and metric; None when none is stored, as the display VTR."""
        return self.thresholds_by_kind.get((kind, metric))


def channel_family(channel_name: str) -> ChannelFamily | None:
    """The family of a channel by its exact name, or None."""
    return CHANNEL_FAMILIES.get(channel_name)


def threshold_kind(channel_name: str, format_kind: FormatKind) -> FormatKind:
    """The kind whose thresholds a line takes: video on a CTV line, whatever its format, else its format's kind."""
    return FormatKind.VIDEO if channel_name == _CTV else format_kind


# The kind and metric pairs a threshold exists for: the display kind has no VTR.
THRESHOLD_KEYS: tuple[tuple[FormatKind, QualityMetric], ...] = (
    (FormatKind.DISPLAY, QualityMetric.CTR),
    (FormatKind.DISPLAY, QualityMetric.VIEWABILITY),
    (FormatKind.VIDEO, QualityMetric.CTR),
    (FormatKind.VIDEO, QualityMetric.VIEWABILITY),
    (FormatKind.VIDEO, QualityMetric.VTR),
)


def applicable_metrics(channel_name: str, kind: FormatKind) -> tuple[QualityMetric, ...]:
    """The metrics checked on a line of this channel whose thresholds are of `kind` (`threshold_kind`): CTR and
    viewability for the display family, plus the VTR on the video kind; the VTR alone for CTV; none for DOOH and for a
    channel with no family."""
    family = channel_family(channel_name)
    if family is ChannelFamily.DISPLAY:
        base = (QualityMetric.CTR, QualityMetric.VIEWABILITY)
        return (*base, QualityMetric.VTR) if kind is FormatKind.VIDEO else base
    if family is ChannelFamily.CTV:
        return (QualityMetric.VTR,)
    return ()
