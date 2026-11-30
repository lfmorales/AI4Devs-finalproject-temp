"""Counters: one per (group, agency or none, channel, year); only closed flights advance them."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.domain.services.flight_margin import calculate_flight_margin, round_amount
from app.domain.services.rebate_engine import calculate_rebates
from app.domain.value_objects.rebate import (
    Bracket,
    CounterKey,
    FlightRebate,
    LadderStep,
    RebateException,
    RebateExceptionMode,
    RebateFlight,
    RebateSchedule,
)
from tests.domain.test_rebate_engine import AS_OF, GROUP, TWO_BRACKETS, group_schedule, month_flight
from tests.domain.test_rebate_ladder import AGENCY
from tests.fixtures.rebate_inputs import rebate_flight
from tests.fixtures.flight_inputs import flight_economics

FLAT_30 = (Bracket(Decimal(0), None, Decimal("0.30")),)


def agency_schedule(agency_id: int = AGENCY, channel: str | None = None, schedule_id: int = 2) -> RebateSchedule:
    return RebateSchedule(
        schedule_id=schedule_id, group_id=GROUP, agency_id=agency_id, channel=channel, scope=None,
        valid_from=date(2026, 1, 1), valid_to=None, brackets=FLAT_30,
    )


def by_id(results):
    return {result.flight_id: result for result in results}


def test_each_channel_runs_its_own_counter():
    flights = [
        month_flight(1, 3, "150000", channel="Directo"),
        month_flight(2, 4, "50000", channel="DOOH"),
        month_flight(3, 5, "10000", channel="Directo"),
    ]

    results = by_id(calculate_rebates([group_schedule()], flights, AS_OF))

    assert results[2].position_before == Decimal(0)
    assert results[2].effective_rate == Decimal("0.15")
    assert results[3].position_before == Decimal(150_000)
    assert results[3].effective_rate == Decimal("0.20")


def test_one_channels_volume_never_advances_anothers_bracket():
    flights = [month_flight(1, 3, "500000", channel="Directo"), month_flight(2, 4, "10000", channel="Deal")]

    results = by_id(calculate_rebates([group_schedule()], flights, AS_OF))

    assert results[2].counter == CounterKey(GROUP, None, "Deal", 2026)
    assert results[2].effective_rate == Decimal("0.15")


def test_one_group_can_sit_in_different_brackets_at_once():
    flights = [month_flight(1, 3, "150000", channel="Directo"), month_flight(2, 4, "30000", channel="CTV")]

    results = by_id(calculate_rebates([group_schedule()], flights, AS_OF))

    assert results[1].rebate == Decimal(100_000) * Decimal("0.15") + Decimal(50_000) * Decimal("0.20")
    assert results[2].effective_rate == Decimal("0.15")
    assert results[1].position_after == Decimal(150_000)
    assert results[2].position_after == Decimal(30_000)


def test_two_groups_never_share_a_counter():
    other_group = RebateSchedule(
        schedule_id=9, group_id=GROUP + 1, agency_id=None, channel=None, scope=None,
        valid_from=date(2026, 1, 1), valid_to=None, brackets=TWO_BRACKETS,
    )
    flights = [month_flight(1, 3, "90000"), replace(month_flight(2, 4, "30000"), group_id=GROUP + 1)]

    results = by_id(calculate_rebates([group_schedule(), other_group], flights, AS_OF))

    assert results[2].position_before == Decimal(0)
    assert results[2].counter.group_id == GROUP + 1


def test_an_agency_exception_accrues_on_the_agencys_own_counter():
    sibling = replace(month_flight(2, 4, "30000"), agency_id=AGENCY + 1)
    flights = [month_flight(1, 3, "90000"), sibling]

    results = by_id(calculate_rebates([group_schedule(), agency_schedule()], flights, AS_OF))

    assert results[1].counter == CounterKey(GROUP, AGENCY, "Directo", 2026)
    assert results[1].agency_exception is True
    assert results[1].rebate == Decimal(27_000)
    assert results[2].counter == CounterKey(GROUP, None, "Directo", 2026)
    assert results[2].position_before == Decimal(0)


def test_an_exception_without_a_channel_has_one_counter_per_channel():
    flights = [month_flight(1, 3, "90000", channel="Directo"), month_flight(2, 4, "50000", channel="Deal")]

    results = by_id(calculate_rebates([group_schedule(), agency_schedule()], flights, AS_OF))

    assert results[1].counter == CounterKey(GROUP, AGENCY, "Directo", 2026)
    assert results[2].counter == CounterKey(GROUP, AGENCY, "Deal", 2026)
    assert results[2].position_before == Decimal(0)
    assert results[1].step is results[2].step is LadderStep.AGENCY


def test_an_exception_for_one_channel_leaves_the_agencys_other_channel_on_the_group_counter():
    flights = [month_flight(1, 3, "90000", channel="Directo"), month_flight(2, 4, "50000", channel="Deal")]

    results = by_id(calculate_rebates([group_schedule(), agency_schedule(channel="Directo")], flights, AS_OF))

    assert results[1].counter.agency_id == AGENCY
    assert results[2].counter == CounterKey(GROUP, None, "Deal", 2026)
    assert results[2].agency_exception is False


def test_two_excepted_agencies_do_not_share_a_counter():
    flights = [month_flight(1, 3, "90000"), replace(month_flight(2, 4, "40000"), agency_id=AGENCY + 1)]
    schedules = [agency_schedule(AGENCY, schedule_id=2), agency_schedule(AGENCY + 1, schedule_id=3)]

    results = by_id(calculate_rebates(schedules, flights, AS_OF))

    assert results[2].counter == CounterKey(GROUP, AGENCY + 1, "Directo", 2026)
    assert results[2].position_before == Decimal(0)


JUNE_AS_OF = date(2026, 6, 10)


def june_flights() -> list[RebateFlight]:
    running = month_flight(3, 6, "30000")  # 1 to 28 June, still running on the 10th
    closed_later_start = replace(month_flight(4, 6, "5000", day=5), flight_end=date(2026, 6, 9))
    return [month_flight(1, 4, "50000"), month_flight(2, 5, "40000"), running, closed_later_start]


def test_a_running_flight_does_not_advance_the_counter():
    results = by_id(calculate_rebates([group_schedule()], june_flights(), JUNE_AS_OF))

    closed_after_it = results[4]
    assert closed_after_it.position_before == Decimal(90_000)  # 50,000 + 40,000, not the running 30,000
    assert results[3].position_after == results[3].position_before


def test_a_running_flight_starts_from_the_position_after_every_closed_flight():
    results = by_id(calculate_rebates([group_schedule()], june_flights(), JUNE_AS_OF))

    # Closed: 50,000 + 40,000 + 5,000 (the 5 to 9 June flight). The running flight reads 95,000.
    assert results[3].position_before == Decimal(95_000)
    assert results[3].rebate == Decimal("5000") * Decimal("0.15") + Decimal("25000") * Decimal("0.20")


def test_a_running_flights_rebate_is_computed_on_its_full_revenue():
    (result,) = calculate_rebates([group_schedule()], [month_flight(1, 6, "30000")], JUNE_AS_OF)

    assert [charge.amount for charge in result.charges] == [Decimal(30_000)]
    assert result.rebate == Decimal(4_500)


# Inverted by committed-billing-and-review: the engine charged a running flight its full contracted revenue and the
# margin pro-rated that rebate by elapsed days; a running committed flight is now charged on its billing to date, from
# the closed position, and the margin takes that rebate as it is.
def test_a_running_flight_is_charged_on_its_billing_to_date_and_its_rebate_is_not_pro_rated():
    # 6,000,000 contracted at 5.00 EUR over 30 days; 2,400,000 delivered by the 10th bill 12,000 EUR.
    september = rebate_flight(
        flight_id=2, flight_start=date(2026, 9, 1), flight_end=date(2026, 9, 30),
        group_id=GROUP, agency_id=AGENCY, channel="Directo", scope="national", revenue=Decimal(12_000),
    )
    closed_august = replace(month_flight(1, 8, "90000"), flight_end=date(2026, 8, 31))
    as_of = date(2026, 9, 10)

    results = by_id(calculate_rebates([group_schedule()], [closed_august, september], as_of))
    rebate = results[2].rebate
    margin = calculate_flight_margin(
        flight_economics(
            flight_start=date(2026, 9, 1), flight_end=date(2026, 9, 30),
            contracted_impressions=6_000_000, sale_cpm=Decimal("5.00"),
            delivered_impressions=2_400_000, media_cost=Decimal(0), rebate_amount=rebate, platform_rate=Decimal("1.00"),
        ),
        as_of,
    )

    # From 90,000: 10,000 at 15 % and 2,000 at 20 %; the counter does not move.
    assert rebate == Decimal(1_900)
    assert results[2].position_after == results[2].position_before == Decimal(90_000)
    assert margin.revenue == Decimal("12000.00")
    assert margin.rebate == round_amount(rebate) == Decimal("1900.00")


def test_a_flight_that_has_not_started_is_not_in_the_results():
    future = month_flight(2, 9, "1000")

    results = calculate_rebates([group_schedule()], [month_flight(1, 3, "1000"), future], date(2026, 6, 1))

    assert [result.flight_id for result in results] == [1]


def test_a_flight_starting_on_the_first_of_january_belongs_to_the_new_year():
    december = rebate_flight(
        flight_id=1, flight_start=date(2026, 12, 1), flight_end=date(2026, 12, 31),
        group_id=GROUP, agency_id=AGENCY, channel="Directo", scope="national", revenue=Decimal(500_000),
    )
    january = rebate_flight(
        flight_id=2, flight_start=date(2027, 1, 1), flight_end=date(2027, 1, 31),
        group_id=GROUP, agency_id=AGENCY, channel="Directo", scope="national", revenue=Decimal(10_000),
    )
    open_ended = RebateSchedule(1, GROUP, None, None, None, date(2026, 1, 1), None, TWO_BRACKETS)

    results = by_id(calculate_rebates([open_ended], [december, january], date(2027, 2, 1)))

    assert results[1].counter.year == 2026
    assert results[2].counter.year == 2027
    assert results[2].position_before == Decimal(0)
    assert results[2].effective_rate == Decimal("0.15")


def test_a_flight_on_the_last_day_of_the_year_belongs_to_the_old_year():
    last_day = rebate_flight(
        flight_id=1, flight_start=date(2026, 12, 31), flight_end=date(2026, 12, 31),
        group_id=GROUP, agency_id=AGENCY, channel="Directo", scope="national", revenue=Decimal(10),
    )

    (result,) = calculate_rebates([group_schedule()], [last_day], date(2027, 1, 5))

    assert result.counter.year == 2026


def test_a_flight_without_a_schedule_still_advances_its_groups_counter():
    # No schedule is in force in March; one starts on 1 April. Both flights are in the same group counter.
    starts_in_april = RebateSchedule(1, GROUP, None, None, None, date(2026, 4, 1), None, TWO_BRACKETS)
    without_schedule = month_flight(1, 3, "90000")
    with_schedule = month_flight(2, 4, "30000")

    first, second = calculate_rebates([starts_in_april], [without_schedule, with_schedule], AS_OF)

    assert first.step is LadderStep.EXPLICIT_ZERO
    assert first.rebate == Decimal(0)
    assert first.counter == second.counter == CounterKey(GROUP, None, "Directo", 2026)
    assert first.position_after == Decimal(90_000)
    assert second.position_before == Decimal(90_000)
    assert second.rebate == Decimal(5_500)  # 10,000 at 15 % and 20,000 at 20 %


# --- An exempted campaign stays on its counter and adds to it, or not (finance/rebate-exception) ---

TEN_THEN_FIFTEEN = (
    Bracket(Decimal(0), Decimal(100_000), Decimal("0.10")),
    Bracket(Decimal(100_000), None, Decimal("0.15")),
)
GROUP_COUNTER = CounterKey(GROUP, None, "Directo", 2026)


def _exempted(mode: RebateExceptionMode, counts: bool) -> RebateFlight:
    """A closed October flight billing 8,000.00 € of a campaign with an exception."""
    rate = Decimal("0.05") if mode is RebateExceptionMode.FIXED_RATE else None
    return replace(month_flight(1, 10, "8000.00"), exception=RebateException(mode, rate, counts))


def _other_campaign() -> RebateFlight:
    """A later closed flight of another campaign on the same counter, billing 2,000.00 €, without exception."""
    return month_flight(2, 11, "2000.00")


def _on_the_counter_at_95_000(
    *flights: RebateFlight, schedules: list[RebateSchedule] | None = None, counter: CounterKey = GROUP_COUNTER
) -> dict[int, FlightRebate]:
    group = RebateSchedule(1, GROUP, None, None, None, date(2026, 1, 1), None, TEN_THEN_FIFTEEN)
    results = calculate_rebates(schedules or [group], list(flights), AS_OF, {counter: Decimal(95_000)})
    return {result.flight_id: result for result in results}


def test_a_fixed_rate_that_counts_advances_the_counter_by_its_billing() -> None:
    results = _on_the_counter_at_95_000(_exempted(RebateExceptionMode.FIXED_RATE, True), _other_campaign())

    assert results[1].rebate == Decimal("400.00")
    assert (results[1].position_before, results[1].position_after) == (Decimal(95_000), Decimal(103_000))
    # The other campaign starts above 100,000 €: all of it at 15 %.
    assert results[2].position_before == Decimal(103_000)
    assert results[2].rebate == Decimal("300.0000")
    assert results[2].position_after == Decimal(105_000)


def test_a_fixed_rate_that_does_not_count_leaves_the_counter_where_it_was() -> None:
    results = _on_the_counter_at_95_000(_exempted(RebateExceptionMode.FIXED_RATE, False), _other_campaign())

    assert results[1].rebate == Decimal("400.00")
    assert results[1].position_before == results[1].position_after == Decimal(95_000)
    # The other campaign starts at 95,000 €: all of it at 10 %.
    assert results[2].position_before == Decimal(95_000)
    assert results[2].rebate == Decimal("200.0000")
    assert results[2].position_after == Decimal(97_000)


def test_no_rebate_that_counts_still_advances_the_counter() -> None:
    results = _on_the_counter_at_95_000(_exempted(RebateExceptionMode.NONE, True), _other_campaign())

    assert (results[1].rebate, results[1].position_after) == (Decimal(0), Decimal(103_000))
    assert results[2].rebate == Decimal("300.0000")


def test_no_rebate_that_does_not_count_leaves_the_counter_where_it_was() -> None:
    results = _on_the_counter_at_95_000(_exempted(RebateExceptionMode.NONE, False), _other_campaign())

    assert (results[1].rebate, results[1].position_after) == (Decimal(0), Decimal(95_000))
    assert results[2].rebate == Decimal("200.0000")


def test_an_exempted_flight_of_an_agency_with_its_own_schedule_counts_on_the_agency_counter() -> None:
    agency_counter = CounterKey(GROUP, AGENCY, "Directo", 2026)
    schedules = [
        RebateSchedule(1, GROUP, None, None, None, date(2026, 1, 1), None, FLAT_30),
        RebateSchedule(2, GROUP, AGENCY, "Directo", "national", date(2026, 1, 1), None, TEN_THEN_FIFTEEN),
    ]
    # A flight of another agency of the group, on the group counter, which the exempted flight never touches.
    other_agency = replace(month_flight(3, 12, "1000.00"), agency_id=AGENCY + 1)

    counting = _on_the_counter_at_95_000(
        _exempted(RebateExceptionMode.FIXED_RATE, True), _other_campaign(), other_agency,
        schedules=schedules, counter=agency_counter,
    )
    not_counting = _on_the_counter_at_95_000(
        _exempted(RebateExceptionMode.FIXED_RATE, False), _other_campaign(), other_agency,
        schedules=schedules, counter=agency_counter,
    )

    assert counting[1].counter == not_counting[1].counter == agency_counter
    assert counting[1].agency_exception is True
    assert (counting[1].step, counting[1].rebate) == (LadderStep.CAMPAIGN_EXCEPTION, Decimal("400.00"))
    assert (counting[1].position_after, counting[2].rebate) == (Decimal(103_000), Decimal("300.0000"))
    assert (not_counting[1].position_after, not_counting[2].rebate) == (Decimal(95_000), Decimal("200.0000"))
    for results in (counting, not_counting):
        assert results[3].counter == GROUP_COUNTER
        assert (results[3].position_before, results[3].rebate) == (Decimal(0), Decimal("300.00"))


def test_the_order_of_the_input_does_not_change_an_exempted_counter() -> None:
    flights = [_exempted(RebateExceptionMode.FIXED_RATE, False), _other_campaign()]

    assert _on_the_counter_at_95_000(*flights) == _on_the_counter_at_95_000(*flights[::-1])
