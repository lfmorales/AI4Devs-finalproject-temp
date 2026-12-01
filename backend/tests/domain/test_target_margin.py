"""The target check of a flight (finance/target-margin, «A flight's total margin is checked against its target»).

Every margin here is computed by `calculate_flight_margin` from the figures of a flight, so that the margin checked is
the six-term margin the screen shows, never a figure written by hand.
"""

import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from app.domain.services.alert_settings import resolve_setting
from app.domain.services.flight_margin import calculate_flight_margin
from app.domain.services.target_margin import TargetCheck, TargetCheckStatus, check_target
from app.domain.value_objects.alert_settings import (
    AlertSettings,
    ChannelFamily,
    ResolvedSetting,
    SettingSource,
    SettingValue,
)
from app.domain.value_objects.margin import FlightMargin
from app.domain.value_objects.volume_commitment import VolumeCommitment
from tests.fixtures.flight_inputs import flight_economics

FLIGHT_START = date(2026, 9, 1)
FLIGHT_END = date(2026, 9, 30)
RUNNING = date(2026, 9, 10)
ENDED = date(2026, 10, 5)
# 200,000 impressions at 50.00 € bill 10,000.00 € of the 400,000 contracted.
SALE_CPM = Decimal("50.00")
DELIVERED = 200_000
CONTRACTED = 400_000
DISPLAY_DEFAULT = ResolvedSetting(value=Decimal("40.00"), source=SettingSource.DEFAULT)


def _committed(
    media_cost: str,
    *,
    delivered: int = DELIVERED,
    sale_cpm: Decimal = SALE_CPM,
    rebate: str = "0",
    platform_rate: str = "0",
    extra_rate: str = "0",
    fixed_cost: str = "0",
    as_of: date = RUNNING,
) -> FlightMargin:
    return calculate_flight_margin(
        flight_economics(
            flight_start=FLIGHT_START, flight_end=FLIGHT_END, contracted_impressions=CONTRACTED, sale_cpm=sale_cpm,
            delivered_impressions=delivered, media_cost=Decimal(media_cost), rebate_amount=Decimal(rebate),
            platform_rate=Decimal(platform_rate), extra_rate=Decimal(extra_rate), fixed_cost=Decimal(fixed_cost),
        ),
        as_of,
    )


def _check(margin: FlightMargin, target: ResolvedSetting | None = DISPLAY_DEFAULT, measurement: bool = False) -> TargetCheck:
    return check_target(margin, target, measurement)


# The comparison: the margin_pct the screen shows, two decimals, half up.


def test_a_running_flight_below_its_target_is_flagged_and_provisional() -> None:
    margin = _committed("6200.00")

    assert (margin.revenue, margin.margin, margin.margin_pct) == (
        Decimal("10000.00"), Decimal("3800.00"), Decimal("38.00"),
    )
    assert _check(margin) == TargetCheck(
        status=TargetCheckStatus.BELOW_TARGET, target=DISPLAY_DEFAULT, provisional=True,
    )


def test_a_flight_on_its_target_is_not_flagged() -> None:
    margin = _committed("6000.00")

    assert margin.margin_pct == Decimal("40.00")
    assert _check(margin).status is TargetCheckStatus.ON_TARGET


def test_a_margin_of_39_996_percent_shows_40_00_and_is_on_target() -> None:
    margin = _committed("6000.40")

    assert margin.margin == Decimal("3999.60")
    assert margin.margin_pct == Decimal("40.00")
    assert _check(margin).status is TargetCheckStatus.ON_TARGET


def test_a_margin_of_39_994_percent_shows_39_99_and_is_below_target() -> None:
    margin = _committed("6000.60")

    assert margin.margin == Decimal("3999.40")
    assert margin.margin_pct == Decimal("39.99")
    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def test_every_figure_of_the_check_is_a_decimal() -> None:
    check = _check(_committed("6000.40"))

    assert check.target is not None
    assert type(check.target.value) is Decimal


