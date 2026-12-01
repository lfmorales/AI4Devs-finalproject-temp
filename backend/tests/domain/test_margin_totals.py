"""A line total is the exact sum of its flights' rounded amounts; a campaign total, of its lines'."""

import dataclasses
import random
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.domain.services.flight_margin import calculate_flight_margin
from app.domain.services.margin_totals import total_flight_targets, total_flights, total_lines, total_target_levels
from app.domain.services.target_margin import (
    LevelTargetCheck,
    TargetCheck,
    TargetCheckStatus,
    TargetTotals,
    check_target,
)
from app.domain.value_objects.alert_settings import ResolvedSetting, SettingSource
from app.domain.value_objects.margin import FlightMargin
from app.domain.value_objects.volume_commitment import VolumeCommitment
from tests.fixtures.flight_inputs import flight_economics

AS_OF = date(2026, 9, 10)


def _flight(
    flight_start: date,
    flight_end: date,
    contracted_impressions: int = 1000,
    sale_cpm: str = "10.00",
    delivered_impressions: int | None = None,
    media_cost: str = "0.00",
    rebate_amount: str = "0",
    platform_rate: str = "0",
) -> FlightMargin:
    """A committed flight that, left out, delivered its contracted volume and pays no platform cost.

    A committed flight earns its billing (committed-billing-and-review), so a flight that delivered nothing would earn
    nothing: delivering its volume keeps its revenue its contracted sale, the arithmetic these totals are about.
    """
    return calculate_flight_margin(
        flight_economics(
            flight_start=flight_start,
            flight_end=flight_end,
            contracted_impressions=contracted_impressions,
            sale_cpm=Decimal(sale_cpm),
            delivered_impressions=contracted_impressions if delivered_impressions is None else delivered_impressions,
            media_cost=Decimal(media_cost),
            rebate_amount=Decimal(rebate_amount),
            platform_rate=Decimal(platform_rate),
        ),
        as_of=AS_OF,
    )


def _closed(**values: object) -> FlightMargin:
    return _flight(date(2026, 8, 1), date(2026, 8, 31), **values)  # type: ignore[arg-type]


def test_a_line_total_is_the_sum_of_the_rounded_amounts_not_the_rounded_sum():
    # Each flight is 10.004 € exactly: it rounds to 10.00 €. Three of them add to 30.00 €; rounding the
    # unrounded sum (30.012 €) would give 30.01 €.
    flights = [_closed(sale_cpm="10.004") for _ in range(3)]

    total = total_flights(flights)

    assert [flight.revenue for flight in flights] == [Decimal("10.00")] * 3
    assert total.revenue == Decimal("30.00")
    assert total.margin == Decimal("30.00")


def test_the_total_has_every_term_and_the_margin_is_their_difference():
    # The worked example under-delivers, 700,000 of 726,202: it bills 3,500.00 €, with a rebate of 25 % of that.
    flights = [
        _closed(contracted_impressions=726_202, sale_cpm="5.00", delivered_impressions=700_000,
                media_cost="1200.00", rebate_amount="875", platform_rate="1.00"),
        _closed(contracted_impressions=1000, sale_cpm="10.00", delivered_impressions=1000, media_cost="2.50",
                platform_rate="1.00"),
    ]

    total = total_flights(flights)

    assert total.revenue == Decimal("3510.00")
    assert total.media_cost == Decimal("1202.50")
    assert total.rebate == Decimal("875.00")
    assert total.platform_cost == Decimal("701.00")
    assert total.margin == Decimal("731.50")
    assert total.margin == total.revenue - total.media_cost - total.rebate - total.platform_cost


def test_every_total_is_a_decimal_with_two_places():
    total = total_flights([_closed()])

    for amount in (total.revenue, total.media_cost, total.rebate, total.platform_cost, total.margin):
        assert isinstance(amount, Decimal)
        assert amount.as_tuple().exponent == -2


def test_a_line_without_flights_totals_zero():
    total = total_flights([])

    assert total.revenue == Decimal("0.00")
    assert total.margin == Decimal("0.00")
    assert total.provisional is False
    assert total.flights_counted == 0


def test_a_line_with_a_closed_flight_a_running_one_and_one_not_started():
    closed = _closed()  # August, closed: revenue 10.00
    # Running: 1,000 of 3,000 delivered to date, billed 10.00
    running = _flight(date(2026, 9, 1), date(2026, 9, 30), contracted_impressions=3000, delivered_impressions=1000)
    not_started = _flight(date(2026, 10, 1), date(2026, 10, 31), contracted_impressions=5000)

    total = total_flights([closed, running, not_started])

    assert total.revenue == Decimal("20.00")
    assert total.flights_counted == 2
    assert total.not_started_count == 1
    assert total.provisional is True


def test_a_line_of_closed_flights_only_is_not_provisional():
    total = total_flights([_closed(), _closed()])

    assert total.provisional is False


