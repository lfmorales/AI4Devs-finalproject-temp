"""The quality evaluation of a running flight (campaign/quality-alerts): CTR, viewability and VTR over the sums of its
line's delivery from the flight's start to D-1, each checked against the threshold resolved for it.

The function takes the sums already added up; which days they cover is the query's. Percentages are `Decimal` in
percentage points and the ratio is exact: the shown value is truncated to two decimals, never rounded."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Context, Decimal
from enum import StrEnum

from app.domain.value_objects.alert_settings import FormatKind, QualityMetric, ResolvedSetting, applicable_metrics

# Below this denominator (impressions for the CTR and the VTR, measurable impressions for the viewability) a ratio says
# nothing and is not evaluated.
MINIMUM_DENOMINATOR = 5000
_ONE_HUNDRED = Decimal(100)
_HUNDREDTH = Decimal("0.01")
# Its own context, so the thread's one can never change a truncation; counts have far fewer than 50 digits.
_CONTEXT = Context(prec=50, rounding=ROUND_FLOOR)


class QualityStatus(StrEnum):
    """The outcome of a check, in the order its rules apply: the first that holds."""

    NO_MEASUREMENT_DATA = "no_measurement_data"
    INSUFFICIENT_VOLUME = "insufficient_volume"
    BELOW_THRESHOLD = "below_threshold"
    MET = "met"


@dataclass(frozen=True)
class QualityInputs:
    """What a flight delivered from its start to D-1, added up over its line's days, and the channel it runs on.

    `threshold_kind` is the kind whose thresholds the line takes (`threshold_kind` of the alert settings).
    `inconsistent_measurement_days` counts the days with more viewable impressions than measurable ones, as an Equativ
    day stored before the measurable impressions were read has."""

    channel_name: str
    threshold_kind: FormatKind
    impressions: int
    clicks: int
    measurable_impressions: int
    viewable_impressions: int
    video_completions: int
    inconsistent_measurement_days: int


@dataclass(frozen=True)
class QualityCheck:
    """One metric of one flight: its status, its value (None when it is not evaluated), the denominator it was judged
    on and the threshold applied with the level that gave it."""

    metric: QualityMetric
    status: QualityStatus
    value_pct: Decimal | None
    denominator: int
    threshold: ResolvedSetting


def evaluate_quality(
    inputs: QualityInputs, thresholds: Mapping[QualityMetric, ResolvedSetting | None], measurement_campaign: bool
) -> tuple[QualityCheck, ...]:
    """The checks of a flight, one per metric that applies to its line and has a threshold, in the order CTR,
    viewability, VTR. A measurement campaign has none."""
    if measurement_campaign:
        return ()
    checks = []
    for metric in applicable_metrics(inputs.channel_name, inputs.threshold_kind):
        threshold = thresholds.get(metric)
        if threshold is not None:
            checks.append(_check(metric, inputs, threshold))
    return tuple(checks)


def _counts(metric: QualityMetric, inputs: QualityInputs) -> tuple[int, int]:
    """The numerator and the denominator of a metric."""
    if metric is QualityMetric.CTR:
        return inputs.clicks, inputs.impressions
    if metric is QualityMetric.VIEWABILITY:
        return inputs.viewable_impressions, inputs.measurable_impressions
    return inputs.video_completions, inputs.impressions


def _check(metric: QualityMetric, inputs: QualityInputs, threshold: ResolvedSetting) -> QualityCheck:
    numerator, denominator = _counts(metric, inputs)
    # The measurable impressions of such a day are zero by omission, so this is not a low volume: it goes first.
    if metric is QualityMetric.VIEWABILITY and inputs.inconsistent_measurement_days > 0:
        return QualityCheck(metric, QualityStatus.NO_MEASUREMENT_DATA, None, denominator, threshold)
    if denominator < MINIMUM_DENOMINATOR:
        return QualityCheck(metric, QualityStatus.INSUFFICIENT_VOLUME, None, denominator, threshold)
    ratio = _CONTEXT.divide(Decimal(numerator) * _ONE_HUNDRED, Decimal(denominator))
    value = ratio.quantize(_HUNDREDTH, rounding=ROUND_FLOOR, context=_CONTEXT)
    # The shown value against a threshold of two decimals: the same as the exact ratio against it.
    status = QualityStatus.BELOW_THRESHOLD if value < threshold.value else QualityStatus.MET
    return QualityCheck(metric, status, value, denominator, threshold)
