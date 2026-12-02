from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import TypeVar

from app.domain.exceptions import AlertSettingError, CampaignLineNotFoundError, CampaignNotFoundError
from app.domain.repositories.alert_settings_repository import AlertSettingsTransaction
from app.domain.services.alert_settings import resolve_setting, row_in_force
from app.domain.value_objects.alert_setting_entries import (
    CampaignValues,
    DefaultSettings,
    LineInfo,
    LineThreshold,
    LineValues,
    MeasurementEntry,
    TargetMarginEntry,
    ThresholdEntry,
)
from app.domain.value_objects.alert_settings import (
    THRESHOLD_KEYS,
    ChannelFamily,
    FormatKind,
    QualityMetric,
    SettingValue,
    applicable_metrics,
    channel_family,
    threshold_kind,
)

_Entry = TypeVar("_Entry")


def _in_force(entries: list[TargetMarginEntry] | list[ThresholdEntry]) -> SettingValue | None:
    """The row in force of a key (`row_in_force`): the one with the highest id."""
    return row_in_force(SettingValue(value=entry.value, setting_id=entry.entry_id) for entry in entries)


class AlertSettingsService:
    """Records the settings and reads them with their history, each write in one transaction
    (campaign/alert-settings).

    A write takes no month lock and writes no review event: no value moves an amount, a month already closed holds the
    values it was frozen with, and the flights not frozen read the new one from their next read.
    """

    def __init__(self, transaction: AlertSettingsTransaction, now: Callable[[], datetime]) -> None:
        self._transaction = transaction
        self._now = now

    def record_default_target_margin(
        self, channel_family: ChannelFamily, value: Decimal, user_id: int
    ) -> TargetMarginEntry:
        return self._in_transaction(
            lambda: self._transaction.add_default_target_margin(channel_family, value, user_id, self._now())
        )

    def record_default_threshold(
        self, format_kind: FormatKind, metric: QualityMetric, value: Decimal, user_id: int
    ) -> ThresholdEntry:
        return self._in_transaction(
            lambda: self._transaction.add_default_threshold(format_kind, metric, value, user_id, self._now())
        )

    def record_target_margin(
        self, campaign_id: int, campaign_line_id: int | None, value: Decimal | None, user_id: int
    ) -> TargetMarginEntry:
        def write() -> TargetMarginEntry:
            self._require_campaign_and_line(campaign_id, campaign_line_id)
            return self._transaction.add_target_margin(campaign_id, campaign_line_id, value, user_id, self._now())

        return self._in_transaction(write)

    def record_threshold(
        self, campaign_id: int, campaign_line_id: int | None, format_kind: FormatKind | None, metric: QualityMetric,
        value: Decimal | None, user_id: int,
    ) -> ThresholdEntry:
        def write() -> ThresholdEntry:
            line = self._require_campaign_and_line(campaign_id, campaign_line_id)
            if line is not None and metric not in applicable_metrics(
                line.channel_name, threshold_kind(line.channel_name, line.format_kind)
            ):
                raise AlertSettingError(
                    "metric_not_evaluated", f"{metric.value} is not evaluated on line {line.campaign_line_id}"
                )
            return self._transaction.add_threshold(
                campaign_id, campaign_line_id, format_kind, metric, value, user_id, self._now()
            )

        return self._in_transaction(write)

    def record_measurement(self, campaign_id: int, measurement: bool, user_id: int) -> MeasurementEntry:
        def write() -> MeasurementEntry:
            self._require_campaign_and_line(campaign_id, None)
            return self._transaction.add_measurement(campaign_id, measurement, user_id, self._now())

        return self._in_transaction(write)

    def defaults(self) -> DefaultSettings:
        """Every default with its history, latest first. Writes nothing."""
        margins = self._transaction.default_target_margins()
        thresholds = self._transaction.default_thresholds()
        return DefaultSettings(
            target_margins=tuple(
                (family, tuple(entry for entry in margins if entry.channel_family is family)) for family in ChannelFamily
            ),
            thresholds=tuple(
                (kind, metric, tuple(
                    entry for entry in thresholds if entry.format_kind is kind and entry.metric is metric
                ))
                for kind, metric in THRESHOLD_KEYS
            ),
        )

    def campaign(self, campaign_id: int) -> CampaignValues:
        """The values of a campaign and of each of its lines with their history and, for a line, the resolved value
        with its source. Writes nothing."""
        self._require_campaign_and_line(campaign_id, None)
        defaults = self.defaults()
        default_margins, default_thresholds = defaults.target_margins, defaults.thresholds
        margins = self._transaction.campaign_target_margins(campaign_id)
        thresholds = self._transaction.campaign_thresholds(campaign_id)
        campaign_margin = [entry for entry in margins if entry.campaign_line_id is None]
        campaign_thresholds = [entry for entry in thresholds if entry.campaign_line_id is None]
        margin_default = {
            family: (entries[0].value if entries else None) for family, entries in default_margins
        }
        threshold_default = {
            (kind, metric): (entries[0].value if entries else None) for kind, metric, entries in default_thresholds
        }
        lines: list[LineValues] = []
        for line in self._transaction.campaign_lines(campaign_id):
            line_margin = [entry for entry in margins if entry.campaign_line_id == line.campaign_line_id]
            family = channel_family(line.channel_name)
            lines.append(LineValues(
                line=line,
                target_margin=tuple(line_margin),
                target_margin_resolved=resolve_setting(
                    _in_force(line_margin), _in_force(campaign_margin),
                    None if family is None else margin_default.get(family),
                ),
                thresholds=self._line_thresholds(line, thresholds, campaign_thresholds, threshold_default),
            ))
        return CampaignValues(
            campaign_id=campaign_id,
            target_margin=tuple(campaign_margin),
            thresholds=tuple(
                (kind, metric, tuple(
                    entry for entry in campaign_thresholds if entry.format_kind is kind and entry.metric is metric
                ))
                for kind, metric in THRESHOLD_KEYS
            ),
            measurement=tuple(self._transaction.campaign_measurements(campaign_id)),
            lines=tuple(lines),
        )

    @staticmethod
    def _line_thresholds(
        line: LineInfo, thresholds: list[ThresholdEntry], campaign_thresholds: list[ThresholdEntry],
        defaults: dict[tuple[FormatKind, QualityMetric], Decimal | None],
    ) -> tuple[LineThreshold, ...]:
        kind = threshold_kind(line.channel_name, line.format_kind)
        result: list[LineThreshold] = []
        for metric in applicable_metrics(line.channel_name, kind):
            history = [
                entry for entry in thresholds if entry.campaign_line_id == line.campaign_line_id and entry.metric is metric
            ]
            campaign_history = [
                entry for entry in campaign_thresholds if entry.format_kind is kind and entry.metric is metric
            ]
            result.append(LineThreshold(
                metric=metric, history=tuple(history),
                resolved=resolve_setting(_in_force(history), _in_force(campaign_history), defaults.get((kind, metric))),
            ))
        return tuple(result)

    def _in_transaction(self, write: Callable[[], _Entry]) -> _Entry:
        try:
            entry = write()
        except BaseException:
            self._transaction.rollback()
            raise
        self._transaction.commit()
        return entry

    def _require_campaign_and_line(self, campaign_id: int, campaign_line_id: int | None) -> LineInfo | None:
        """404 for a campaign that does not exist, and for a line that is not one of its lines."""
        if not self._transaction.campaign_exists(campaign_id):
            raise CampaignNotFoundError(f"campaign {campaign_id} does not exist")
        if campaign_line_id is None:
            return None
        for line in self._transaction.campaign_lines(campaign_id):
            if line.campaign_line_id == campaign_line_id:
                return line
        raise CampaignLineNotFoundError(f"line {campaign_line_id} is not a line of campaign {campaign_id}")