def test_a_not_started_flight_alone_does_not_make_a_line_provisional():
    total = total_flights([_closed(), _flight(date(2026, 10, 1), date(2026, 10, 31))])

    assert total.provisional is False
    assert total.not_started_count == 1


def test_a_below_cost_flight_is_counted_and_still_in_the_total():
    healthy = _closed()  # margin 10.00
    loss = _closed(media_cost="25.00")  # revenue 10.00, media cost 25.00: margin -15.00

    total = total_flights([healthy, loss])

    assert loss.below_cost is True
    assert total.below_cost_count == 1
    assert total.margin == Decimal("-5.00")
    assert total.media_cost == Decimal("25.00")


def test_a_campaign_total_is_the_sum_of_its_lines():
    first_line = total_flights([_closed(), _closed(media_cost="25.00")])
    second_line = total_flights([_flight(date(2026, 9, 1), date(2026, 9, 30), contracted_impressions=3000)])

    campaign = total_lines([first_line, second_line])

    assert campaign.revenue == first_line.revenue + second_line.revenue
    assert campaign.margin == first_line.margin + second_line.margin
    assert campaign.flights_counted == 3
    assert campaign.below_cost_count == 1
    assert campaign.provisional is True


def test_a_campaign_of_closed_lines_is_not_provisional():
    campaign = total_lines([total_flights([_closed()]), total_flights([_closed()])])

    assert campaign.provisional is False


def test_a_campaign_total_equals_the_sum_of_all_its_flights():
    flights_by_line = [[_closed(sale_cpm="10.004")] * 2, [_closed(sale_cpm="10.004")]]

    campaign = total_lines([total_flights(flights) for flights in flights_by_line])

    assert campaign.revenue == Decimal("30.00")


def test_a_flight_whose_rebate_and_platform_cost_make_its_margin_negative_is_counted_at_line_and_campaign():
    # Media cost 8.00 against revenue 10.00, but a 50 % rebate (5.00) takes the final margin to -3.00.
    negative = _closed(media_cost="8.00", rebate_amount="5.00")
    healthy = _closed()

    line = total_flights([negative, healthy])
    campaign = total_lines([line])

    assert negative.margin == Decimal("-3.00") and negative.below_cost is True
    assert (line.below_cost_count, campaign.below_cost_count) == (1, 1)
    assert line.margin == Decimal("7.00")  # -3.00 + 10.00: the flagged flight keeps its true value


def _economics(metric: str, delivered: str, impressions: int, contracted: int = 1000) -> FlightMargin:
    return calculate_flight_margin(
        flight_economics(
            flight_start=date(2026, 8, 1), flight_end=date(2026, 8, 31), contracted_impressions=contracted,
            sale_cpm=Decimal("10.00"), delivered_impressions=impressions, media_cost=Decimal("0.00"),
            rebate_amount=Decimal("0"), platform_rate=Decimal("1.00"),
            delivery_metric=metric, delivered=Decimal(delivered),
        ),
        as_of=AS_OF,
    )


def test_a_line_sums_the_delivered_volume_exactly_and_keeps_its_one_metric() -> None:
    total = total_flights([_economics("ots", "280000.5000", 12_000), _economics("ots", "1499.2500", 30)])

    assert total.delivered == Decimal("281499.7500")
    assert total.delivered_impressions == 12_030
    assert total.delivery_metric == "ots"
    assert total.contracted_impressions == 2_000


def test_a_campaign_sums_the_delivered_volume_of_its_lines_and_keeps_the_metric() -> None:
    line_a = total_flights([_economics("ots", "280000.5000", 12_000)])
    line_b = total_flights([_economics("ots", "1499.2500", 30)])

    total = total_lines([line_a, line_b])

    assert total.delivered == Decimal("281499.7500") and total.delivery_metric == "ots"
    assert total.delivered_impressions == 12_030 and total.contracted_impressions == 2_000


def test_totals_of_lines_counted_in_impressions_are_summed_with_the_metric_impressions() -> None:
    total = total_lines([
        total_flights([_economics("impressions", "500", 500)]),
        total_flights([_economics("impressions", "250", 250)]),
    ])

    assert (total.delivery_metric, total.delivered, total.contracted_impressions) == ("impressions", Decimal(750), 2_000)


def test_mixed_metrics_have_no_metric_no_delivered_and_no_contracted_but_real_impressions_and_amounts() -> None:
    dooh = total_flights([_economics("ots", "280000.5000", 12_000, contracted=300_000)])
    ctv = total_flights([_economics("impressions", "198800", 198_800, contracted=200_000)])

    total = total_lines([dooh, ctv])

    assert total.delivery_metric is None and total.delivered is None and total.contracted_impressions is None
    assert total.delivered_impressions == 210_800
    assert total.revenue == dooh.revenue + ctv.revenue
    assert total.platform_cost == dooh.platform_cost + ctv.platform_cost


