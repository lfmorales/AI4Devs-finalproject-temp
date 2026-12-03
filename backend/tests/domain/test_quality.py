"""The quality evaluation of a running flight (campaign/quality-alerts): CTR, viewability and VTR over the sums of its
line's delivery from the flight's start to D-1, each checked against its resolved threshold.

The function takes the sums already added up: the window (the flight's start to D-1, running flights only) is the
query's, tested with the repository of the daily status.
"""

import dataclasses
import inspect
import random
from collections.abc import Mapping
from decimal import Decimal
from fractions import Fraction

import pytest

from app.domain.services.quality import QualityCheck, QualityInputs, QualityStatus, evaluate_quality
from app.domain.value_objects.alert_settings import (
    FormatKind,
    QualityMetric,
    ResolvedSetting,
    SettingSource,
    applicable_metrics,
)
from tests.fixtures.quality_inputs import quality_inputs, resolved, thresholds

CTR, VIEWABILITY, VTR = QualityMetric.CTR, QualityMetric.VIEWABILITY, QualityMetric.VTR
BELOW, MET = QualityStatus.BELOW_THRESHOLD, QualityStatus.MET
INSUFFICIENT, NO_DATA = QualityStatus.INSUFFICIENT_VOLUME, QualityStatus.NO_MEASUREMENT_DATA


def _by_metric(
    inputs: QualityInputs, resolved_thresholds: Mapping[QualityMetric, ResolvedSetting | None] | None = None,
    measurement: bool = False,
) -> dict[QualityMetric, QualityCheck]:
    checks = evaluate_quality(inputs, thresholds() if resolved_thresholds is None else resolved_thresholds, measurement)
    return {check.metric: check for check in checks}


def _check(
    inputs: QualityInputs, metric: QualityMetric, resolved_thresholds: Mapping[QualityMetric, ResolvedSetting | None] | None = None,
) -> QualityCheck:
    return _by_metric(inputs, resolved_thresholds)[metric]


# --- which metrics apply: the table of group 8, row by row ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("channel", "kind", "expected"),
    [
        ("Directo", FormatKind.DISPLAY, (CTR, VIEWABILITY)),
        ("Directo", FormatKind.VIDEO, (CTR, VIEWABILITY, VTR)),
        ("Deal", FormatKind.DISPLAY, (CTR, VIEWABILITY)),
        ("Deal", FormatKind.VIDEO, (CTR, VIEWABILITY, VTR)),
        ("CTV", FormatKind.VIDEO, (VTR,)),
        ("CTV", FormatKind.DISPLAY, (VTR,)),
        ("DOOH", FormatKind.DISPLAY, ()),
        ("DOOH", FormatKind.VIDEO, ()),
        ("DEMO Channel", FormatKind.VIDEO, ()),
    ],
)
def test_the_metrics_checked_on_a_line_are_the_ones_that_apply_to_its_channel_and_kind(
    channel: str, kind: FormatKind, expected: tuple[QualityMetric, ...]
) -> None:
    checks = evaluate_quality(quality_inputs(channel_name=channel, threshold_kind=kind), thresholds(), False)

    assert tuple(check.metric for check in checks) == expected == applicable_metrics(channel, kind)


def test_a_measurement_campaign_has_no_check_whatever_its_line() -> None:
    for channel, kind in (("Directo", FormatKind.DISPLAY), ("Deal", FormatKind.VIDEO), ("CTV", FormatKind.VIDEO)):
        assert evaluate_quality(quality_inputs(channel_name=channel, threshold_kind=kind), thresholds(), True) == ()


def test_a_metric_without_a_threshold_is_not_checked_and_the_others_are() -> None:
    inputs = quality_inputs(threshold_kind=FormatKind.VIDEO)

    assert tuple(c.metric for c in evaluate_quality(inputs, thresholds(viewability=None), False)) == (CTR, VTR)
    assert evaluate_quality(inputs, thresholds(ctr=None, viewability=None, vtr=None), False) == ()
    assert tuple(c.metric for c in evaluate_quality(inputs, {CTR: resolved("0.40")}, False)) == (CTR,)


# --- the three ratios ----------------------------------------------------------------------------------------------------


