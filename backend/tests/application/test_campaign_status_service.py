"""Pacing, the missing-data flag and the ordering of the daily status, over figures from a fake repository."""

from datetime import date
from decimal import Decimal

from app.application.services.campaign_status_service import CampaignStatusService
from app.domain.entities.campaign_status import CampaignStatusRow, FlightDeliveryFigures
from app.domain.repositories.alert_settings_repository import AlertSettingsRepository
from app.domain.repositories.campaign_status_repository import CampaignStatusRepository
from app.domain.services.pacing import PacingStatus
from app.domain.services.quality import QualityStatus
from app.domain.value_objects.alert_settings import (
    AlertSettings,
    FormatKind,
    QualityMetric,
    SettingSource,
    SettingValue,
)
from app.domain.value_objects.volume_commitment import VolumeCommitment
from tests.fixtures.alert_settings import INITIAL_ALERT_SETTINGS, alert_settings

TODAY = date(2026, 8, 11)  # D; D-1 is 10 August


class FakeStatusRepository(CampaignStatusRepository):
    def __init__(self, figures: list[FlightDeliveryFigures]) -> None:
        self._figures = figures
        self.requested_as_of: date | None = None

    def list_running_flights(self, as_of: date) -> list[FlightDeliveryFigures]:
        self.requested_as_of = as_of
        return self._figures


def _figures(
    *,
    campaign_id: int = 1,
    campaign_name: str = "Campaign",
    agency_name: str = "Agency",
    line_number: int = 1,
    contracted: int = 3_100,
    delivered: int = 1_000,
    latest: date | None = date(2026, 8, 10),
    delivery_metric: str = "impressions",
    delivered_volume: Decimal | None = None,
    volume_commitment: VolumeCommitment = VolumeCommitment.COMMITTED,
    carryover: int = 0,
    flight_id: int = 1,
    channel_name: str = "Directo",
    format_kind: FormatKind = FormatKind.DISPLAY,
    clicks: int = 0,
    measurable_impressions: int = 0,
    viewable_impressions: int = 0,
    video_completions: int = 0,
    inconsistent_measurement_days: int = 0,
) -> FlightDeliveryFigures:
    # A 31-day flight, 10 days elapsed at D-1: 1_000 impressions are expected.
    return FlightDeliveryFigures(
        campaign_id=campaign_id, campaign_name=campaign_name, agency_id=1, agency_name=agency_name,
        line_number=line_number, campaign_period_id=1, period_year=2026, period_month=8,
        flight_start=date(2026, 8, 1), flight_end=date(2026, 8, 31), contracted_impressions=contracted,
        delivery_metric=delivery_metric,
        delivered=Decimal(delivered) if delivered_volume is None else delivered_volume,
        delivered_impressions=delivered, campaign_latest_delivery_date=latest, volume_commitment=volume_commitment,
        carryover=carryover, flight_id=flight_id, campaign_line_id=line_number, channel_name=channel_name,
        format_kind=format_kind, clicks=clicks, measurable_impressions=measurable_impressions,
        viewable_impressions=viewable_impressions, video_completions=video_completions,
        inconsistent_measurement_days=inconsistent_measurement_days,
    )


def _rows(*figures: FlightDeliveryFigures):
    repository = FakeStatusRepository(list(figures))
    rows = CampaignStatusService(
        repository, today=lambda: TODAY, alert_settings=FakeSettingsRepository(INITIAL_ALERT_SETTINGS)
    ).list_status()
    assert repository.requested_as_of == date(2026, 8, 10)
    return rows


def test_a_row_carries_contracted_delivered_ratio_and_pacing():
    [row] = _rows(_figures(contracted=3_100, delivered=1_000))

    assert (row.contracted_impressions, row.delivered_impressions) == (3_100, 1_000)
    assert row.delivery_ratio == 1_000 / 3_100
    assert row.pacing.expected_impressions == 1_000
    assert row.pacing.deviation == 0
    assert row.pacing.days_remaining == 21
    assert row.pacing_flag is False


# --- The pacing uses the delivery target: the contracted volume plus the carry-over (campaign/daily-status) -----------


def test_the_pacing_expects_the_delivery_target_not_the_contracted_volume() -> None:
    # 3,100 contracted + 3,100 carried in = 6,200 to deliver over 31 days: 2,000 expected after 10 days.
    [row] = _rows(_figures(contracted=3_100, carryover=3_100, delivered=1_900))

    assert row.pacing.expected_impressions == 2_000
    assert row.pacing.deviation == Decimal("-0.05")
    assert row.pacing_flag is False