def test_no_lines_total_zero_without_a_metric() -> None:
    total = total_lines([])

    assert total.delivery_metric is None and total.delivered == 0 and total.contracted_impressions == 0


# --- The gross, the commitment and the two flags at every level (finance/margin-reporting) -------------------------

def _target(
    delivered_impressions: int = 1_100_000,
    sale_cpm: str = "5.00",
    reported_revenue: str = "4400.00",
    buyer_spend: str = "5500.00",
    data_cost: str = "0",
    flight_start: date = date(2026, 8, 1),
    flight_end: date = date(2026, 8, 31),
) -> FlightMargin:
    return calculate_flight_margin(
        flight_economics(
            flight_start=flight_start, flight_end=flight_end, contracted_impressions=1_000_000,
            sale_cpm=Decimal(sale_cpm), delivered_impressions=delivered_impressions, media_cost=Decimal(0),
            rebate_amount=Decimal(0), platform_rate=Decimal("1.00"), volume_commitment=VolumeCommitment.TARGET,
            reported_revenue=Decimal(reported_revenue), buyer_spend=Decimal(buyer_spend), data_cost=Decimal(data_cost),
        ),
        as_of=AS_OF,
    )


def test_a_line_sums_the_gross_of_its_target_flights_exactly() -> None:
    # 1,100,000 at 5.00 € and 333,333 at 3.333 € (1,110.998889 rounds to 1,111.00): the sum of the rounded grosses.
    closed = _target()
    running = _target(
        delivered_impressions=333_333, sale_cpm="3.333", flight_start=date(2026, 9, 1), flight_end=date(2026, 9, 30)
    )

    total = total_flights([closed, running])

    assert (closed.gross_revenue, running.gross_revenue) == (Decimal("5500.00"), Decimal("1111.00"))
    assert total.gross_revenue == Decimal("6611.00")
    assert total.volume_commitment is VolumeCommitment.TARGET


def test_a_line_of_committed_flights_has_no_gross_and_is_committed() -> None:
    total = total_flights([_closed(), _closed()])

    assert total.gross_revenue is None
    assert total.volume_commitment is VolumeCommitment.COMMITTED
    assert (total.gross_differs_count, total.data_cost_count) == (0, 0)


def test_a_target_line_whose_flights_have_not_started_has_its_commitment_and_no_gross() -> None:
    total = total_flights([_target(flight_start=date(2026, 10, 1), flight_end=date(2026, 10, 31))])

    assert total.volume_commitment is VolumeCommitment.TARGET
    assert total.gross_revenue is None
    assert total.not_started_count == 1


def test_a_line_counts_the_flights_carrying_each_flag() -> None:
    differs = _target(buyer_spend="6050.00")
    data_cost = _target(data_cost="1.25")
    plain = _target()

    total = total_flights([differs, data_cost, plain])

    assert (differs.gross_differs_from_buyer_spend, data_cost.data_cost_reported) == (True, True)
    assert (total.gross_differs_count, total.data_cost_count) == (1, 1)
    # No amount changes because of the flags.
    assert total.revenue == Decimal("13200.00")
    assert plain.margin is not None and total.margin == plain.margin * 3


def test_a_campaign_of_both_commitments_has_no_commitment_and_the_gross_of_its_target_line() -> None:
    target_line = total_flights([_target(data_cost="1.25")])
    committed_line = total_flights([_closed()])

    campaign = total_lines([target_line, committed_line])

    assert campaign.volume_commitment is None
    assert campaign.gross_revenue == Decimal("5500.00")
    assert campaign.data_cost_count == 1


def test_a_campaign_of_target_lines_only_is_target_and_sums_their_gross() -> None:
    campaign = total_lines([total_flights([_target()]), total_flights([_target(delivered_impressions=1_000)])])

    assert campaign.volume_commitment is VolumeCommitment.TARGET
    assert campaign.gross_revenue == Decimal("5505.00")


def test_a_campaign_of_committed_lines_only_is_committed_and_has_no_gross() -> None:
    campaign = total_lines([total_flights([_closed()]), total_flights([_closed()])])

    assert campaign.volume_commitment is VolumeCommitment.COMMITTED
    assert campaign.gross_revenue is None


def test_the_flags_are_counted_at_the_line_the_campaign_and_the_totals() -> None:
    line = total_flights([_target(buyer_spend="6050.00"), _target(data_cost="1.25")])
    campaign = total_lines([line])
    totals = total_lines([campaign, total_lines([total_flights([_closed()])])])

    for level in (line, campaign, totals):
        assert (level.gross_differs_count, level.data_cost_count) == (1, 1)


def test_the_totals_over_a_campaign_of_both_commitments_and_a_target_campaign_have_no_commitment() -> None:
    # The campaign of both commitments carries null; above it, null is a disagreement, not the absence of flights.
    both = total_lines([total_flights([_target()]), total_flights([_closed()])])
    target_only = total_lines([total_flights([_target()])])

    totals = total_lines([both, target_only])

    assert both.volume_commitment is None
    assert totals.volume_commitment is None
    assert totals.gross_revenue == Decimal("11000.00")