def test_a_low_ctr_is_below_its_threshold() -> None:
    check = _check(quality_inputs(impressions=120_000, clicks=420), CTR)

    assert (check.value_pct, check.status, check.denominator) == (Decimal("0.35"), BELOW, 120_000)
    assert check.threshold == resolved("0.40")


def test_a_ctr_just_below_the_threshold_shows_below_it_and_the_next_click_meets_it() -> None:
    below = _check(quality_inputs(impressions=120_000, clicks=479), CTR)
    met = _check(quality_inputs(impressions=120_000, clicks=480), CTR)

    assert (below.value_pct, below.status) == (Decimal("0.39"), BELOW)
    assert (met.value_pct, met.status) == (Decimal("0.40"), MET)


def test_viewability_is_over_the_measurable_impressions() -> None:
    below = _check(quality_inputs(impressions=150_000, measurable_impressions=100_000, viewable_impressions=64_999), VIEWABILITY)
    met = _check(quality_inputs(impressions=150_000, measurable_impressions=100_000, viewable_impressions=65_000), VIEWABILITY)

    assert (below.value_pct, below.status, below.denominator) == (Decimal("64.99"), BELOW, 100_000)
    assert (met.value_pct, met.status) == (Decimal("65.00"), MET)


def test_the_vtr_of_a_video_line_is_over_the_impressions() -> None:
    check = _check(quality_inputs(threshold_kind=FormatKind.VIDEO, impressions=50_000, video_completions=37_000), VTR)

    assert (check.value_pct, check.status, check.denominator) == (Decimal("74.00"), BELOW, 50_000)
    assert check.threshold == resolved("75.00")


def test_the_vtr_of_a_ctv_line_is_over_the_impressions_and_it_is_the_only_check() -> None:
    checks = evaluate_quality(
        quality_inputs(channel_name="CTV", threshold_kind=FormatKind.VIDEO, impressions=40_000, video_completions=30_000),
        thresholds(), False,
    )

    (check,) = checks
    assert (check.metric, check.value_pct, check.status) == (VTR, Decimal("75.00"), MET)


# --- the minimum of 5,000 on the denominator of each ratio ---------------------------------------------------------------


def test_fewer_than_5000_impressions_are_not_evaluated_and_carry_their_denominator() -> None:
    check = _check(quality_inputs(impressions=4_999, clicks=2), CTR)

    assert (check.status, check.value_pct, check.denominator) == (INSUFFICIENT, None, 4_999)


@pytest.mark.parametrize(("impressions", "status"), [(4_999, INSUFFICIENT), (5_000, BELOW)])
def test_the_minimum_is_5000_impressions_for_the_ctr(impressions: int, status: QualityStatus) -> None:
    assert _check(quality_inputs(impressions=impressions, clicks=1), CTR).status is status


@pytest.mark.parametrize(("impressions", "status"), [(4_999, INSUFFICIENT), (5_000, BELOW)])
def test_the_minimum_is_5000_impressions_for_the_vtr(impressions: int, status: QualityStatus) -> None:
    inputs = quality_inputs(threshold_kind=FormatKind.VIDEO, impressions=impressions, video_completions=1)

    assert _check(inputs, VTR).status is status


@pytest.mark.parametrize(("measurable", "status"), [(4_999, INSUFFICIENT), (5_000, MET)])
def test_the_minimum_is_5000_measurable_impressions_for_the_viewability(measurable: int, status: QualityStatus) -> None:
    inputs = quality_inputs(impressions=100_000, measurable_impressions=measurable, viewable_impressions=measurable)

    assert _check(inputs, VIEWABILITY).status is status


def test_the_viewability_counts_its_own_denominator_and_the_ctr_is_still_evaluated() -> None:
    checks = _by_metric(quality_inputs(impressions=10_000, clicks=50, measurable_impressions=4_000, viewable_impressions=3_000))

    assert (checks[VIEWABILITY].status, checks[VIEWABILITY].value_pct, checks[VIEWABILITY].denominator) == (INSUFFICIENT, None, 4_000)
    assert (checks[CTR].status, checks[CTR].value_pct) == (MET, Decimal("0.50"))