# The base: the total margin, the six terms.


def test_the_platform_cost_is_part_of_the_margin_compared() -> None:
    margin = _committed("5900.00", platform_rate="1.50")

    assert margin.platform_cost == Decimal("300.00")
    assert margin.margin == Decimal("3800.00")
    assert margin.margin_pct == Decimal("38.00")
    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def test_the_margin_before_the_platform_cost_is_the_margin_plus_the_platform_cost_and_is_not_compared() -> None:
    margin = _committed("5900.00", platform_rate="1.50")
    assert margin.margin is not None and margin.platform_cost is not None and margin.revenue is not None

    before_platform_cost = margin.margin + margin.platform_cost

    assert before_platform_cost == Decimal("4100.00")
    assert before_platform_cost * 100 / margin.revenue == Decimal("41")
    # 41.00 % before the platform cost would be on a 40.00 target; the check is on the total margin.
    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def test_the_rebate_the_extra_cost_and_the_fixed_cost_are_part_of_the_margin_compared() -> None:
    margin = _committed("5400.00", rebate="200.00", extra_rate="1.00", fixed_cost="300.00")

    assert (margin.rebate, margin.extra_cost, margin.fixed_cost) == (
        Decimal("200.00"), Decimal("200.00"), Decimal("300.00"),
    )
    # 4,600.00 € (46.00 %) before the three; 3,900.00 € (39.00 %) after them.
    assert margin.margin == Decimal("3900.00")
    assert margin.margin_pct == Decimal("39.00")
    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def test_a_target_line_is_checked_on_its_curator_revenue() -> None:
    """The worked example of a target line (product description §5.3): 1,100,000 served at 5.00 € of a 1,000,000
    target; a gross of 5,500.00 €, a curator margin of 4,400.00 €, a rebate of 550.00 € and a platform cost of
    1,100.00 € leave a margin of 2,750.00 €, 62.50 % of the revenue."""
    margin = calculate_flight_margin(
        flight_economics(
            flight_start=FLIGHT_START, flight_end=FLIGHT_END, contracted_impressions=1_000_000,
            sale_cpm=Decimal("5.00"), delivered_impressions=1_100_000, media_cost=Decimal(0),
            rebate_amount=Decimal("550.00"), platform_rate=Decimal("1.00"),
            volume_commitment=VolumeCommitment.TARGET, reported_revenue=Decimal("4400.00"),
            buyer_spend=Decimal("5500.00"),
        ),
        ENDED,
    )

    assert (margin.gross_revenue, margin.revenue, margin.margin) == (
        Decimal("5500.00"), Decimal("4400.00"), Decimal("2750.00"),
    )
    assert margin.margin_pct == Decimal("62.50")
    assert _check(margin).status is TargetCheckStatus.ON_TARGET
    # Over the gross it would be 50.00 %, below a target of 55.00; over the curator revenue it is not.
    line_target = ResolvedSetting(value=Decimal("55.00"), source=SettingSource.LINE)
    assert _check(margin, line_target).status is TargetCheckStatus.ON_TARGET


# The flights that are not evaluated, each with its own reason, never `on_target`.


def test_a_flight_without_revenue_is_not_evaluated_and_is_still_below_cost() -> None:
    margin = _committed("100.00", sale_cpm=Decimal("0.00"))

    assert (margin.revenue, margin.margin, margin.below_cost) == (Decimal("0.00"), Decimal("-100.00"), True)
    assert _check(margin) == TargetCheck(
        status=TargetCheckStatus.NO_REVENUE, target=DISPLAY_DEFAULT, provisional=True,
    )