def test_a_line_or_campaign_with_no_flights_does_not_change_the_commitment_above_it() -> None:
    campaign = total_lines([total_flights([_target()]), total_flights([])])

    assert campaign.volume_commitment is VolumeCommitment.TARGET


def test_no_flights_and_no_lines_have_no_commitment_no_gross_and_no_flag() -> None:
    for total in (total_flights([]), total_lines([])):
        assert (total.volume_commitment, total.gross_revenue) == (None, None)
        assert (total.gross_differs_count, total.data_cost_count) == (0, 0)


def test_totals_over_a_campaign_that_already_mixes_metrics_are_null() -> None:
    # Registration refuses such a campaign (mixed_delivery_metrics), but the totals do not assume it: its null metric
    # is a mix, not the absence of flights, so the totals cannot carry the OTS campaign's metric and partial sums.
    mixed = total_lines([
        total_flights([_economics("ots", "280000.5", 12_000, contracted=300_000)]),
        total_flights([_economics("impressions", "198800", 198_800, contracted=200_000)]),
    ])
    ots = total_lines([total_flights([_economics("ots", "1000", 10, contracted=5_000)])])

    totals = total_lines([mixed, ots])

    assert (mixed.delivery_metric, mixed.contracted_impressions, mixed.delivered) == (None, None, None)
    assert (totals.delivery_metric, totals.contracted_impressions, totals.delivered) == (None, None, None)
    assert totals.delivered_impressions == 12_000 + 198_800 + 10
    assert totals.revenue == mixed.revenue + ots.revenue


def test_a_level_with_no_flights_does_not_null_the_metric_above_it() -> None:
    totals = total_lines([total_lines([]), total_lines([total_flights([_economics("ots", "1000", 10, contracted=5_000)])])])

    assert (totals.delivery_metric, totals.contracted_impressions, totals.delivered) == ("ots", 5_000, Decimal("1000"))


# --- The change warning of a closed flight is only counted (finance/margin-reporting) -------------------------------


def test_a_flight_is_not_flagged_as_changed_after_its_closing_by_default() -> None:
    assert _closed().delivery_changed is False
    assert _flight(date(2026, 9, 1), date(2026, 9, 30)).delivery_changed is False


def test_a_line_and_a_campaign_count_the_flights_flagged_as_changed_after_closing() -> None:
    flagged = replace(_closed(), delivery_changed=True)
    line = total_flights([flagged, _closed(), flagged])
    other = total_flights([_closed()])

    campaign = total_lines([line, other])

    assert line.delivery_changed_count == 2
    assert other.delivery_changed_count == 0
    assert campaign.delivery_changed_count == 2
    assert total_lines([]).delivery_changed_count == 0


def test_the_change_warning_changes_no_other_figure_of_a_total() -> None:
    flights = [
        _closed(contracted_impressions=726_202, sale_cpm="5.00", delivered_impressions=700_000, media_cost="1200.00",
                rebate_amount="907.7525"),
        _flight(date(2026, 9, 1), date(2026, 9, 30), delivered_impressions=1000, media_cost="2.50"),
        _flight(date(2026, 10, 1), date(2026, 10, 31)),
    ]
    flagged = [replace(flights[0], delivery_changed=True), *flights[1:]]

    plain_line, flagged_line = total_flights(flights), total_flights(flagged)
    plain_campaign, flagged_campaign = total_lines([plain_line]), total_lines([flagged_line])

    assert replace(flagged_line, delivery_changed_count=0) == plain_line
    assert replace(flagged_campaign, delivery_changed_count=0) == plain_campaign
    assert (flagged_line.delivery_changed_count, flagged_campaign.delivery_changed_count) == (1, 1)


# --- The extra cost and the fixed cost reach every total (desk-costs) ---


def _costly(extra_rate: str, fixed_cost: str, start: date = date(2026, 8, 1), end: date = date(2026, 8, 31)) -> FlightMargin:
    return calculate_flight_margin(
        replace(
            flight_economics(
                flight_start=start, flight_end=end, contracted_impressions=100_000, sale_cpm=Decimal("10.00"),
                delivered_impressions=100_000, media_cost=Decimal("0"), rebate_amount=Decimal("0"),
                platform_rate=Decimal("0"),
            ),
            extra_rate=Decimal(extra_rate), fixed_cost=Decimal(fixed_cost),
        ),
        as_of=AS_OF,
    )


def test_a_line_sums_the_extra_cost_and_the_fixed_cost_of_its_flights() -> None:
    # 100,000 impressions: 50.00 € at 0.50 and 12.35 € at 0.1235.
    line = total_flights([_costly("0.50", "500.00"), _costly("0.1235", "300.00")])

    assert (line.extra_cost, line.fixed_cost) == (Decimal("62.35"), Decimal("800.00"))
    assert line.margin == line.revenue - line.media_cost - line.rebate - line.platform_cost - line.extra_cost - line.fixed_cost