def test_a_flight_without_delivery_is_not_evaluated_and_divides_by_nothing() -> None:
    inputs = quality_inputs(
        threshold_kind=FormatKind.VIDEO, impressions=0, clicks=0, measurable_impressions=0, viewable_impressions=0,
    )

    assert {m: (c.status, c.value_pct, c.denominator) for m, c in _by_metric(inputs).items()} == {
        CTR: (INSUFFICIENT, None, 0), VIEWABILITY: (INSUFFICIENT, None, 0), VTR: (INSUFFICIENT, None, 0),
    }


# --- a day with more viewable than measurable impressions: «Sin datos de medición» -----------------------------------------


def test_a_deal_with_an_inconsistent_day_has_no_measurement_data_and_its_ctr_is_still_evaluated() -> None:
    inputs = quality_inputs(
        channel_name="Deal", impressions=60_000, clicks=300, measurable_impressions=100_000, viewable_impressions=70_000,
        inconsistent_measurement_days=1,
    )

    checks = _by_metric(inputs)

    assert (checks[VIEWABILITY].status, checks[VIEWABILITY].value_pct) == (NO_DATA, None)
    assert (checks[CTR].status, checks[CTR].value_pct) == (MET, Decimal("0.50"))


def test_a_deal_whose_days_were_all_stored_before_the_measurable_impressions_were_read_reads_no_measurement_data() -> None:
    inputs = quality_inputs(
        channel_name="Deal", impressions=60_000, clicks=300, measurable_impressions=0, viewable_impressions=3_000,
        inconsistent_measurement_days=3,
    )

    checks = _by_metric(inputs)

    assert (checks[VIEWABILITY].status, checks[VIEWABILITY].value_pct, checks[VIEWABILITY].denominator) == (NO_DATA, None, 0)
    assert checks[CTR].status is MET


def test_the_no_measurement_data_status_is_ahead_of_the_insufficient_volume_of_the_viewability_only() -> None:
    inputs = quality_inputs(
        channel_name="Deal", threshold_kind=FormatKind.VIDEO, impressions=4_000, clicks=20, measurable_impressions=0,
        viewable_impressions=3_000, video_completions=10, inconsistent_measurement_days=3,
    )

    checks = _by_metric(inputs)

    assert checks[VIEWABILITY].status is NO_DATA
    assert (checks[CTR].status, checks[CTR].denominator) == (INSUFFICIENT, 4_000)
    assert (checks[VTR].status, checks[VTR].denominator) == (INSUFFICIENT, 4_000)


def test_a_low_measurable_volume_without_an_inconsistent_day_is_insufficient_volume() -> None:
    inputs = quality_inputs(measurable_impressions=3_000, viewable_impressions=2_000, inconsistent_measurement_days=0)

    assert _check(inputs, VIEWABILITY).status is INSUFFICIENT


def test_an_inconsistent_day_never_makes_the_ctr_or_the_vtr_a_check_without_measurement_data() -> None:
    inputs = quality_inputs(threshold_kind=FormatKind.VIDEO, video_completions=70_000, inconsistent_measurement_days=5)

    checks = _by_metric(inputs)

    assert checks[CTR].status is MET and checks[VTR].status is BELOW


# --- the shown figure is the truncated one, and the flag follows what is shown ------------------------------------------------


def test_64999_over_100000_is_shown_as_6499_and_flagged_against_65() -> None:
    check = _check(quality_inputs(measurable_impressions=100_000, viewable_impressions=64_999), VIEWABILITY)

    assert (check.value_pct, check.status) == (Decimal("64.99"), BELOW)


def test_a_figure_of_65_exactly_is_not_flagged() -> None:
    check = _check(quality_inputs(measurable_impressions=100_000, viewable_impressions=65_000), VIEWABILITY)

    assert (check.value_pct, check.status) == (Decimal("65.00"), MET)


def test_the_value_is_truncated_never_rounded() -> None:
    # The exact ratio of 649,999 over 1,000,000 is 64.9999: rounded it would read 65.00 and meet the threshold.
    check = _check(
        quality_inputs(impressions=1_000_000, measurable_impressions=1_000_000, viewable_impressions=649_999), VIEWABILITY,
    )

    assert (check.value_pct, check.status) == (Decimal("64.99"), BELOW)


