"""One domain function prices flights for the closing and for the reads: rebate, platform rate and margin."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.domain.services.priced_flights import price_flights
from app.domain.value_objects.alert_settings import ResolvedSetting, SettingSource, SettingValue
from app.domain.value_objects.margin import FlightStatus
from app.domain.value_objects.platform_rate import PlatformRateLevel
from app.domain.value_objects.priced_flight import FlightFacts, PlatformRates, PricedFlight
from app.domain.value_objects.rebate import (
    Bracket,
    CounterKey,
    LadderStep,
    RebateException,
    RebateExceptionMode,
    RebateSchedule,
)
from app.domain.value_objects.volume_commitment import VolumeCommitment
from tests.fixtures.alert_settings import INITIAL_ALERT_SETTINGS, alert_settings
from tests.fixtures.flight_inputs import flight_facts

GROUP = 10
AGENCY = 20
SYSTEM_RATE = Decimal("1.00")
FLAT_25 = (Bracket(Decimal(0), None, Decimal("0.25")),)
TWO_BRACKETS = (
    Bracket(Decimal(0), Decimal(100_000), Decimal("0.15")),
    Bracket(Decimal(100_000), None, Decimal("0.20")),
)


def schedule(brackets: tuple[Bracket, ...] = FLAT_25) -> RebateSchedule:
    return RebateSchedule(1, GROUP, None, "Directo", "national", date(2026, 1, 1), None, brackets)


def facts(
    flight_id: int = 1,
    flight_start: date = date(2026, 8, 1),
    flight_end: date = date(2026, 8, 31),
    contracted_impressions: int = 726_202,
    sale_cpm: str = "5.00",
    delivered_impressions: int = 700_000,
    media_cost: str = "1200.00",
    line_id: int = 100,
    agency_id: int = AGENCY,
    campaign_type_id: int = 7,
) -> FlightFacts:
    return flight_facts(
        flight_id=flight_id, campaign_line_id=line_id, campaign_id=1, flight_start=flight_start, flight_end=flight_end,
        group_id=GROUP, agency_id=agency_id, campaign_type_id=campaign_type_id, channel="Directo", channel_id=3,
        scope="national", contracted_impressions=contracted_impressions, sale_cpm=Decimal(sale_cpm),
        delivered_impressions=delivered_impressions, media_cost=Decimal(media_cost),
    )


AS_OF = date(2026, 9, 5)


def test_a_closed_flight_is_priced_end_to_end_with_the_specs_example():
    # The worked example of docs/product-description.md §5.8: 700,000 delivered of 726,202 bill 3,500.00 € and the
    # rebate is 25 % of that billing (committed-billing-and-review), no longer of the 3,631.01 € contracted.
    (priced,) = price_flights([schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [facts()], AS_OF)

    assert priced.margin.status is FlightStatus.CLOSED
    assert priced.margin.contracted_revenue == Decimal("3631.01")
    assert priced.margin.revenue == Decimal("3500.00")
    assert priced.margin.media_cost == Decimal("1200.00")
    assert priced.margin.rebate == Decimal("875.00")
    assert priced.margin.platform_cost == Decimal("700.00")
    assert priced.margin.margin == Decimal("725.00")
    assert priced.rebate.rebate == Decimal("875.0000")
    assert priced.rebate.step is LadderStep.GROUP_CHANNEL_SCOPE
    assert priced.platform.rate == Decimal("1.00")
    assert priced.platform.level is PlatformRateLevel.SYSTEM


def test_the_counter_is_fed_with_the_rounded_billing_of_the_flight():
    (priced,) = price_flights([schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [facts()], AS_OF)

    assert priced.rebate.position_after == Decimal("3500.00")


def test_platform_rate_resolves_line_then_agency_then_campaign_type_then_system():
    rates = PlatformRates(
        system=Decimal("1.00"),
        by_campaign_type={7: Decimal("1.50")},
        by_agency={AGENCY: Decimal("1.20")},
        by_line={100: Decimal("0.80")},
    )

    by_line = price_flights([schedule()], rates, INITIAL_ALERT_SETTINGS, [facts(line_id=100)], AS_OF)[0].platform
    by_agency = price_flights([schedule()], rates, INITIAL_ALERT_SETTINGS, [facts(line_id=101)], AS_OF)[0].platform
    by_type = price_flights([schedule()], rates, INITIAL_ALERT_SETTINGS, [facts(line_id=101, agency_id=AGENCY + 1)], AS_OF)[0].platform
    by_system = price_flights([schedule()], rates, INITIAL_ALERT_SETTINGS, [facts(line_id=101, agency_id=AGENCY + 1, campaign_type_id=8)], AS_OF)[0].platform

    assert [(p.rate, p.level) for p in (by_line, by_agency, by_type, by_system)] == [
        (Decimal("0.80"), PlatformRateLevel.LINE),
        (Decimal("1.20"), PlatformRateLevel.AGENCY),
        (Decimal("1.50"), PlatformRateLevel.CAMPAIGN_TYPE),
        (Decimal("1.00"), PlatformRateLevel.SYSTEM),
    ]


def test_the_platform_cost_uses_the_resolved_rate():
    rates = PlatformRates(system=Decimal("1.00"), by_line={100: Decimal("2.00")})

    (priced,) = price_flights([schedule()], rates, INITIAL_ALERT_SETTINGS, [facts()], AS_OF)

    assert priced.margin.platform_cost == Decimal("1400.00")


def test_flights_of_a_counter_are_applied_in_order_whatever_the_input_order():
    # Each delivered its volume, so each bills its contracted sale.
    first = facts(flight_id=1, flight_start=date(2026, 7, 1), flight_end=date(2026, 7, 31),
                  contracted_impressions=18_000_000, delivered_impressions=18_000_000, sale_cpm="5.00")   # 90,000 EUR
    second = facts(flight_id=2, contracted_impressions=6_000_000, delivered_impressions=6_000_000,
                   sale_cpm="5.00")  # 30,000 EUR
    schedules = [schedule(TWO_BRACKETS)]

    forward = price_flights(schedules, PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [first, second], AS_OF)
    backward = price_flights(schedules, PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [second, first], AS_OF)

    assert forward == backward
    assert forward[1].rebate.position_before == Decimal(90_000)
    assert forward[1].rebate.rebate == Decimal(5_500)


def test_opening_positions_start_the_counter_where_the_frozen_rows_left_it():
    key = CounterKey(GROUP, None, "Directo", 2026)
    flight = facts(contracted_impressions=6_000_000, delivered_impressions=6_000_000, sale_cpm="5.00")

    (priced,) = price_flights(
        [schedule(TWO_BRACKETS)], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [flight], AS_OF, opening_positions={key: Decimal(90_000)}
    )

    assert priced.rebate.position_before == Decimal(90_000)
    assert priced.rebate.rebate == Decimal(5_500)


# Inverted by committed-billing-and-review: the engine read the full 30,000 and the margin pro-rated revenue and rebate
# by 10 of 30 days; a running committed flight is now priced on its billing to date and nothing is pro-rated.
def test_a_running_flight_is_priced_on_its_billing_to_date_and_nothing_is_pro_rated():
    running = facts(
        flight_start=date(2026, 9, 1), flight_end=date(2026, 9, 30), contracted_impressions=6_000_000,
        sale_cpm="5.00", delivered_impressions=1_600_000, media_cost="150.00",
    )

    (priced,) = price_flights([schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [running], date(2026, 9, 10))

    assert priced.margin.status is FlightStatus.RUNNING
    assert priced.margin.provisional is True
    assert priced.rebate.rebate == Decimal(2_000)          # 25 % of the 8,000 billed to date, not of 30,000
    assert priced.margin.revenue == Decimal("8000.00")     # 1,600,000 delivered, not 30,000 x 10 / 30
    assert priced.margin.rebate == Decimal("2000.00")      # the engine's, not pro-rated
    assert priced.rebate.position_after == priced.rebate.position_before


def test_a_flight_that_has_not_started_is_not_priced():
    future = facts(flight_start=date(2026, 10, 1), flight_end=date(2026, 10, 31))

    assert price_flights([schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [future], AS_OF) == ()


def test_a_flight_with_no_schedule_is_an_explicit_zero_and_still_has_a_margin():
    (priced,) = price_flights([], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [facts()], AS_OF)

    assert priced.rebate.step is LadderStep.EXPLICIT_ZERO
    assert priced.margin.rebate == Decimal("0.00")
    assert priced.margin.margin == Decimal("3500.00") - Decimal("1200.00") - Decimal("700.00")


# --- A target flight is priced on its served gross and accrues it on its channel's counter (finance/rebate-accrual) ---

FLAT_10 = (Bracket(Decimal(0), None, Decimal("0.10")),)
TEN_THEN_FIFTEEN = (
    Bracket(Decimal(0), Decimal(100_000), Decimal("0.10")),
    Bracket(Decimal(100_000), None, Decimal("0.15")),
)
DEAL_COUNTER = CounterKey(GROUP, None, "Deal", 2026)
AFTER_NOVEMBER = date(2026, 12, 1)


def deal_schedule(brackets: tuple[Bracket, ...] = FLAT_10) -> RebateSchedule:
    return RebateSchedule(2, GROUP, None, "Deal", "national", date(2026, 1, 1), None, brackets)


def target_facts(
    flight_id: int = 1,
    flight_start: date = date(2026, 11, 1),
    flight_end: date = date(2026, 11, 30),
    contracted_impressions: int = 1_000_000,
    delivered_impressions: int = 1_100_000,
    reported_revenue: str = "4400.00",
    buyer_spend: str = "5500.00",
) -> FlightFacts:
    """A target Deal line on Equativ at 5.00 €: no media cost, earning what Equativ reports."""
    return flight_facts(
        flight_id=flight_id, campaign_line_id=200, campaign_id=2, flight_start=flight_start, flight_end=flight_end,
        group_id=GROUP, agency_id=AGENCY, campaign_type_id=7, channel="Deal", channel_id=4, scope="national",
        contracted_impressions=contracted_impressions, sale_cpm=Decimal("5.00"),
        delivered_impressions=delivered_impressions, media_cost=Decimal(0),
        volume_commitment=VolumeCommitment.TARGET, reported_revenue=Decimal(reported_revenue),
        buyer_spend=Decimal(buyer_spend),
    )


def test_the_worked_example_is_priced_on_its_gross_and_advances_the_deal_counter_by_it() -> None:
    (priced,) = price_flights(
        [deal_schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [target_facts()], AFTER_NOVEMBER,
        opening_positions={DEAL_COUNTER: Decimal(20_000)},
    )

    assert priced.rebate.counter == DEAL_COUNTER
    assert priced.rebate.rebate == Decimal("550.00")  # 10 % of the gross 5,500.00, not of the 4,400.00 reported
    assert priced.rebate.position_before == Decimal(20_000)
    assert priced.rebate.position_after == Decimal("25500.00")
    assert (priced.margin.revenue, priced.margin.gross_revenue, priced.margin.rebate) == (
        Decimal("4400.00"), Decimal("5500.00"), Decimal("550.00"),
    )
    assert (priced.margin.platform_cost, priced.margin.margin) == (Decimal("1100.00"), Decimal("2750.00"))


def test_the_gross_not_the_target_crosses_a_bracket() -> None:
    # 2,000,000 served at 5.00 € is a gross of 10,000 €; the target of 1,600,000 would be worth only 8,000 €.
    flight = target_facts(contracted_impressions=1_600_000, delivered_impressions=2_000_000, reported_revenue="8000.00")

    (priced,) = price_flights(
        [deal_schedule(TEN_THEN_FIFTEEN)], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [flight], AFTER_NOVEMBER,
        opening_positions={DEAL_COUNTER: Decimal(95_000)},
    )

    # 5,000 € at 10 % up to 100,000 € and 5,000 € at 15 % above.
    assert [(charge.amount, charge.rate) for charge in priced.rebate.charges] == [
        (Decimal(5_000), Decimal("0.10")), (Decimal(5_000), Decimal("0.15")),
    ]
    assert priced.rebate.rebate == Decimal(1_250)
    assert priced.rebate.position_after == Decimal(105_000)


def test_a_running_target_flight_is_priced_on_its_gross_to_date_and_does_not_advance_the_counter() -> None:
    closed = target_facts(
        flight_id=1, flight_start=date(2026, 11, 1), flight_end=date(2026, 11, 5), delivered_impressions=600_000,
        reported_revenue="2400.00", buyer_spend="3000.00",
    )
    running = target_facts(
        flight_id=2, flight_start=date(2026, 11, 1), flight_end=date(2026, 11, 30), delivered_impressions=400_000,
        reported_revenue="1600.00", buyer_spend="2000.00",
    )

    first, second = price_flights(
        [deal_schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [running, closed], date(2026, 11, 10)
    )

    assert (first.facts.flight_id, second.facts.flight_id) == (1, 2)
    # The closed flight's position does not include the running flight's gross.
    assert (first.rebate.position_before, first.rebate.position_after) == (Decimal(0), Decimal("3000.00"))
    assert second.margin.status is FlightStatus.RUNNING
    assert second.rebate.rebate == Decimal("200.00")  # 10 % of the gross to date, 2,000.00
    assert second.margin.rebate == Decimal("200.00")  # not pro-rated by 10 of 30 days
    assert second.rebate.position_before == second.rebate.position_after == Decimal("3000.00")


def test_a_committed_flight_still_bills_its_delivery_whatever_it_reports() -> None:
    plain = price_flights([schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [facts()], AS_OF)
    reporting = price_flights(
        [schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS,
        [replace(facts(), reported_revenue=Decimal("1.00"), buyer_spend=Decimal("99999.00"))], AS_OF,
    )

    assert reporting == tuple(replace(priced, facts=replace(priced.facts, reported_revenue=Decimal("1.00"),
                                                            buyer_spend=Decimal("99999.00"))) for priced in plain)
    assert plain[0].rebate.position_after == Decimal("3500.00")


# --- The fixed cost of a campaign month is split between its started flights; the extra rate reaches every flight ---

OCTOBER_PERIOD = 501
NOVEMBER_PERIOD = 502
NO_RATES = PlatformRates(system=Decimal("0"))


def costed(
    flight_id: int,
    line_id: int,
    contracted: int,
    sale_cpm: str,
    flight_start: date = date(2026, 10, 1),
    flight_end: date = date(2026, 10, 31),
    campaign_period_id: int = OCTOBER_PERIOD,
    fixed_cost: str = "0",
    extra_rate: str = "0",
    month_closed: bool = False,
    delivered_impressions: int | None = None,
) -> FlightFacts:
    """A flight of campaign 1 that delivered its contracted volume, with the costs of its campaign month."""
    return replace(
        facts(
            flight_id=flight_id, line_id=line_id, flight_start=flight_start, flight_end=flight_end,
            contracted_impressions=contracted, sale_cpm=sale_cpm,
            delivered_impressions=contracted if delivered_impressions is None else delivered_impressions,
            media_cost="0",
        ),
        campaign_period_id=campaign_period_id, fixed_cost=Decimal(fixed_cost), fixed_cost_id=None if fixed_cost == "0" else 9,
        extra_rate=Decimal(extra_rate), month_closed=month_closed,
    )


def october_flights(third_start: date = date(2026, 10, 1), fixed_cost: str = "1000.00") -> list[FlightFacts]:
    # 1,000,000 impressions at 5.00 € (5,000.00 €), 300,000 OTS at 10.00 € (3,000.00 €) and 500,000 impressions at
    # 4.00 € (2,000.00 €).
    return [
        costed(1, 100, 1_000_000, "5.00", fixed_cost=fixed_cost),
        replace(costed(2, 101, 300_000, "10.00", fixed_cost=fixed_cost, delivered_impressions=12_000),
                delivery_metric="ots", delivered=Decimal("300000")),
        costed(3, 102, 500_000, "4.00", flight_start=third_start, fixed_cost=fixed_cost),
    ]


def fixed_costs(priced: tuple[PricedFlight, ...]) -> dict[int, Decimal | None]:
    return {item.facts.flight_id: item.margin.fixed_cost for item in priced}


def test_the_fixed_cost_is_split_between_the_started_flights_by_contracted_revenue() -> None:
    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, october_flights(), date(2026, 10, 20))

    assert fixed_costs(priced) == {1: Decimal("500.00"), 2: Decimal("300.00"), 3: Decimal("200.00")}
    assert sum(item.margin.fixed_cost or 0 for item in priced) == Decimal("1000.00")


def test_only_the_flights_that_have_started_share_the_fixed_cost() -> None:
    flights = october_flights(third_start=date(2026, 10, 15))

    early = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, flights, date(2026, 10, 10))
    later = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, flights, date(2026, 10, 20))

    # The third flight has not started on 2026-10-10: it is not priced and carries nothing.
    assert fixed_costs(early) == {1: Decimal("625.00"), 2: Decimal("375.00")}
    assert fixed_costs(later) == {1: Decimal("500.00"), 2: Decimal("300.00"), 3: Decimal("200.00")}


def test_a_campaign_month_none_of_whose_flights_has_started_shows_no_fixed_cost() -> None:
    september = costed(4, 103, 100_000, "5.00", date(2026, 9, 1), date(2026, 9, 30), campaign_period_id=500)

    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, [september, *october_flights()], date(2026, 9, 30))

    assert fixed_costs(priced) == {4: Decimal("0.00")}
    assert priced[0].margin.margin == Decimal("500.00")  # 100,000 impressions at 5.00 € and no cost


def test_a_flight_whose_month_holds_a_closing_header_takes_no_part() -> None:
    # October was closed with the first three flights frozen, so only the flight registered afterwards is priced; the
    # November flight of the same campaign carries its own month's fixed cost whole.
    registered_after = costed(4, 103, 200_000, "5.00", fixed_cost="1000.00", month_closed=True)
    november = costed(
        5, 100, 100_000, "5.00", date(2026, 11, 1), date(2026, 11, 30), campaign_period_id=NOVEMBER_PERIOD,
        fixed_cost="200.00",
    )

    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, [registered_after, november], date(2026, 11, 10))

    assert fixed_costs(priced) == {4: Decimal("0.00"), 5: Decimal("200.00")}
    assert priced[0].margin.margin == Decimal("1000.00")  # 200,000 impressions at 5.00 €, no part of the 1,000.00 €


def test_each_campaign_month_splits_its_own_fixed_cost() -> None:
    november = [
        costed(5, 100, 100_000, "5.00", date(2026, 11, 1), date(2026, 11, 30), NOVEMBER_PERIOD, fixed_cost="90.00"),
        costed(6, 101, 200_000, "5.00", date(2026, 11, 1), date(2026, 11, 30), NOVEMBER_PERIOD, fixed_cost="90.00"),
    ]

    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, [*october_flights(), *november], date(2026, 11, 20))

    assert fixed_costs(priced) == {
        1: Decimal("500.00"), 2: Decimal("300.00"), 3: Decimal("200.00"), 5: Decimal("30.00"), 6: Decimal("60.00"),
    }


def test_flights_without_a_price_share_the_fixed_cost_in_equal_parts() -> None:
    flights = [costed(flight_id, 100 + flight_id, 100_000, "0.00", fixed_cost="90.00") for flight_id in (1, 2, 3)]

    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, flights, date(2026, 10, 20))

    assert fixed_costs(priced) == {1: Decimal("30.00"), 2: Decimal("30.00"), 3: Decimal("30.00")}


def test_the_fixed_cost_is_in_the_margin_of_each_flight() -> None:
    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, october_flights(), date(2026, 11, 1))

    assert [item.margin.margin for item in priced] == [Decimal("4500.00"), Decimal("2700.00"), Decimal("1800.00")]


def test_no_fixed_cost_gives_every_flight_zero() -> None:
    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, october_flights(fixed_cost="0"), date(2026, 10, 20))

    assert fixed_costs(priced) == {1: Decimal("0.00"), 2: Decimal("0.00"), 3: Decimal("0.00")}


def test_the_extra_rate_of_the_campaign_reaches_every_flight_on_its_impressions() -> None:
    flights = [replace(item, extra_rate=Decimal("0.50")) for item in october_flights(fixed_cost="0")]

    priced = price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, flights, date(2026, 10, 20))

    # 1,000,000, 12,000 (an OTS line pays on its impressions) and 500,000 impressions at 0.50 € per thousand.
    assert [item.margin.extra_cost for item in priced] == [Decimal("500.00"), Decimal("6.00"), Decimal("250.00")]


def test_the_order_of_the_input_does_not_change_the_split() -> None:
    flights = october_flights(fixed_cost="100.01")

    assert price_flights([], NO_RATES, INITIAL_ALERT_SETTINGS, flights, date(2026, 10, 20)) == price_flights(
        [], NO_RATES, INITIAL_ALERT_SETTINGS, flights[::-1], date(2026, 10, 20)
    )


# --- price_flights passes the campaign's rebate exception to the engine ---

FIVE_PERCENT = RebateException(RebateExceptionMode.FIXED_RATE, Decimal("0.05"), True)


def test_a_committed_flight_at_a_fixed_rate_takes_it_from_its_facts() -> None:
    flight = replace(
        facts(contracted_impressions=1_600_000, delivered_impressions=1_600_000, sale_cpm="5.00", media_cost="0"),
        rebate_exception=FIVE_PERCENT, rebate_exception_id=7,
    )

    (priced,) = price_flights([schedule()], NO_RATES, INITIAL_ALERT_SETTINGS, [flight], AS_OF)

    assert (priced.margin.revenue, priced.margin.rebate) == (Decimal("8000.00"), Decimal("400.00"))
    assert priced.rebate.step is LadderStep.CAMPAIGN_EXCEPTION
    assert priced.rebate.exception == FIVE_PERCENT


def test_a_target_flight_at_a_fixed_rate_is_priced_on_its_gross_and_its_deal_counter_advances_by_it() -> None:
    flight = replace(
        target_facts(),
        rebate_exception=RebateException(RebateExceptionMode.FIXED_RATE, Decimal("0.08"), True),
    )

    (priced,) = price_flights(
        [deal_schedule()], PlatformRates(system=SYSTEM_RATE), INITIAL_ALERT_SETTINGS, [flight], AFTER_NOVEMBER,
        opening_positions={DEAL_COUNTER: Decimal(20_000)},
    )

    assert priced.margin.rebate == Decimal("440.00")  # 8 % of the gross 5,500.00, not of the 4,400.00 reported
    assert priced.rebate.counter == DEAL_COUNTER
    assert priced.rebate.position_after == Decimal("25500.00")


def test_a_running_flight_at_a_fixed_rate_is_provisional_and_not_pro_rated() -> None:
    running = replace(
        facts(flight_start=date(2026, 9, 1), flight_end=date(2026, 9, 30), contracted_impressions=6_000_000,
              sale_cpm="5.00", delivered_impressions=90_000, media_cost="0"),
        rebate_exception=FIVE_PERCENT,
    )

    (priced,) = price_flights([schedule()], NO_RATES, INITIAL_ALERT_SETTINGS, [running], date(2026, 9, 10))

    assert (priced.margin.revenue, priced.margin.rebate, priced.margin.provisional) == (
        Decimal("450.00"), Decimal("22.50"), True,
    )


def test_a_flight_without_an_exception_is_priced_by_the_ladder() -> None:
    (priced,) = price_flights([schedule()], NO_RATES, INITIAL_ALERT_SETTINGS, [facts()], AS_OF)

    assert priced.rebate.step is LadderStep.GROUP_CHANNEL_SCOPE
    assert priced.rebate.exception is None


# The target and the measurement flag of each started flight (finance/target-margin, campaign/alert-settings).


def _of(
    flight_id: int, line_id: int, campaign_id: int, channel: str,
    flight_start: date = date(2026, 8, 1), flight_end: date = date(2026, 8, 31),
) -> FlightFacts:
    return replace(
        facts(flight_id=flight_id, line_id=line_id, flight_start=flight_start, flight_end=flight_end),
        campaign_id=campaign_id, channel=channel,
    )


TARGETED_FLIGHTS = [
    _of(1, 100, 1, "Directo"),
    _of(2, 101, 1, "DOOH"),
    _of(3, 200, 2, "CTV"),
    _of(4, 201, 2, "Deal"),
    _of(5, 202, 2, "Deal"),
    _of(6, 300, 3, "DEMO Channel"),
    _of(7, 301, 3, "DEMO Channel"),
]
TARGETED_SETTINGS = alert_settings(
    target_margins_by_line={
        201: SettingValue(value=Decimal("20.00"), setting_id=31),
        # «Volver al valor heredado»: the line passes to its campaign.
        202: SettingValue(value=None, setting_id=32),
        301: SettingValue(value=Decimal("15.00"), setting_id=33),
    },
    target_margins_by_campaign={2: SettingValue(value=Decimal("30.00"), setting_id=21)},
    measurement_by_campaign={2: True, 3: False},
)


def _targets(priced: tuple[PricedFlight, ...]) -> dict[int, tuple[ResolvedSetting | None, bool]]:
    return {item.facts.flight_id: (item.target, item.measurement_campaign) for item in priced}


def test_every_started_flight_carries_its_resolved_target_and_its_campaigns_measurement_flag() -> None:
    priced = price_flights([], NO_RATES, TARGETED_SETTINGS, TARGETED_FLIGHTS, AS_OF)

    assert _targets(priced) == {
        1: (ResolvedSetting(Decimal("40.00"), SettingSource.DEFAULT), False),
        2: (ResolvedSetting(Decimal("25.00"), SettingSource.DEFAULT), False),
        3: (ResolvedSetting(Decimal("30.00"), SettingSource.CAMPAIGN), True),
        4: (ResolvedSetting(Decimal("20.00"), SettingSource.LINE), True),
        5: (ResolvedSetting(Decimal("30.00"), SettingSource.CAMPAIGN), True),
        6: (None, False),
        7: (ResolvedSetting(Decimal("15.00"), SettingSource.LINE), False),
    }


def test_a_campaign_value_reaches_every_line_of_the_campaign_without_a_line_value() -> None:
    settings = alert_settings(target_margins_by_campaign={1: SettingValue(value=Decimal("35.00"), setting_id=5)})
    flights = [_of(1, 100, 1, "Directo"), _of(2, 101, 1, "Deal"), _of(3, 102, 1, "CTV"), _of(4, 400, 4, "Directo")]

    priced = price_flights([], NO_RATES, settings, flights, AS_OF)

    assert {flight_id: target for flight_id, (target, _) in _targets(priced).items()} == {
        1: ResolvedSetting(Decimal("35.00"), SettingSource.CAMPAIGN),
        2: ResolvedSetting(Decimal("35.00"), SettingSource.CAMPAIGN),
        3: ResolvedSetting(Decimal("35.00"), SettingSource.CAMPAIGN),
        4: ResolvedSetting(Decimal("40.00"), SettingSource.DEFAULT),
    }


def test_the_order_of_the_input_does_not_change_the_targets() -> None:
    forward = price_flights([], NO_RATES, TARGETED_SETTINGS, TARGETED_FLIGHTS, AS_OF)
    backward = price_flights([], NO_RATES, TARGETED_SETTINGS, list(reversed(TARGETED_FLIGHTS)), AS_OF)

    assert _targets(forward) == _targets(backward)
    assert forward == backward


def test_the_target_changes_no_figure_of_the_priced_flight() -> None:
    plain = price_flights([], NO_RATES, alert_settings(target_margins_by_family={}), TARGETED_FLIGHTS, AS_OF)
    targeted = price_flights([], NO_RATES, TARGETED_SETTINGS, TARGETED_FLIGHTS, AS_OF)

    assert [(item.facts, item.rebate, item.platform, item.margin) for item in plain] == [
        (item.facts, item.rebate, item.platform, item.margin) for item in targeted
    ]


def test_a_flight_that_has_not_started_gets_no_target() -> None:
    not_started = _of(9, 100, 1, "Directo", flight_start=date(2026, 9, 20), flight_end=date(2026, 9, 30))

    assert price_flights([], NO_RATES, TARGETED_SETTINGS, [not_started], AS_OF) == ()