def test_a_flight_that_has_not_started_adds_no_cost_to_its_line() -> None:
    line = total_flights([_costly("0.50", "500.00"), _costly("0.50", "300.00", date(2026, 10, 1), date(2026, 10, 31))])

    assert (line.extra_cost, line.fixed_cost) == (Decimal("50.00"), Decimal("500.00"))
    assert line.not_started_count == 1


def test_a_campaign_sums_the_extra_cost_and_the_fixed_cost_of_its_lines() -> None:
    # The fixed cost of 1,000.00 € split 500 / 300 / 200 between the flights of three lines reaches the campaign whole.
    lines = [total_flights([_costly("0", part)]) for part in ("500.00", "300.00", "200.00")]

    campaign = total_lines(lines)

    assert campaign.fixed_cost == Decimal("1000.00")
    assert campaign.extra_cost == Decimal("0.00")
    assert campaign.margin == sum((line.margin for line in lines), Decimal(0))


def test_totals_without_flights_carry_zero_costs() -> None:
    assert (total_flights([]).extra_cost, total_flights([]).fixed_cost) == (Decimal("0.00"), Decimal("0.00"))
    assert (total_lines([]).extra_cost, total_lines([]).fixed_cost) == (Decimal("0.00"), Decimal("0.00"))


# The weighted target of a line, a campaign and the totals (finance/target-margin, «A line, a campaign and the totals
# are checked against the target of their flights weighted by revenue»). Every flight is priced by
# `calculate_flight_margin` and checked by `check_target`, so each excluded flight is excluded by its own check.

ENDED_START, ENDED_END = date(2026, 8, 1), date(2026, 8, 31)
RUNNING_START, RUNNING_END = date(2026, 9, 1), date(2026, 9, 30)
FUTURE_START, FUTURE_END = date(2026, 10, 1), date(2026, 10, 31)
EVALUATED_VOLUME = 100_000
Checked = tuple[FlightMargin, TargetCheck | None]


def _resolved(value: str, source: SettingSource = SettingSource.DEFAULT) -> ResolvedSetting:
    return ResolvedSetting(value=Decimal(value), source=source)


def _priced(
    revenue: str,
    margin: str,
    *,
    volume: int = EVALUATED_VOLUME,
    running: bool = False,
    delivery_metric: str = "impressions",
    platform_rate: str = "0",
) -> FlightMargin:
    """A committed flight that delivered its `volume` and earns `revenue`, with a media cost leaving `margin`."""
    start, end = (RUNNING_START, RUNNING_END) if running else (ENDED_START, ENDED_END)
    sale_cpm = Decimal(revenue) * 1000 / volume
    priced = calculate_flight_margin(
        flight_economics(
            flight_start=start, flight_end=end, contracted_impressions=volume, sale_cpm=sale_cpm,
            delivered_impressions=volume, media_cost=Decimal(revenue) - Decimal(margin), rebate_amount=Decimal(0),
            platform_rate=Decimal(platform_rate), delivery_metric=delivery_metric, delivered=Decimal(volume),
        ),
        AS_OF,
    )
    assert priced.revenue == Decimal(revenue)
    return priced


def _checked(
    revenue: str,
    margin: str,
    target: str | None,
    *,
    measurement: bool = False,
    volume: int = EVALUATED_VOLUME,
    running: bool = False,
    delivery_metric: str = "impressions",
) -> Checked:
    priced = _priced(revenue, margin, volume=volume, running=running, delivery_metric=delivery_metric)
    return priced, check_target(priced, None if target is None else _resolved(target), measurement)


def _not_started() -> Checked:
    """A flight after D-1: it has no check, and a revenue it never reached."""
    return calculate_flight_margin(
        flight_economics(
            flight_start=FUTURE_START, flight_end=FUTURE_END, contracted_impressions=1_000_000,
            sale_cpm=Decimal("90.00"), delivered_impressions=0, media_cost=Decimal(0), rebate_amount=Decimal(0),
            platform_rate=Decimal(0),
        ),
        AS_OF,
    ), None


def _negative_revenue() -> Checked:
    """A target flight whose reported revenue is below zero: a negative margin over it would read 500.00 %."""
    priced = calculate_flight_margin(
        flight_economics(
            flight_start=ENDED_START, flight_end=ENDED_END, contracted_impressions=1_000_000, sale_cpm=Decimal("5.00"),
            delivered_impressions=400_000, media_cost=Decimal(0), rebate_amount=Decimal(0),
            platform_rate=Decimal("1.00"), volume_commitment=VolumeCommitment.TARGET,
            reported_revenue=Decimal("-100.00"),
        ),
        AS_OF,
    )
    return priced, check_target(priced, _resolved("40.00"), False)