def test_a_threshold_equal_to_the_truncated_value_is_met_even_when_the_exact_ratio_is_above() -> None:
    check = _check(
        quality_inputs(measurable_impressions=100_000, viewable_impressions=64_999), VIEWABILITY,
        resolved_thresholds=thresholds(viewability="64.99"),
    )

    assert (check.value_pct, check.status) == (Decimal("64.99"), MET)


def test_the_value_has_two_decimals_and_is_a_decimal() -> None:
    check = _check(quality_inputs(impressions=100_000, clicks=400), CTR)

    assert check.value_pct == Decimal("0.40")
    assert isinstance(check.value_pct, Decimal) and check.value_pct.as_tuple().exponent == -2
    assert isinstance(check.threshold.value, Decimal)


def test_a_value_shown_below_its_threshold_is_exactly_a_flagged_check_over_random_counts() -> None:
    generator = random.Random(20261202)
    for _ in range(20_000):
        impressions = generator.choice([5_000, 5_001, 9_999, 100_000, generator.randint(5_000, 3_000_000)])
        clicks = generator.randint(0, impressions // generator.choice([1, 10, 50, 250]))
        threshold = Decimal(generator.randint(0, 10_000)) / 100
        # Ties on purpose: the exact ratio sits on a hundredth of a point now and then.
        if generator.random() < 0.3:
            clicks = int(Fraction(impressions) * Fraction(threshold) / 100)
        check = _check(
            quality_inputs(impressions=impressions, clicks=clicks), CTR, resolved_thresholds=thresholds(ctr=str(threshold)),
        )
        exact = Fraction(clicks * 100, impressions)
        assert check.value_pct is not None
        assert (check.status is BELOW) == (check.value_pct < threshold) == (exact < Fraction(threshold))
        assert Fraction(check.value_pct) <= exact < Fraction(check.value_pct) + Fraction(1, 100)


# --- where the threshold comes from --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("source", list(SettingSource))
def test_each_check_carries_the_threshold_applied_and_the_level_that_gave_it(source: SettingSource) -> None:
    inputs = quality_inputs(threshold_kind=FormatKind.VIDEO)

    checks = evaluate_quality(inputs, thresholds(ctr="0.55", viewability="61.50", vtr="72.25", source=source), False)

    assert [(c.metric, c.threshold.value, c.threshold.source) for c in checks] == [
        (CTR, Decimal("0.55"), source), (VIEWABILITY, Decimal("61.50"), source), (VTR, Decimal("72.25"), source),
    ]


def test_every_metric_carries_its_own_source() -> None:
    mixed = {
        CTR: resolved("0.40", SettingSource.LINE), VIEWABILITY: resolved("65.00", SettingSource.CAMPAIGN),
        VTR: resolved("75.00", SettingSource.DEFAULT),
    }

    checks = evaluate_quality(quality_inputs(threshold_kind=FormatKind.VIDEO), mixed, False)

    assert [c.threshold.source for c in checks] == [SettingSource.LINE, SettingSource.CAMPAIGN, SettingSource.DEFAULT]


def test_the_threshold_of_a_check_that_is_not_evaluated_is_still_shown() -> None:
    check = _check(quality_inputs(impressions=4_999), CTR, resolved_thresholds=thresholds(ctr="0.70", source=SettingSource.LINE))

    assert (check.status, check.threshold) == (INSUFFICIENT, resolved("0.70", SettingSource.LINE))


# --- the shape of the domain: immutable, no default, no float ---------------------------------------------------------------------


@pytest.mark.parametrize("model", [QualityInputs, QualityCheck])
def test_the_inputs_and_the_check_carry_no_default(model: type) -> None:
    assert all(
        field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
        for field in dataclasses.fields(model)
    )


def test_the_inputs_and_the_check_are_immutable() -> None:
    inputs, check = quality_inputs(), _check(quality_inputs(), CTR)

    with pytest.raises(dataclasses.FrozenInstanceError):
        inputs.clicks = 1  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        check.status = MET  # type: ignore[misc]


def test_evaluate_quality_takes_no_default_argument() -> None:
    assert all(p.default is inspect.Parameter.empty for p in inspect.signature(evaluate_quality).parameters.values())


def test_the_quality_statuses_are_the_four_the_daily_status_exposes() -> None:
    assert {status.value for status in QualityStatus} == {
        "below_threshold", "met", "insufficient_volume", "no_measurement_data",
    }
