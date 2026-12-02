from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import TypeVar

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.domain.repositories.alert_settings_repository import AlertSettingsRepository, AlertSettingsTransaction
from app.domain.services.alert_settings import row_in_force
from app.domain.value_objects.alert_setting_entries import (
    LineInfo,
    MeasurementEntry,
    TargetMarginEntry,
    ThresholdEntry,
)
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
from app.infrastructure.persistence.models.campaign import CampaignLineRecord, CampaignRecord
from app.infrastructure.persistence.models.masters import ChannelRecord, FormatRecord

Key = TypeVar("Key", bound=Hashable)
_Record = TypeVar("_Record", TargetMarginSettingRecord, QualityThresholdSettingRecord, CampaignMeasurementSettingRecord)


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


def _margin_entry(record: TargetMarginSettingRecord) -> TargetMarginEntry:
    return TargetMarginEntry(
        entry_id=record.id,
        channel_family=None if record.channel_family is None else ChannelFamily(record.channel_family),
        campaign_id=record.campaign_id, campaign_line_id=record.campaign_line_id, value=record.target_margin_pct,
        created_by=record.created_by, created_at=record.created_at,
    )


def _threshold_entry(record: QualityThresholdSettingRecord) -> ThresholdEntry:
    return ThresholdEntry(
        entry_id=record.id, format_kind=None if record.format_kind is None else FormatKind(record.format_kind),
        metric=QualityMetric(record.metric), campaign_id=record.campaign_id,
        campaign_line_id=record.campaign_line_id, value=record.threshold_pct, created_by=record.created_by,
        created_at=record.created_at,
    )


def _measurement_entry(record: CampaignMeasurementSettingRecord) -> MeasurementEntry:
    return MeasurementEntry(
        entry_id=record.id, campaign_id=record.campaign_id, measurement=record.measurement,
        created_by=record.created_by, created_at=record.created_at,
    )


class SqlAlchemyAlertSettingsTransaction(AlertSettingsTransaction):
    """One database transaction on the caller's session. Every write is an insert: the tables are append-only."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def campaign_exists(self, campaign_id: int) -> bool:
        return self._session.scalar(select(exists().where(CampaignRecord.id == campaign_id))) is True

    def campaign_lines(self, campaign_id: int) -> list[LineInfo]:
        rows = self._session.execute(
            select(CampaignLineRecord.id, CampaignLineRecord.line_number, ChannelRecord.name, FormatRecord.kind)
            .join(ChannelRecord, ChannelRecord.id == CampaignLineRecord.channel_id)
            .join(FormatRecord, FormatRecord.id == CampaignLineRecord.format_id)
            .where(CampaignLineRecord.campaign_id == campaign_id)
            .order_by(CampaignLineRecord.line_number, CampaignLineRecord.id)
        )
        return [
            LineInfo(campaign_line_id=line_id, line_number=number, channel_name=channel, format_kind=FormatKind(kind))
            for line_id, number, channel, kind in rows
        ]

    def _add(self, record: _Record) -> _Record:
        self._session.add(record)
        self._session.flush()
        return record

    def add_default_target_margin(
        self, channel_family: ChannelFamily, value: Decimal, user_id: int, at: datetime
    ) -> TargetMarginEntry:
        return _margin_entry(self._add(TargetMarginSettingRecord(
            level="default", channel_family=channel_family.value, target_margin_pct=value, created_by=user_id,
            created_at=at,
        )))

    def add_default_threshold(
        self, format_kind: FormatKind, metric: QualityMetric, value: Decimal, user_id: int, at: datetime
    ) -> ThresholdEntry:
        return _threshold_entry(self._add(QualityThresholdSettingRecord(
            level="default", format_kind=format_kind.value, metric=metric.value, threshold_pct=value,
            created_by=user_id, created_at=at,
        )))

    def add_target_margin(
        self, campaign_id: int, campaign_line_id: int | None, value: Decimal | None, user_id: int, at: datetime
    ) -> TargetMarginEntry:
        line = campaign_line_id is not None
        return _margin_entry(self._add(TargetMarginSettingRecord(
            level="line" if line else "campaign", campaign_id=None if line else campaign_id,
            campaign_line_id=campaign_line_id, target_margin_pct=value, created_by=user_id, created_at=at,
        )))

    def add_threshold(
        self, campaign_id: int, campaign_line_id: int | None, format_kind: FormatKind | None, metric: QualityMetric,
        value: Decimal | None, user_id: int, at: datetime,
    ) -> ThresholdEntry:
        line = campaign_line_id is not None
        return _threshold_entry(self._add(QualityThresholdSettingRecord(
            level="line" if line else "campaign", campaign_id=None if line else campaign_id,
            campaign_line_id=campaign_line_id, format_kind=None if line or format_kind is None else format_kind.value,
            metric=metric.value, threshold_pct=value, created_by=user_id, created_at=at,
        )))

    def add_measurement(self, campaign_id: int, measurement: bool, user_id: int, at: datetime) -> MeasurementEntry:
        return _measurement_entry(self._add(CampaignMeasurementSettingRecord(
            campaign_id=campaign_id, measurement=measurement, created_by=user_id, created_at=at,
        )))

    def default_target_margins(self) -> list[TargetMarginEntry]:
        return [_margin_entry(record) for record in self._session.scalars(
            select(TargetMarginSettingRecord).where(TargetMarginSettingRecord.level == "default")
            .order_by(TargetMarginSettingRecord.id.desc())
        )]

    def default_thresholds(self) -> list[ThresholdEntry]:
        return [_threshold_entry(record) for record in self._session.scalars(
            select(QualityThresholdSettingRecord).where(QualityThresholdSettingRecord.level == "default")
            .order_by(QualityThresholdSettingRecord.id.desc())
        )]

    def campaign_target_margins(self, campaign_id: int) -> list[TargetMarginEntry]:
        lines = select(CampaignLineRecord.id).where(CampaignLineRecord.campaign_id == campaign_id)
        return [_margin_entry(record) for record in self._session.scalars(
            select(TargetMarginSettingRecord)
            .where(or_(
                TargetMarginSettingRecord.campaign_id == campaign_id,
                TargetMarginSettingRecord.campaign_line_id.in_(lines),
            ))
            .order_by(TargetMarginSettingRecord.id.desc())
        )]

    def campaign_thresholds(self, campaign_id: int) -> list[ThresholdEntry]:
        lines = select(CampaignLineRecord.id).where(CampaignLineRecord.campaign_id == campaign_id)
        return [_threshold_entry(record) for record in self._session.scalars(
            select(QualityThresholdSettingRecord)
            .where(or_(
                QualityThresholdSettingRecord.campaign_id == campaign_id,
                QualityThresholdSettingRecord.campaign_line_id.in_(lines),
            ))
            .order_by(QualityThresholdSettingRecord.id.desc())
        )]

    def campaign_measurements(self, campaign_id: int) -> list[MeasurementEntry]:
        return [_measurement_entry(record) for record in self._session.scalars(
            select(CampaignMeasurementSettingRecord).where(CampaignMeasurementSettingRecord.campaign_id == campaign_id)
            .order_by(CampaignMeasurementSettingRecord.id.desc())
        )]

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