def test_the_same_delivery_without_the_carry_over_is_far_ahead_and_flagged() -> None:
    [row] = _rows(_figures(contracted=3_100, carryover=0, delivered=1_900))

    assert row.pacing.expected_impressions == 1_000
    assert row.pacing.status is PacingStatus.OVER_DELIVERING
    assert row.pacing_flag is True


def test_a_carry_over_makes_a_flight_that_paced_well_fall_behind() -> None:
    [row] = _rows(_figures(contracted=3_100, carryover=3_100, delivered=1_000))

    assert row.pacing.status is PacingStatus.UNDER_DELIVERING
    assert row.pacing_flag is True


def test_the_ratio_is_the_delivered_volume_over_the_delivery_target() -> None:
    [row] = _rows(_figures(contracted=3_100, carryover=3_100, delivered=1_550))

    assert row.delivery_ratio == 1_550 / 6_200


def test_a_row_carries_the_flight_the_carry_over_and_the_delivery_target_and_keeps_the_contracted_volume() -> None:
    [row] = _rows(_figures(contracted=3_100, carryover=900, flight_id=42))

    assert (row.flight_id, row.contracted_impressions, row.carryover, row.delivery_target) == (42, 3_100, 900, 4_000)


def test_a_flight_without_a_carry_over_has_a_delivery_target_equal_to_its_contracted_volume() -> None:
    [row] = _rows(_figures(contracted=3_100))

    assert (row.carryover, row.delivery_target) == (0, 3_100)


def test_a_target_flight_with_a_carry_over_is_flagged_only_below_its_delivery_target() -> None:
    ahead = _figures(contracted=3_100, carryover=3_100, delivered=2_500, volume_commitment=VolumeCommitment.TARGET)
    behind = _figures(contracted=3_100, carryover=3_100, delivered=1_000, volume_commitment=VolumeCommitment.TARGET)

    [over] = _rows(ahead)
    [under] = _rows(behind)

    assert (over.pacing.status, over.pacing_flag) == (PacingStatus.OVER_DELIVERING, False)
    assert (under.pacing.status, under.pacing_flag) == (PacingStatus.UNDER_DELIVERING, True)


def test_a_flight_far_behind_what_is_expected_raises_the_pacing_flag():
    [row] = _rows(_figures(delivered=0))

    assert row.pacing.status is PacingStatus.UNDER_DELIVERING
    assert row.pacing_flag is True


def test_a_flight_far_ahead_raises_the_pacing_flag():
    [row] = _rows(_figures(delivered=2_000))

    assert row.pacing.status is PacingStatus.OVER_DELIVERING
    assert row.pacing_flag is True


def test_the_missing_data_flag_is_raised_when_the_latest_delivery_predates_d_minus_1():
    [row] = _rows(_figures(latest=date(2026, 8, 9)))

    assert row.missing_data_flag is True


def test_the_missing_data_flag_is_not_raised_with_delivery_on_d_minus_1():
    [row] = _rows(_figures(latest=date(2026, 8, 10)))

    assert row.missing_data_flag is False


def test_a_campaign_with_no_delivery_at_all_is_flagged():
    [row] = _rows(_figures(latest=None, delivered=0))

    assert row.missing_data_flag is True


def test_rows_with_any_flag_come_first_then_agency_campaign_and_line():
    rows = _rows(
        _figures(campaign_id=1, campaign_name="B ok", agency_name="Alpha"),
        _figures(campaign_id=2, campaign_name="A ok", agency_name="Beta"),
        _figures(campaign_id=3, campaign_name="Z missing", agency_name="Beta", latest=None),
        _figures(campaign_id=4, campaign_name="C pacing", agency_name="Alpha", delivered=0),
        _figures(campaign_id=4, campaign_name="C pacing", agency_name="Alpha", delivered=0, line_number=2),
        _figures(campaign_id=1, campaign_name="B ok", agency_name="Alpha", line_number=2),
    )

    assert [(r.campaign_name, r.line_number) for r in rows] == [
        ("C pacing", 1), ("C pacing", 2), ("Z missing", 1),   # flagged: agency Alpha before Beta
        ("B ok", 1), ("B ok", 2), ("A ok", 1),                # not flagged: Alpha before Beta
    ]


