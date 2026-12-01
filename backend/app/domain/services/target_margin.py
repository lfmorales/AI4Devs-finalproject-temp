"""The target check of a flight (finance/target-margin): its total margin, as the two-decimal `margin_pct` the screen
shows, against the target margin resolved for it, unless a rule says it is not evaluated."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from app.domain.value_objects.alert_settings import ResolvedSetting
from app.domain.value_objects.margin import FlightMargin, FlightStatus, margin_percentage

# Below this delivered volume, in the unit of the flight's delivery metric (OTS for DOOH), a flight is not evaluated.
MINIMUM_DELIVERED = Decimal(5000)
_ZERO = Decimal(0)
_HUNDREDTH = Decimal("0.01")


class TargetCheckStatus(StrEnum):
    """The outcome of the check, in the order its rules apply: the first that holds."""

    MEASUREMENT_CAMPAIGN = "measurement_campaign"
    NO_TARGET = "no_target"
    NO_REVENUE = "no_revenue"
    INSUFFICIENT_VOLUME = "insufficient_volume"
    BELOW_TARGET = "below_target"
    ON_TARGET = "on_target"


@dataclass(frozen=True)
class TargetCheck:
    """The check of one flight: its outcome, the target applied with its source (None when there is none) and whether
    it is provisional, as its margin is while the flight runs."""

    status: TargetCheckStatus
    target: ResolvedSetting | None
    provisional: bool


def check_target(margin: FlightMargin, target: ResolvedSetting | None, measurement_campaign: bool) -> TargetCheck:
    """Check a started flight's margin against its target. Changes nothing; raises `ValueError` for a flight that has
    not started, which has no revenue to check."""
    if margin.status is FlightStatus.NOT_STARTED or margin.revenue is None or margin.delivered is None:
        raise ValueError("a flight that has not started has no margin to check against a target")
    return TargetCheck(
        status=_status(margin, target, measurement_campaign), target=target, provisional=margin.provisional
    )


def _status(margin: FlightMargin, target: ResolvedSetting | None, measurement_campaign: bool) -> TargetCheckStatus:
    assert margin.revenue is not None and margin.delivered is not None
    if measurement_campaign:
        return TargetCheckStatus.MEASUREMENT_CAMPAIGN
    if target is None:
        return TargetCheckStatus.NO_TARGET
    # Zero or below: a margin over a negative revenue would read as a positive percentage.
    if margin.revenue <= _ZERO:
        return TargetCheckStatus.NO_REVENUE
    if margin.delivered < MINIMUM_DELIVERED:
        return TargetCheckStatus.INSUFFICIENT_VOLUME
    margin_pct = margin.margin_pct
    assert margin_pct is not None
    # The shown percentage, not the exact ratio: a flight shown at 40.00 is never below a 40.00 target.
    if margin_pct < target.value:
        return TargetCheckStatus.BELOW_TARGET
    return TargetCheckStatus.ON_TARGET


class LevelTargetCheck(StrEnum):
    """The check of a line, a campaign or the totals against the target of their evaluated flights."""

    BELOW_TARGET = "below_target"
    ON_TARGET = "on_target"
    NOT_EVALUATED = "not_evaluated"


# The flights whose margin is compared with their target; every other check, and a flight that has not started, weighs
# nothing.
EVALUATED_STATUSES = frozenset({TargetCheckStatus.BELOW_TARGET, TargetCheckStatus.ON_TARGET})


@dataclass(frozen=True)
class TargetTotals:
    """The exact sums of a level's evaluated flights: their revenue × target, their revenue and their margin, how many
    are below their target and evaluated, and whether any evaluated flight's check is provisional."""

    weighted_target_sum: Decimal
    evaluated_revenue: Decimal
    evaluated_margin: Decimal
    below_target_count: int
    target_evaluated_count: int
    target_check_provisional: bool

    @property
    def target_margin_pct(self) -> Decimal | None:
        """The target weighted by revenue, two decimals, half up; None when nothing is evaluated."""
        if self.target_evaluated_count == 0:
            return None
        return (self.weighted_target_sum / self.evaluated_revenue).quantize(_HUNDREDTH, rounding=ROUND_HALF_UP)

    @property
    def evaluated_margin_pct(self) -> Decimal | None:
        """The margin of the evaluated flights over their revenue, two decimals, half up; None when nothing is."""
        if self.target_evaluated_count == 0:
            return None
        return margin_percentage(self.evaluated_margin, self.evaluated_revenue)

    @property
    def target_check(self) -> LevelTargetCheck:
        """Below when the shown evaluated margin is below the shown weighted target, as a flight is compared."""
        target, margin = self.target_margin_pct, self.evaluated_margin_pct
        if target is None or margin is None:
            return LevelTargetCheck.NOT_EVALUATED
        return LevelTargetCheck.BELOW_TARGET if margin < target else LevelTargetCheck.ON_TARGET