def _pct(value: str) -> Decimal:
    return Decimal(value)


def test_a_campaign_mixing_two_channels_weighs_their_targets_by_revenue() -> None:
    """The example of product description §5.13: 6,000 € of Directo at 40 % and 4,000 € of CTV at 25 % have a target
    of (6,000 × 40 + 4,000 × 25) / 10,000 = 34 %."""
    directo = total_flight_targets([_checked("6000.00", "2500.00", "40.00")])
    ctv = total_flight_targets([_checked("4000.00", "900.00", "25.00")])

    campaign = total_target_levels([directo, ctv])

    assert (campaign.weighted_target_sum, campaign.evaluated_revenue, campaign.evaluated_margin) == (
        Decimal("340000.0000"), Decimal("10000.00"), Decimal("3400.00"),
    )
    assert (campaign.target_margin_pct, campaign.evaluated_margin_pct) == (_pct("34.00"), _pct("34.00"))
    assert campaign.target_check is LevelTargetCheck.ON_TARGET
    assert (campaign.below_target_count, campaign.target_evaluated_count) == (1, 2)


def test_the_two_flights_on_one_line_weigh_the_same_as_on_two_lines() -> None:
    line = total_flight_targets([_checked("6000.00", "2500.00", "40.00"), _checked("4000.00", "900.00", "25.00")])

    assert (line.target_margin_pct, line.evaluated_margin_pct, line.target_check) == (
        _pct("34.00"), _pct("34.00"), LevelTargetCheck.ON_TARGET,
    )


def test_the_weighted_check_can_fall_below() -> None:
    campaign = total_target_levels([
        total_flight_targets([_checked("6000.00", "2500.00", "40.00")]),
        total_flight_targets([_checked("4000.00", "800.00", "25.00")]),
    ])

    assert (campaign.target_margin_pct, campaign.evaluated_margin_pct) == (_pct("34.00"), _pct("33.00"))
    assert campaign.target_check is LevelTargetCheck.BELOW_TARGET


EVALUATED = ("5000.00", "2100.00", "40.00")


def _excluded_flights() -> dict[str, Checked]:
    """One flight for each reason not to evaluate, each with a revenue and a margin that would move the line."""
    return {
        "no_revenue": _checked("0.00", "-500.00", "90.00"),
        "negative_revenue": _negative_revenue(),
        "measurement_campaign": _checked("50000.00", "49000.00", "40.00", measurement=True),
        "demo_without_target": _checked("50000.00", "0.00", None),
        "insufficient_volume": _checked("9998.00", "9998.00", "40.00", volume=4_999),
        "not_started": _not_started(),
    }


def test_each_excluded_flight_has_its_own_reason() -> None:
    flights = _excluded_flights()

    assert {name: None if check is None else check.status for name, (_, check) in flights.items()} == {
        "no_revenue": TargetCheckStatus.NO_REVENUE,
        "negative_revenue": TargetCheckStatus.NO_REVENUE,
        "measurement_campaign": TargetCheckStatus.MEASUREMENT_CAMPAIGN,
        "demo_without_target": TargetCheckStatus.NO_TARGET,
        "insufficient_volume": TargetCheckStatus.INSUFFICIENT_VOLUME,
        "not_started": None,
    }


@pytest.mark.parametrize(
    "reason",
    ["no_revenue", "negative_revenue", "measurement_campaign", "demo_without_target", "insufficient_volume", "not_started"],
)
def test_an_excluded_flight_moves_neither_the_target_nor_the_evaluated_margin(reason: str) -> None:
    flights = _excluded_flights()
    alone = total_flight_targets([_checked(*EVALUATED)])

    line = total_flight_targets([_checked(*EVALUATED), flights[reason]])

    assert line == alone
    assert (line.target_margin_pct, line.evaluated_margin_pct, line.target_evaluated_count, line.below_target_count) == (
        _pct("40.00"), _pct("42.00"), 1, 0,
    )


def test_a_level_with_nothing_evaluated_is_not_evaluated() -> None:
    line = total_flight_targets(_excluded_flights().values())
    campaign = total_target_levels([line, total_flight_targets([])])

    for level in (line, campaign):
        assert level.target_check is LevelTargetCheck.NOT_EVALUATED
        assert (level.target_margin_pct, level.evaluated_margin_pct) == (None, None)
        assert (level.target_evaluated_count, level.below_target_count, level.target_check_provisional) == (0, 0, False)


def test_the_statuses_of_a_level_are_the_three_of_the_specification() -> None:
    assert [status.value for status in LevelTargetCheck] == ["below_target", "on_target", "not_evaluated"]