def test_a_target_flight_with_a_negative_revenue_is_not_evaluated_and_is_still_below_cost() -> None:
    margin = calculate_flight_margin(
        flight_economics(
            flight_start=FLIGHT_START, flight_end=FLIGHT_END, contracted_impressions=1_000_000,
            sale_cpm=Decimal("5.00"), delivered_impressions=400_000, media_cost=Decimal(0),
            rebate_amount=Decimal(0), platform_rate=Decimal("1.00"),
            volume_commitment=VolumeCommitment.TARGET, reported_revenue=Decimal("-100.00"),
        ),
        RUNNING,
    )

    assert (margin.revenue, margin.platform_cost, margin.margin) == (
        Decimal("-100.00"), Decimal("400.00"), Decimal("-500.00"),
    )
    # The trap: a negative margin over a negative revenue reads as 500.00 %, which would be on a 40.00 target.
    assert margin.margin_pct == Decimal("500.00")
    assert margin.below_cost is True
    assert _check(margin).status is TargetCheckStatus.NO_REVENUE


def test_fewer_than_5000_delivered_is_not_evaluated() -> None:
    margin = _committed("249.00", delivered=4_999)

    assert margin.margin_pct is not None and margin.margin_pct < Decimal("40.00")
    assert _check(margin).status is TargetCheckStatus.INSUFFICIENT_VOLUME


def test_5000_delivered_is_evaluated() -> None:
    margin = _committed("249.00", delivered=5_000)

    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def _dooh(delivered_ots: str, delivered_impressions: int) -> FlightMargin:
    return calculate_flight_margin(
        flight_economics(
            flight_start=FLIGHT_START, flight_end=FLIGHT_END, contracted_impressions=10_000,
            sale_cpm=Decimal("10.00"), delivered_impressions=delivered_impressions, media_cost=Decimal("50.00"),
            rebate_amount=Decimal(0), platform_rate=Decimal(0), delivery_metric="ots",
            delivered=Decimal(delivered_ots),
        ),
        RUNNING,
    )


def test_a_dooh_flight_counts_its_ots_and_not_its_impressions() -> None:
    margin = _dooh("6000.0000", 1_200)

    assert margin.delivered == Decimal("6000.0000")
    assert _check(margin).status is TargetCheckStatus.BELOW_TARGET


def test_a_dooh_flight_below_5000_ots_is_not_evaluated_whatever_its_impressions() -> None:
    margin = _dooh("4999.9999", 10_000)

    assert _check(margin).status is TargetCheckStatus.INSUFFICIENT_VOLUME


def test_a_measurement_campaign_carries_no_margin_warning_and_keeps_its_figures() -> None:
    margin = _committed("9000.00")

    check = _check(margin, measurement=True)

    assert check == TargetCheck(
        status=TargetCheckStatus.MEASUREMENT_CAMPAIGN, target=DISPLAY_DEFAULT, provisional=True,
    )
    assert (margin.revenue, margin.margin, margin.margin_pct) == (
        Decimal("10000.00"), Decimal("1000.00"), Decimal("10.00"),
    )


def test_a_flight_without_a_target_is_not_evaluated() -> None:
    assert _check(_committed("9000.00"), None) == TargetCheck(
        status=TargetCheckStatus.NO_TARGET, target=None, provisional=True,
    )


def _settings(campaign_target: SettingValue | None) -> AlertSettings:
    return AlertSettings(
        target_margins_by_line={}, target_margins_by_campaign={} if campaign_target is None else {7: campaign_target},
        target_margins_by_family={ChannelFamily.DISPLAY: Decimal("40.00")}, thresholds_by_line={},
        thresholds_by_campaign={}, thresholds_by_kind={}, measurement_by_campaign={},
    )


def test_a_demonstration_channel_without_a_target_is_not_evaluated() -> None:
    settings = _settings(None)
    target = resolve_setting(None, settings.target_margins_by_campaign.get(7), settings.default_target_margin("DEMO Channel"))

    assert target is None
    assert _check(_committed("9000.00"), target).status is TargetCheckStatus.NO_TARGET


def test_a_demonstration_channel_with_a_campaign_target_is_evaluated() -> None:
    settings = _settings(SettingValue(value=Decimal("20.00"), setting_id=12))
    target = resolve_setting(None, settings.target_margins_by_campaign.get(7), settings.default_target_margin("DEMO Channel"))

    assert target == ResolvedSetting(value=Decimal("20.00"), source=SettingSource.CAMPAIGN)
    assert _check(_committed("9000.00"), target).status is TargetCheckStatus.BELOW_TARGET


