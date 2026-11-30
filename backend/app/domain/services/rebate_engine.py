from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from app.domain.exceptions import RebateRuleError
from app.domain.services.rebate_brackets import apply_brackets
from app.domain.services.rebate_ladder import resolve_rebate_schedule
from app.domain.value_objects.rebate import (
    CounterKey,
    FlightRebate,
    LadderStep,
    RebateException,
    RebateFlight,
    RebateSchedule,
    ResolvedRebate,
)


def _order(flight: RebateFlight) -> tuple[date, int]:
    return flight.flight_start, flight.flight_id


def _counter_key(flight: RebateFlight, resolved: ResolvedRebate) -> CounterKey:
    """The agency slot is set only when an agency exception priced the flight; the year is the year of its start."""
    agency_id = flight.agency_id if resolved.agency_exception else None
    return CounterKey(flight.group_id, agency_id, flight.channel, flight.flight_start.year)


def _price(
    flight: RebateFlight, resolved: ResolvedRebate, counter: CounterKey, position_before: Decimal, advances: bool
) -> FlightRebate:
    if flight.exception is not None:
        return _price_exception(flight, flight.exception, resolved, counter, position_before, advances)
    brackets = resolved.schedule.brackets if resolved.schedule is not None else ()
    breakdown = apply_brackets(brackets, position_before, flight.revenue) if brackets else None
    return FlightRebate(
        flight_id=flight.flight_id,
        counter=counter,
        step=resolved.step,
        agency_exception=resolved.agency_exception,
        source_year=resolved.source_year,
        zero_reason=resolved.zero_reason,
        schedule_id=resolved.schedule.schedule_id if resolved.schedule is not None else None,
        effective_rate=breakdown.effective_rate if breakdown is not None else Decimal(0),
        position_before=position_before,
        position_after=position_before + flight.revenue if advances else position_before,
        charges=breakdown.charges if breakdown is not None else (),
        rebate=breakdown.rebate if breakdown is not None else Decimal(0),
        exception=None,
    )


def _price_exception(
    flight: RebateFlight,
    exception: RebateException,
    resolved: ResolvedRebate,
    counter: CounterKey,
    position_before: Decimal,
    advances: bool,
) -> FlightRebate:
    """A flight of a campaign with a rebate exception: no bracket is charged, the rebate is its revenue times the
    exception's rate (zero with `none`), at step 0. It stays on the counter the ladder gives it, and a closed flight
    advances it only when the exception counts."""
    counts = advances and exception.counts_towards_counter
    return FlightRebate(
        flight_id=flight.flight_id,
        counter=counter,
        step=LadderStep.CAMPAIGN_EXCEPTION,
        agency_exception=resolved.agency_exception,
        source_year=None,
        zero_reason=None,
        schedule_id=None,
        effective_rate=exception.effective_rate,
        position_before=position_before,
        position_after=position_before + flight.revenue if counts else position_before,
        charges=(),
        rebate=flight.revenue * exception.rate if exception.rate is not None else Decimal(0),
        exception=exception,
    )


def calculate_rebates(
    schedules: Sequence[RebateSchedule],
    flights: Sequence[RebateFlight],
    as_of: date,
    opening_positions: Mapping[CounterKey, Decimal] | None = None,
) -> tuple[FlightRebate, ...]:
    """Price every started flight against its annual counter and return the results in application order.

    A flight is closed when `flight_end <= as_of`, running when it started but has not ended, and a flight
    that has not started is left out. The closed flights of a counter are applied in order of `flight_start`,
    ties broken by flight id, so the result does not depend on the order of the input. A running flight reads
    the position after every closed flight of its counter, charges its revenue to date from there (the billing to
    date of a committed flight, the gross to date of a target one), and does not advance the counter; nothing is
    pro-rated.

    A flight of a campaign with a rebate exception is still resolved by the ladder, only to find its counter, and is
    priced by the exception at step 0; a closed one advances the counter only when the exception counts.

    `opening_positions` is where a counter already stands, for a closing that must not price frozen flights
    again; a counter absent from it opens at zero, and empty or None changes no result.
    """
    if len({flight.flight_id for flight in flights}) != len(flights):
        raise RebateRuleError("duplicate_flight_id", "a flight id appears twice")

    started = sorted((flight for flight in flights if flight.flight_start <= as_of), key=_order)
    resolutions = {flight.flight_id: resolve_rebate_schedule(schedules, flight) for flight in started}
    counters = {flight.flight_id: _counter_key(flight, resolutions[flight.flight_id]) for flight in started}

    positions: dict[CounterKey, Decimal] = dict(opening_positions or {})
    results: dict[int, FlightRebate] = {}
    for flight in (f for f in started if f.flight_end <= as_of):
        counter = counters[flight.flight_id]
        before = positions.get(counter, Decimal(0))
        results[flight.flight_id] = _price(flight, resolutions[flight.flight_id], counter, before, advances=True)
        # An exempted flight that does not count leaves the counter where it was.
        positions[counter] = results[flight.flight_id].position_after
    for flight in (f for f in started if f.flight_end > as_of):
        counter = counters[flight.flight_id]
        before = positions.get(counter, Decimal(0))
        results[flight.flight_id] = _price(flight, resolutions[flight.flight_id], counter, before, advances=False)
    return tuple(results[flight.flight_id] for flight in started)