def test_a_level_is_compared_on_its_shown_figures() -> None:
    # The weighted target is 40.004 exactly (9,000 € at 40.00 and 1,000 € at 40.04) and shows "40.00"; the margin is
    # 40.001 % (4,000.10 € of 10,000.00 €) and shows "40.00". On the exact ratios the line would be below its target.
    first = _checked("9000.00", "3600.10", "40.00")
    second = _checked("1000.00", "400.00", "40.04")
    line = total_flight_targets([first, second])

    assert line.weighted_target_sum / line.evaluated_revenue == Decimal("40.004")
    assert line.evaluated_margin * 100 / line.evaluated_revenue == Decimal("40.001")
    assert (line.target_margin_pct, line.evaluated_margin_pct) == (_pct("40.00"), _pct("40.00"))
    assert line.target_check is LevelTargetCheck.ON_TARGET
    assert (line.below_target_count, line.target_evaluated_count) == (1, 2)


def test_the_two_percentages_round_half_up() -> None:
    # 1,000 € at 33.33 and 1,000 € at 33.34 give 33.335 exactly; 666.70 € of 2,000.00 € is 33.335 %.
    line = total_flight_targets([_checked("1000.00", "333.35", "33.33"), _checked("1000.00", "333.35", "33.34")])

    assert (line.target_margin_pct, line.evaluated_margin_pct) == (_pct("33.34"), _pct("33.34"))


def test_a_campaign_adds_the_exact_sums_of_its_lines_not_their_rounded_targets() -> None:
    # The first line's target is 33.335 exactly (1,000 € at 33.33 and 1,000 € at 33.34) and shows "33.34"; the second's
    # is 26.67 on 2,000 €. The campaign's is (66,670 + 53,340) / 4,000 = 30.0025, "30.00"; adding the lines' shown
    # targets instead would give (33.34 × 2,000 + 53,340) / 4,000 = 30.005, "30.01".
    first = total_flight_targets([_checked("1000.00", "500.00", "33.33"), _checked("1000.00", "500.00", "33.34")])
    second = total_flight_targets([_checked("2000.00", "1000.00", "26.67")])

    campaign = total_target_levels([first, second])

    assert (first.target_margin_pct, second.target_margin_pct) == (_pct("33.34"), _pct("26.67"))
    assert campaign.weighted_target_sum == Decimal("120010")
    assert campaign.target_margin_pct == _pct("30.00")


def test_the_below_target_flights_are_counted_at_the_line_the_campaign_and_the_totals() -> None:
    first_line = total_flight_targets([_checked("1000.00", "100.00", "40.00"), _checked("1000.00", "500.00", "40.00")])
    second_line = total_flight_targets([_checked("1000.00", "100.00", "25.00"), _checked(*EVALUATED, volume=4_000)])
    measurement_line = total_flight_targets([_checked("1000.00", "0.00", "40.00", measurement=True)])
    campaign = total_target_levels([first_line, second_line])
    measurement_campaign = total_target_levels([measurement_line])

    totals = total_target_levels([campaign, measurement_campaign])

    assert [(level.below_target_count, level.target_evaluated_count) for level in (first_line, second_line)] == [
        (1, 2), (1, 1),
    ]
    assert (campaign.below_target_count, campaign.target_evaluated_count) == (2, 3)
    assert (measurement_campaign.below_target_count, measurement_campaign.target_evaluated_count) == (0, 0)
    assert (totals.below_target_count, totals.target_evaluated_count) == (2, 3)


def test_a_running_flight_that_is_not_evaluated_does_not_make_the_check_provisional() -> None:
    line = total_flight_targets([_checked(*EVALUATED), _checked("100.00", "10.00", "40.00", volume=4_000, running=True)])

    assert line.target_check_provisional is False


def test_a_running_flight_that_is_evaluated_makes_the_check_provisional_up_to_the_totals() -> None:
    line = total_flight_targets([_checked(*EVALUATED), _checked("1000.00", "100.00", "40.00", running=True)])
    campaign = total_target_levels([line, total_flight_targets([_checked(*EVALUATED)])])
    totals = total_target_levels([campaign, total_target_levels([total_flight_targets([_checked(*EVALUATED)])])])

    assert (line.target_check_provisional, campaign.target_check_provisional, totals.target_check_provisional) == (
        True, True, True,
    )


def test_a_running_measurement_campaign_does_not_make_the_totals_provisional() -> None:
    measurement = total_target_levels([
        total_flight_targets([_checked("1000.00", "0.00", "40.00", measurement=True, running=True)])
    ])
    totals = total_target_levels([total_target_levels([total_flight_targets([_checked(*EVALUATED)])]), measurement])

    assert totals.target_check_provisional is False