@pytest.mark.parametrize(
    ("margin", "target", "measurement", "expected"),
    [
        # A measurement campaign comes first, even without revenue or without a target.
        (_committed("100.00", sale_cpm=Decimal("0.00")), DISPLAY_DEFAULT, True, TargetCheckStatus.MEASUREMENT_CAMPAIGN),
        (_committed("9000.00"), None, True, TargetCheckStatus.MEASUREMENT_CAMPAIGN),
        # No target comes before no revenue and before the volume.
        (_committed("100.00", sale_cpm=Decimal("0.00")), None, False, TargetCheckStatus.NO_TARGET),
        (_committed("249.00", delivered=4_999), None, False, TargetCheckStatus.NO_TARGET),
        # No revenue comes before the volume.
        (_committed("10.00", delivered=4_999, sale_cpm=Decimal("0.00")), DISPLAY_DEFAULT, False, TargetCheckStatus.NO_REVENUE),
    ],
)
def test_the_rules_apply_in_their_order(
    margin: FlightMargin, target: ResolvedSetting | None, measurement: bool, expected: TargetCheckStatus
) -> None:
    assert _check(margin, target, measurement).status is expected


def test_the_statuses_are_the_six_of_the_specification_in_their_order() -> None:
    assert [status.value for status in TargetCheckStatus] == [
        "measurement_campaign", "no_target", "no_revenue", "insufficient_volume", "below_target", "on_target",
    ]


# Provisional while the flight runs, not once it has ended.


def test_the_check_of_an_ended_flight_is_not_provisional() -> None:
    running = _check(_committed("6200.00"))
    ended = _check(_committed("6200.00", as_of=ENDED))

    assert (running.status, running.provisional) == (TargetCheckStatus.BELOW_TARGET, True)
    assert (ended.status, ended.provisional) == (TargetCheckStatus.BELOW_TARGET, False)


def test_a_reason_not_to_evaluate_follows_the_provisional_flag_of_the_margin() -> None:
    assert _check(_committed("249.00", delivered=4_999, as_of=ENDED)) == TargetCheck(
        status=TargetCheckStatus.INSUFFICIENT_VOLUME, target=DISPLAY_DEFAULT, provisional=False,
    )


# The source: the result carries the target applied and the level it came from.


@pytest.mark.parametrize("source", list(SettingSource))
def test_the_check_carries_the_target_applied_and_its_source(source: SettingSource) -> None:
    target = ResolvedSetting(value=Decimal("39.00"), source=source)

    check = _check(_committed("6200.00"), target)

    assert check.target == target
    assert check.status is TargetCheckStatus.BELOW_TARGET


def test_the_target_is_compared_and_not_the_default_when_a_level_gives_one() -> None:
    line_target = ResolvedSetting(value=Decimal("30.00"), source=SettingSource.LINE)

    assert _check(_committed("6200.00"), line_target).status is TargetCheckStatus.ON_TARGET


# The check never changes the margin, and a flight that has not started cannot be checked.


def test_the_check_changes_no_figure_of_the_margin() -> None:
    margin = _committed("6200.00", platform_rate="1.50")
    before = dataclasses.replace(margin)

    _check(margin)

    assert margin == before


def test_a_flight_that_has_not_started_cannot_be_checked() -> None:
    not_started = _committed("0", as_of=date(2026, 8, 31))

    with pytest.raises(ValueError, match="has not started"):
        _check(not_started)


def test_the_target_check_is_immutable_and_carries_no_default() -> None:
    assert all(
        field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
        for field in dataclasses.fields(TargetCheck)
    )
    check = _check(_committed("6200.00"))
    with pytest.raises(dataclasses.FrozenInstanceError):
        check.provisional = False  # type: ignore[misc]
