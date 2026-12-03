from collections.abc import Callable, Mapping
from datetime import date, timedelta

from app.domain.entities.campaign_status import CampaignStatusRow, FlightDeliveryFigures
from app.domain.repositories.alert_settings_repository import AlertSettingsRepository
from app.domain.repositories.campaign_status_repository import CampaignStatusRepository
from app.domain.services.alert_settings import resolve_setting
from app.domain.services.carryover import delivery_target
from app.domain.services.missing_data import has_missing_data
from app.domain.services.pacing import calculate_pacing, pacing_flag
from app.domain.services.quality import QualityInputs, QualityStatus, evaluate_quality
from app.domain.value_objects.alert_settings import (
    AlertSettings,
    FormatKind,
    QualityMetric,
    ResolvedSetting,
    threshold_kind,
)


class CampaignStatusService:
    def __init__(
        self, repository: CampaignStatusRepository, today: Callable[[], date], alert_settings: AlertSettingsRepository
    ) -> None:
        self._repository = repository
        self._today = today
        self._alert_settings = alert_settings

    def list_status(self) -> list[CampaignStatusRow]:
        """One row per running flight of an active campaign, rows with any flag (pacing, missing data or quality)
        first, then agency, campaign, line."""
        today = self._today()
        day_before = today - timedelta(days=1)
        settings = self._alert_settings.current()
        rows = [
            self._to_row(figures, day_before, has_missing_data(figures.campaign_latest_delivery_date, today), settings)
            for figures in self._repository.list_running_flights(day_before)
        ]
        return sorted(rows, key=lambda r: (
            not (r.pacing_flag or r.missing_data_flag or r.quality_flag), r.agency_name, r.campaign_name, r.line_number,
        ))

    @staticmethod
    def _to_row(
        figures: FlightDeliveryFigures, day_before: date, missing_data_flag: bool, settings: AlertSettings
    ) -> CampaignStatusRow:
        # The pacing and the ratio are measured against what the flight has to deliver: its contracted volume plus the
        # volume carried to it, whether or not that volume is billable.
        target = delivery_target(figures.contracted_impressions, figures.carryover)
        pacing = calculate_pacing(target, figures.flight_start, figures.flight_end, day_before, figures.delivered)
        ratio = float(figures.delivered) / target if target else None
        measurement_campaign = settings.measurement_by_campaign.get(figures.campaign_id, False)
        kind = threshold_kind(figures.channel_name, figures.format_kind)
        checks = evaluate_quality(
            QualityInputs(
                channel_name=figures.channel_name, threshold_kind=kind, impressions=figures.delivered_impressions,
                clicks=figures.clicks, measurable_impressions=figures.measurable_impressions,
                viewable_impressions=figures.viewable_impressions, video_completions=figures.video_completions,
                inconsistent_measurement_days=figures.inconsistent_measurement_days,
            ),
            _thresholds(figures, kind, settings), measurement_campaign,
        )
        return CampaignStatusRow(
            campaign_id=figures.campaign_id, campaign_name=figures.campaign_name, agency_id=figures.agency_id,
            agency_name=figures.agency_name, line_number=figures.line_number,
            campaign_period_id=figures.campaign_period_id, period_year=figures.period_year,
            period_month=figures.period_month, flight_start=figures.flight_start, flight_end=figures.flight_end,
            contracted_impressions=figures.contracted_impressions, delivery_metric=figures.delivery_metric,
            delivered=figures.delivered, delivered_impressions=figures.delivered_impressions,
            delivery_ratio=ratio, pacing=pacing, pacing_flag=pacing_flag(pacing, figures.volume_commitment),
            missing_data_flag=missing_data_flag, volume_commitment=figures.volume_commitment,
            carryover=figures.carryover, delivery_target=target, flight_id=figures.flight_id,
            measurement_campaign=measurement_campaign, quality_checks=checks,
            quality_flag=any(check.status is QualityStatus.BELOW_THRESHOLD for check in checks),
        )


def _thresholds(
    figures: FlightDeliveryFigures, kind: FormatKind, settings: AlertSettings
) -> Mapping[QualityMetric, ResolvedSetting | None]:
    """The threshold of every metric for the line: its own, else its campaign's for the kind, else the default."""
    return {
        metric: resolve_setting(
            settings.thresholds_by_line.get((figures.campaign_line_id, metric)),
            settings.thresholds_by_campaign.get((figures.campaign_id, kind, metric)),
            settings.default_threshold(kind, metric),
        )
        for metric in QualityMetric
    }
