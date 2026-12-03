"""Builders for the quality evaluation: the defaults are here, not in the domain.

A line of `Directo` with 100,000 impressions, all of them measurable, a CTR of 0.50 and a viewability of 70.00, and the
three default thresholds of the migration. A test overrides what it is about.
"""

from collections.abc import Mapping
from decimal import Decimal

from app.domain.services.quality import QualityInputs
from app.domain.value_objects.alert_settings import FormatKind, QualityMetric, ResolvedSetting, SettingSource


def quality_inputs(
    channel_name: str = "Directo",
    threshold_kind: FormatKind = FormatKind.DISPLAY,
    impressions: int = 100_000,
    clicks: int = 500,
    measurable_impressions: int = 100_000,
    viewable_impressions: int = 70_000,
    video_completions: int = 0,
    inconsistent_measurement_days: int = 0,
) -> QualityInputs:
    return QualityInputs(
        channel_name=channel_name, threshold_kind=threshold_kind, impressions=impressions, clicks=clicks,
        measurable_impressions=measurable_impressions, viewable_impressions=viewable_impressions,
        video_completions=video_completions, inconsistent_measurement_days=inconsistent_measurement_days,
    )


def resolved(value: str, source: SettingSource = SettingSource.DEFAULT) -> ResolvedSetting:
    return ResolvedSetting(value=Decimal(value), source=source)


def thresholds(
    ctr: str | None = "0.40", viewability: str | None = "65.00", vtr: str | None = "75.00",
    source: SettingSource = SettingSource.DEFAULT,
) -> Mapping[QualityMetric, ResolvedSetting | None]:
    return {
        QualityMetric.CTR: None if ctr is None else resolved(ctr, source),
        QualityMetric.VIEWABILITY: None if viewability is None else resolved(viewability, source),
        QualityMetric.VTR: None if vtr is None else resolved(vtr, source),
    }