def test_the_totals_mix_channels_and_leave_the_measurement_campaign_out_of_the_target() -> None:
    directo = _checked("6000.00", "2500.00", "40.00")
    ctv = _checked("4000.00", "900.00", "25.00")
    dooh = _checked("2000.00", "600.00", "25.00", delivery_metric="ots")
    measured = _checked("20000.00", "1000.00", "40.00", measurement=True)
    display_campaign = [[directo], [ctv]]
    dooh_campaign = [[dooh]]
    measurement_campaign = [[measured]]
    campaigns = [display_campaign, dooh_campaign, measurement_campaign]

    margin_totals = total_lines(
        total_lines(total_flights(margin for margin, _ in line) for line in campaign) for campaign in campaigns
    )
    target_totals = total_target_levels(
        total_target_levels(total_flight_targets(line) for line in campaign) for campaign in campaigns
    )

    # Revenue and margin hold all four flights: 32,000.00 € and 5,000.00 €, 15.63 %.
    assert (margin_totals.revenue, margin_totals.margin, margin_totals.margin_pct) == (
        Decimal("32000.00"), Decimal("5000.00"), Decimal("15.63"),
    )
    # The target and the evaluated margin hold the three others: (6,000 × 40 + 4,000 × 25 + 2,000 × 25) / 12,000 =
    # 32.50, and 4,000.00 € of 12,000.00 € = 33.33 %. With the measurement campaign they would be 37.81 and 15.63.
    assert (target_totals.evaluated_revenue, target_totals.evaluated_margin) == (Decimal("12000.00"), Decimal("4000.00"))
    assert (target_totals.target_margin_pct, target_totals.evaluated_margin_pct) == (_pct("32.50"), _pct("33.33"))
    assert target_totals.target_check is LevelTargetCheck.ON_TARGET
    assert (target_totals.below_target_count, target_totals.target_evaluated_count) == (1, 3)


def test_a_level_with_one_evaluated_flight_agrees_with_it() -> None:
    generator = random.Random(20261201)
    for _ in range(2000):
        revenue = Decimal(generator.randint(1, 10_000_000)) / 100
        margin = Decimal(generator.randint(-10_000_000, 10_000_000)) / 100
        target = Decimal(generator.randint(0, 10_000)) / 100
        priced, check = _checked(str(revenue), str(min(margin, revenue)), str(target))
        assert check is not None and check.target is not None
        others = list(_excluded_flights().values())

        line = total_target_levels([total_flight_targets([*others[: generator.randint(0, 5)], (priced, check)])])

        assert line.target_margin_pct == check.target.value
        assert line.evaluated_margin_pct == priced.margin_pct
        assert line.target_check.value == check.status.value
        assert line.target_check_provisional is check.provisional


def test_every_figure_of_the_target_totals_is_a_decimal_and_none_has_a_default() -> None:
    line = total_flight_targets([_checked(*EVALUATED)])

    for value in (line.weighted_target_sum, line.evaluated_revenue, line.evaluated_margin, line.target_margin_pct,
                  line.evaluated_margin_pct):
        assert type(value) is Decimal
    assert all(
        field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
        for field in dataclasses.fields(TargetTotals)
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        line.below_target_count = 0  # type: ignore[misc]


# The margin before the platform cost (finance/margin-reporting, «Every level carries the margin before the platform
# cost»): read only, never compared.


def test_the_worked_flight_without_its_platform_cost() -> None:
    flight = _priced("10000.00", "4100.00", volume=200_000, platform_rate="1.50")

    assert (flight.platform_cost, flight.margin, flight.margin_pct) == (
        Decimal("300.00"), Decimal("3800.00"), Decimal("38.00"),
    )
    assert flight.margin_before_platform_cost == Decimal("4100.00")
    assert flight.margin_before_platform_cost_pct == Decimal("41.00")
    assert check_target(flight, _resolved("40.00"), False).status is TargetCheckStatus.BELOW_TARGET


def test_levels_add_the_margin_before_the_platform_cost() -> None:
    first = _priced("10000.00", "4100.00", volume=200_000, platform_rate="1.50")
    second = _priced("2000.00", "1000.00")

    line = total_flights([first, second])
    campaign = total_lines([line, total_flights([_priced("1000.00", "250.00", platform_rate="0.50")])])

    assert (line.platform_cost, line.margin) == (Decimal("300.00"), Decimal("4800.00"))
    assert line.margin_before_platform_cost == Decimal("5100.00")
    assert line.margin_before_platform_cost_pct == Decimal("42.50")
    # 250.00 € before 50.00 € of platform cost: the campaign holds 5,350.00 € before 350.00 €.
    assert (campaign.margin, campaign.margin_before_platform_cost) == (Decimal("5000.00"), Decimal("5350.00"))


def test_the_margin_before_the_platform_cost_has_no_percentage_without_revenue() -> None:
    flight = _priced("0.00", "-500.00")
    line = total_flights([flight])

    assert (flight.margin_before_platform_cost, flight.margin_before_platform_cost_pct) == (Decimal("-500.00"), None)
    assert (line.margin_before_platform_cost, line.margin_before_platform_cost_pct) == (Decimal("-500.00"), None)


def test_a_flight_that_has_not_started_has_no_margin_before_the_platform_cost() -> None:
    flight, _ = _not_started()

    assert (flight.margin_before_platform_cost, flight.margin_before_platform_cost_pct) == (None, None)
