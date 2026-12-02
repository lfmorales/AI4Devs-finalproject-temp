from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.domain.services.target_margin import TargetCheck, TargetTotals
from app.domain.value_objects.alert_settings import ResolvedSetting
from app.domain.value_objects.closed_flight import ClosedDeliveryCheck, ClosedFlightSnapshot
from app.domain.value_objects.margin import FlightMargin, MarginTotals
from app.domain.value_objects.rebate import RebateException


class FlightState(StrEnum):
    """Where a flight stands: frozen, ended but not yet frozen, or still running. A flight not started has none."""

    CLOSED = "closed"
    PENDING_CLOSE = "pending_close"
    RUNNING = "running"


@dataclass(frozen=True)
class FrozenRates:
    """What closing froze for a flight: its rates and its snapshot. A closed flight is read from these and never
    priced again."""

    rebate_amount: Decimal
    platform_rate: Decimal
    effective_rate: Decimal
    ladder_step: int
    agency_exception: bool
    zero_reason: str | None
    source_year: int | None
    position_before: Decimal
    position_after: Decimal
    # Only a target flight's: the revenue its DSP reported and the gross its rebate was priced on, as of closing.
    revenue_amount: Decimal | None
    rebate_base_amount: Decimal | None
    # The extra rate and the rebate exception in force when it was closed: zero and none for a flight closed before
    # desk-costs.
    extra_rate: Decimal
    rebate_exception: RebateException | None
    # The target margin with its source and the measurement flag as of closing (desk-alerts): no target and false for a
    # flight closed before desk-alerts. A closed flight's target check is read from them, never from the values in force.
    target: ResolvedSetting | None
    measurement_campaign: bool
    # Every figure the flight's closing computed, and the delivery it computed them on.
    snapshot: ClosedFlightSnapshot


@dataclass(frozen=True)
class AppliedRates:
    """The rates a flight's figures were computed with, whether frozen or in force: with the campaign's extra rate and
    the rebate exception that priced it at step 0, if any (desk-costs)."""

    platform_rate: Decimal
    effective_rebate_rate: Decimal
    rebate_step: int
    agency_exception: bool
    zero_reason: str | None
    source_year: int | None
    extra_rate: Decimal
    rebate_exception: RebateException | None


@dataclass(frozen=True)
class FlightReport:
    flight_id: int
    period_year: int
    period_month: int
    flight_start: date
    flight_end: date
    state: FlightState
    margin: FlightMargin
    rates: AppliedRates
    # The target margin the flight is checked against (None when no level gives one) and its check: a closed flight's
    # are the ones frozen with it, an unfrozen flight's the ones in force (desk-alerts).
    target: ResolvedSetting | None
    target_check: TargetCheck
    # A closed flight compared with the delivery stored now: informative, no figure adds it. None until closed.
    delivery_change: ClosedDeliveryCheck | None = None


@dataclass(frozen=True)
class LineReport:
    campaign_line_id: int
    line_number: int
    channel: str
    scope: str
    flights: tuple[FlightReport, ...]
    totals: MarginTotals
    target_totals: TargetTotals


@dataclass(frozen=True)
class CampaignReport:
    campaign_id: int
    name: str
    status: str
    agency_id: int
    lines: tuple[LineReport, ...]
    totals: MarginTotals
    target_totals: TargetTotals
    # Whether the campaign is a measurement campaign as in force now; each closed flight keeps its frozen flag.
    measurement_campaign: bool


@dataclass(frozen=True)
class MarginReport:
    as_of: date
    campaigns: tuple[CampaignReport, ...]
    totals: MarginTotals
    target_totals: TargetTotals
