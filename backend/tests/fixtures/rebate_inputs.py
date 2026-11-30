"""Builders for the rebate engine's flight and result: the campaign's rebate exception has a default here, not in
the domain.

Left out, a flight's campaign has no rebate exception and a result was priced by the ladder. Production code never
relies on that: `price_flights` passes the exception of the flight's facts, and the engine sets it on every result.
"""

from datetime import date
from decimal import Decimal

from app.domain.value_objects.rebate import (
    BracketCharge,
    CounterKey,
    FlightRebate,
    LadderStep,
    RebateException,
    RebateFlight,
    ZeroReason,
)


def rebate_flight(
    *,
    flight_id: int,
    flight_start: date,
    flight_end: date,
    group_id: int,
    agency_id: int,
    channel: str,
    scope: str,
    revenue: Decimal,
    exception: RebateException | None = None,
) -> RebateFlight:
    return RebateFlight(
        flight_id=flight_id, flight_start=flight_start, flight_end=flight_end, group_id=group_id, agency_id=agency_id,
        channel=channel, scope=scope, revenue=revenue, exception=exception,
    )


def flight_rebate(
    *,
    flight_id: int,
    counter: CounterKey,
    step: LadderStep,
    agency_exception: bool,
    source_year: int | None,
    zero_reason: ZeroReason | None,
    schedule_id: int | None,
    effective_rate: Decimal,
    position_before: Decimal,
    position_after: Decimal,
    charges: tuple[BracketCharge, ...],
    rebate: Decimal,
    exception: RebateException | None = None,
) -> FlightRebate:
    return FlightRebate(
        flight_id=flight_id, counter=counter, step=step, agency_exception=agency_exception, source_year=source_year,
        zero_reason=zero_reason, schedule_id=schedule_id, effective_rate=effective_rate,
        position_before=position_before, position_after=position_after, charges=charges, rebate=rebate,
        exception=exception,
    )
