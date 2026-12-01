from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from decimal import Decimal
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.repositories.alert_settings_repository import AlertSettingsRepository
from app.domain.services.alert_settings import row_in_force
from app.domain.value_objects.alert_settings import (
    AlertSettings,
    ChannelFamily,
    FormatKind,
    QualityMetric,
    SettingValue,
)
from app.infrastructure.persistence.models.alert_settings import (
    CampaignMeasurementSettingRecord,
    QualityThresholdSettingRecord,
    TargetMarginSettingRecord,
)

Key = TypeVar("Key", bound=Hashable)


def _in_force(rows: Iterable[tuple[Key, SettingValue]]) -> dict[Key, SettingValue]:
    """The row in force of each key: the one with the highest id (`row_in_force`), whatever the order read."""
    by_key: dict[Key, list[SettingValue]] = defaultdict(list)
    for key, value in rows:
        by_key[key].append(value)
    in_force = {key: row_in_force(values) for key, values in by_key.items()}
    return {key: value for key, value in in_force.items() if value is not None}


def _defaults(rows: Mapping[Key, SettingValue]) -> dict[Key, Decimal]:
    """A default always has a value: the database refuses one without."""
    values: dict[Key, Decimal] = {}
    for key, row in rows.items():
        assert row.value is not None
        values[key] = row.value
    return values


class SqlAlchemyAlertSettingsRepository(AlertSettingsRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def current(self) -> AlertSettings:
        margins = self._session.execute(select(
            TargetMarginSettingRecord.id, TargetMarginSettingRecord.level, TargetMarginSettingRecord.channel_family,
            TargetMarginSettingRecord.campaign_id, TargetMarginSettingRecord.campaign_line_id,
            TargetMarginSettingRecord.target_margin_pct,
        )).all()
        thresholds = self._session.execute(select(
            QualityThresholdSettingRecord.id, QualityThresholdSettingRecord.level,
            QualityThresholdSettingRecord.format_kind, QualityThresholdSettingRecord.metric,
            QualityThresholdSettingRecord.campaign_id, QualityThresholdSettingRecord.campaign_line_id,
            QualityThresholdSettingRecord.threshold_pct,
        )).all()
        flags = self._session.execute(select(
            CampaignMeasurementSettingRecord.id, CampaignMeasurementSettingRecord.campaign_id,
            CampaignMeasurementSettingRecord.measurement,
        )).all()
        measurement = _in_force(
            (campaign_id, SettingValue(value=None, setting_id=row_id)) for row_id, campaign_id, _ in flags
        )
        flag_of = {row_id: flag for row_id, _, flag in flags}
        return AlertSettings(
            target_margins_by_line=_in_force(
                (row.campaign_line_id, SettingValue(row.target_margin_pct, row.id)) for row in margins
                if row.level == "line"
            ),
            target_margins_by_campaign=_in_force(
                (row.campaign_id, SettingValue(row.target_margin_pct, row.id)) for row in margins
                if row.level == "campaign"
            ),
            target_margins_by_family=_defaults(_in_force(
                (ChannelFamily(row.channel_family), SettingValue(row.target_margin_pct, row.id)) for row in margins
                if row.level == "default"
            )),
            thresholds_by_line=_in_force(
                ((row.campaign_line_id, QualityMetric(row.metric)), SettingValue(row.threshold_pct, row.id))
                for row in thresholds if row.level == "line"
            ),
            thresholds_by_campaign=_in_force(
                ((row.campaign_id, FormatKind(row.format_kind), QualityMetric(row.metric)),
                 SettingValue(row.threshold_pct, row.id))
                for row in thresholds if row.level == "campaign"
            ),
            thresholds_by_kind=_defaults(_in_force(
                ((FormatKind(row.format_kind), QualityMetric(row.metric)), SettingValue(row.threshold_pct, row.id))
                for row in thresholds if row.level == "default"
            )),
            measurement_by_campaign={
                campaign_id: flag_of[row.setting_id] for campaign_id, row in measurement.items()
            },
        )
