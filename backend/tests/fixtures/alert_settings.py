"""Builders for the alert settings: the defaults are here, not in the domain.

`INITIAL_ALERT_SETTINGS` holds the eight defaults the migration inserts (campaign/alert-settings) and no campaign or
line value; the tests that price flights without caring about their target pass it. Production code never relies on
it: it always reads the settings stored.
"""

from collections.abc import Mapping
from decimal import Decimal

from app.domain.value_objects.alert_settings import (
    AlertSettings,
    ChannelFamily,
    FormatKind,
    QualityMetric,
    ResolvedSetting,
    SettingSource,
    SettingValue,
)

INITIAL_TARGET_MARGINS: Mapping[ChannelFamily, Decimal] = {
    ChannelFamily.DISPLAY: Decimal("40.00"),
    ChannelFamily.DOOH: Decimal("25.00"),
    ChannelFamily.CTV: Decimal("25.00"),
}
INITIAL_THRESHOLDS: Mapping[tuple[FormatKind, QualityMetric], Decimal] = {
    (FormatKind.DISPLAY, QualityMetric.CTR): Decimal("0.40"),
    (FormatKind.DISPLAY, QualityMetric.VIEWABILITY): Decimal("65.00"),
    (FormatKind.VIDEO, QualityMetric.CTR): Decimal("0.10"),
    (FormatKind.VIDEO, QualityMetric.VIEWABILITY): Decimal("65.00"),
    (FormatKind.VIDEO, QualityMetric.VTR): Decimal("75.00"),
}


def alert_settings(
    *,
    target_margins_by_line: Mapping[int, SettingValue] | None = None,
    target_margins_by_campaign: Mapping[int, SettingValue] | None = None,
    target_margins_by_family: Mapping[ChannelFamily, Decimal] | None = None,
    thresholds_by_line: Mapping[tuple[int, QualityMetric], SettingValue] | None = None,
    thresholds_by_campaign: Mapping[tuple[int, FormatKind, QualityMetric], SettingValue] | None = None,
    thresholds_by_kind: Mapping[tuple[FormatKind, QualityMetric], Decimal] | None = None,
    measurement_by_campaign: Mapping[int, bool] | None = None,
) -> AlertSettings:
    """The settings given, the initial defaults for the defaults left out, and nothing for the rest."""
    return AlertSettings(
        target_margins_by_line=target_margins_by_line or {},
        target_margins_by_campaign=target_margins_by_campaign or {},
        target_margins_by_family=INITIAL_TARGET_MARGINS if target_margins_by_family is None else target_margins_by_family,
        thresholds_by_line=thresholds_by_line or {},
        thresholds_by_campaign=thresholds_by_campaign or {},
        thresholds_by_kind=INITIAL_THRESHOLDS if thresholds_by_kind is None else thresholds_by_kind,
        measurement_by_campaign=measurement_by_campaign or {},
    )


INITIAL_ALERT_SETTINGS = alert_settings()

# The target a flight of `Directo` or `Deal` resolves from the initial settings: the display default.
INITIAL_DISPLAY_TARGET = ResolvedSetting(value=INITIAL_TARGET_MARGINS[ChannelFamily.DISPLAY], source=SettingSource.DEFAULT)