def test_a_dooh_row_carries_its_ots_and_its_impressions_and_the_ratio_is_on_the_ots() -> None:
    [row] = _rows(_figures(
        contracted=300_000, delivered=4_800, delivered_volume=Decimal("95000.7500"), delivery_metric="ots",
    ))

    assert row.delivered == Decimal("95000.7500")
    assert row.delivered_impressions == 4_800
    assert row.delivery_metric == "ots"
    assert row.delivery_ratio == float(Decimal("95000.7500")) / 300_000


def test_a_ctv_row_carries_its_impressions_in_both_figures() -> None:
    [row] = _rows(_figures(contracted=3_100, delivered=1_000, delivery_metric="impressions"))

    assert row.delivered == Decimal(1_000) and row.delivered_impressions == 1_000
    assert row.delivery_metric == "impressions"


def test_a_dooh_flight_with_impressions_but_no_ots_is_under_delivering() -> None:
    [row] = _rows(_figures(contracted=3_100, delivered=4_800, delivered_volume=Decimal(0), delivery_metric="ots"))

    assert row.pacing.status is PacingStatus.UNDER_DELIVERING
    assert row.pacing_flag is True


def test_a_dooh_flight_on_pace_in_ots_is_not_flagged_whatever_its_impressions() -> None:
    [row] = _rows(_figures(
        contracted=3_100, delivered=12, delivered_volume=Decimal("1000.0000"), delivery_metric="ots",
    ))

    assert row.pacing.deviation == 0
    assert row.pacing_flag is False


# --- The pacing flag by commitment: a target line may deliver above its target ---------------------------------------

def test_a_target_row_above_its_target_reports_over_delivery_without_a_flag_and_names_its_commitment() -> None:
    [row] = _rows(_figures(delivered=1_200, volume_commitment=VolumeCommitment.TARGET))

    assert row.volume_commitment is VolumeCommitment.TARGET
    assert (row.pacing.deviation, row.pacing.status) == (Decimal("0.2"), PacingStatus.OVER_DELIVERING)
    assert row.pacing_flag is False


def test_a_target_row_below_its_target_is_flagged() -> None:
    [row] = _rows(_figures(delivered=850, volume_commitment=VolumeCommitment.TARGET))

    assert row.pacing_flag is True


def test_a_committed_row_above_its_volume_is_still_flagged_and_names_its_commitment() -> None:
    [row] = _rows(_figures(delivered=1_200))

    assert row.volume_commitment is VolumeCommitment.COMMITTED
    assert row.pacing_flag is True


def test_a_target_row_above_its_target_does_not_sort_among_the_flagged_rows() -> None:
    # Agencies A, B and C: the target row of A at +20 % sorts after the flagged committed row of C.
    rows = _rows(
        _figures(campaign_id=1, agency_name="A", delivered=1_200, volume_commitment=VolumeCommitment.TARGET),
        _figures(campaign_id=2, agency_name="B", delivered=1_000),
        _figures(campaign_id=3, agency_name="C", delivered=1_200),
    )

    assert [(row.agency_name, row.pacing_flag) for row in rows] == [("C", True), ("A", False), ("B", False)]


# --- the quality checks of a row (campaign/daily-status, campaign/quality-alerts) --------------------------------------------


class FakeSettingsRepository(AlertSettingsRepository):
    def __init__(self, settings: AlertSettings) -> None:
        self._settings = settings
        self.reads = 0

    def current(self) -> AlertSettings:
        self.reads += 1
        return self._settings


def _quality_rows(settings: AlertSettings, *figures: FlightDeliveryFigures) -> list[CampaignStatusRow]:
    repository = FakeStatusRepository(list(figures))
    return CampaignStatusService(
        repository, today=lambda: TODAY, alert_settings=FakeSettingsRepository(settings)
    ).list_status()


def _checks(row: CampaignStatusRow) -> dict[QualityMetric, tuple[QualityStatus, Decimal | None, Decimal, SettingSource, int]]:
    return {c.metric: (c.status, c.value_pct, c.threshold.value, c.threshold.source, c.denominator) for c in row.quality_checks}


def test_a_display_row_carries_its_ctr_and_viewability_checks_and_a_low_ctr_raises_the_quality_flag() -> None:
    [row] = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(delivered=120_000, clicks=420, measurable_impressions=100_000, viewable_impressions=70_000),
    )

    assert _checks(row) == {
        QualityMetric.CTR: (QualityStatus.BELOW_THRESHOLD, Decimal("0.35"), Decimal("0.40"), SettingSource.DEFAULT, 120_000),
        QualityMetric.VIEWABILITY: (QualityStatus.MET, Decimal("70.00"), Decimal("65.00"), SettingSource.DEFAULT, 100_000),
    }
    assert row.quality_flag is True
    assert row.measurement_campaign is False


def test_a_row_with_every_check_met_or_not_evaluated_raises_no_quality_flag() -> None:
    [met, thin] = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(line_number=1, delivered=120_000, clicks=600, measurable_impressions=100_000, viewable_impressions=70_000),
        _figures(line_number=2, delivered=4_999, clicks=0),
    )

    assert (met.quality_flag, thin.quality_flag) == (False, False)
    assert _checks(thin)[QualityMetric.CTR][0] is QualityStatus.INSUFFICIENT_VOLUME


def test_a_ctv_row_carries_only_its_vtr_with_the_video_threshold_whatever_its_format() -> None:
    [row] = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(channel_name="CTV", format_kind=FormatKind.DISPLAY, delivered=50_000, video_completions=37_000),
    )

    assert _checks(row) == {
        QualityMetric.VTR: (QualityStatus.BELOW_THRESHOLD, Decimal("74.00"), Decimal("75.00"), SettingSource.DEFAULT, 50_000),
    }
    assert row.quality_flag is True


def test_a_video_format_on_a_display_channel_adds_the_vtr_and_takes_the_video_defaults() -> None:
    [row] = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(channel_name="Deal", format_kind=FormatKind.VIDEO, delivered=50_000, clicks=60, video_completions=40_000,
                 measurable_impressions=50_000, viewable_impressions=40_000),
    )

    checks = _checks(row)
    assert set(checks) == {QualityMetric.CTR, QualityMetric.VIEWABILITY, QualityMetric.VTR}
    assert checks[QualityMetric.CTR][2] == Decimal("0.10")   # the video default, not the display one


def test_a_dooh_row_and_a_row_of_a_measurement_campaign_carry_no_checks_and_no_flag() -> None:
    dooh, measured = _quality_rows(
        alert_settings(measurement_by_campaign={2: True}),
        _figures(campaign_id=1, channel_name="DOOH", delivered=50_000, clicks=1),
        _figures(campaign_id=2, campaign_name="Measured", delivered=50_000, clicks=1),
    )

    assert (dooh.quality_checks, dooh.quality_flag, dooh.measurement_campaign) == ((), False, False)
    assert (measured.quality_checks, measured.quality_flag, measured.measurement_campaign) == ((), False, True)


def test_the_threshold_of_a_campaign_shows_its_source_and_the_line_prevails_over_it() -> None:
    settings = alert_settings(
        thresholds_by_campaign={(1, FormatKind.DISPLAY, QualityMetric.CTR): SettingValue(Decimal("0.55"), 10)},
        thresholds_by_line={(2, QualityMetric.CTR): SettingValue(Decimal("0.30"), 11)},
    )

    campaign_row, line_row = _quality_rows(
        settings, _figures(line_number=1, delivered=100_000, clicks=500), _figures(line_number=2, delivered=100_000, clicks=500),
    )

    assert _checks(campaign_row)[QualityMetric.CTR][2:4] == (Decimal("0.55"), SettingSource.CAMPAIGN)
    assert _checks(line_row)[QualityMetric.CTR][2:4] == (Decimal("0.30"), SettingSource.LINE)
    assert campaign_row.quality_flag is True and line_row.quality_flag is False


def test_a_campaign_threshold_of_the_video_kind_applies_to_the_video_lines_and_not_to_the_display_ones() -> None:
    settings = alert_settings(
        thresholds_by_campaign={(1, FormatKind.VIDEO, QualityMetric.CTR): SettingValue(Decimal("0.15"), 20)},
    )

    video_row, display_row = _quality_rows(
        settings,
        _figures(line_number=1, channel_name="Deal", format_kind=FormatKind.VIDEO, delivered=100_000, clicks=200),
        _figures(line_number=2, channel_name="Deal", format_kind=FormatKind.DISPLAY, delivered=100_000, clicks=200),
    )

    assert _checks(video_row)[QualityMetric.CTR][2:4] == (Decimal("0.15"), SettingSource.CAMPAIGN)
    assert _checks(display_row)[QualityMetric.CTR][2:4] == (Decimal("0.40"), SettingSource.DEFAULT)


def test_a_campaign_threshold_of_the_video_kind_applies_to_a_ctv_line_whatever_its_format() -> None:
    settings = alert_settings(
        thresholds_by_campaign={(1, FormatKind.VIDEO, QualityMetric.VTR): SettingValue(Decimal("60.00"), 21)},
    )

    [row] = _quality_rows(
        settings, _figures(channel_name="CTV", format_kind=FormatKind.DISPLAY, delivered=50_000, video_completions=33_000),
    )

    assert _checks(row)[QualityMetric.VTR] == (QualityStatus.MET, Decimal("66.00"), Decimal("60.00"), SettingSource.CAMPAIGN, 50_000)


def test_a_threshold_inherited_back_is_the_default_again() -> None:
    settings = alert_settings(thresholds_by_line={(1, QualityMetric.CTR): SettingValue(None, 12)})

    [row] = _quality_rows(settings, _figures(delivered=100_000, clicks=500))

    assert _checks(row)[QualityMetric.CTR][2:4] == (Decimal("0.40"), SettingSource.DEFAULT)


def test_a_metric_without_a_threshold_is_not_checked() -> None:
    [row] = _quality_rows(
        alert_settings(thresholds_by_kind={(FormatKind.DISPLAY, QualityMetric.CTR): Decimal("0.40")}),
        _figures(delivered=100_000, clicks=500, measurable_impressions=100_000, viewable_impressions=70_000),
    )

    assert set(_checks(row)) == {QualityMetric.CTR}


def test_a_flight_with_an_old_equativ_day_reads_no_measurement_data_for_its_viewability_and_still_its_ctr() -> None:
    [row] = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(channel_name="Deal", delivered=60_000, clicks=300, measurable_impressions=0, viewable_impressions=3_000,
                 inconsistent_measurement_days=1),
    )

    checks = _checks(row)
    assert checks[QualityMetric.VIEWABILITY][:2] == (QualityStatus.NO_MEASUREMENT_DATA, None)
    assert checks[QualityMetric.CTR][:2] == (QualityStatus.MET, Decimal("0.50"))
    assert row.quality_flag is False


def test_the_settings_are_read_once_for_the_whole_status() -> None:
    settings = FakeSettingsRepository(INITIAL_ALERT_SETTINGS)

    CampaignStatusService(
        FakeStatusRepository([_figures(line_number=n) for n in (1, 2, 3)]), today=lambda: TODAY, alert_settings=settings
    ).list_status()

    assert settings.reads == 1


def _on_pace(*, agency_name: str, campaign_name: str, clicks: int) -> FlightDeliveryFigures:
    # 15,500 contracted over a 31-day flight, 10 days elapsed: 5,000 are expected and 5,000 delivered, so no pacing flag;
    # delivery up to D-1 is recent, so no missing-data flag either.
    return _figures(
        agency_name=agency_name, campaign_name=campaign_name, contracted=15_500, delivered=5_000, clicks=clicks,
        latest=date(2026, 8, 10),
    )


def test_a_row_with_only_a_quality_warning_comes_before_every_row_with_no_flag() -> None:
    first, second, third = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _on_pace(agency_name="A agency", campaign_name="Quiet", clicks=50),
        _on_pace(agency_name="Z agency", campaign_name="Low CTR", clicks=0),
        _on_pace(agency_name="B agency", campaign_name="Also quiet", clicks=50),
    )

    assert [(r.campaign_name, r.quality_flag, r.pacing_flag, r.missing_data_flag) for r in (first, second, third)] == [
        ("Low CTR", True, False, False), ("Quiet", False, False, False), ("Also quiet", False, False, False),
    ]


def test_the_flags_of_pacing_missing_data_and_quality_all_put_a_row_first() -> None:
    rows = _quality_rows(
        INITIAL_ALERT_SETTINGS,
        _figures(agency_name="A agency", campaign_name="None", delivered=1_000),
        _figures(agency_name="B agency", campaign_name="Pacing", delivered=100),
        _figures(agency_name="C agency", campaign_name="Missing", delivered=1_000, latest=None),
    )

    assert [r.campaign_name for r in rows] == ["Pacing", "Missing", "None"]
