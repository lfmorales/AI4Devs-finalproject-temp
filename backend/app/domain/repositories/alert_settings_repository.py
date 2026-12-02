from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal

from app.domain.value_objects.alert_setting_entries import (
    LineInfo,
    MeasurementEntry,
    TargetMarginEntry,
    ThresholdEntry,
)
from app.domain.value_objects.alert_settings import AlertSettings, ChannelFamily, FormatKind, QualityMetric


class AlertSettingsRepository(ABC):
    @abstractmethod
    def current(self) -> AlertSettings:
        """The rows in force of the target margins, the quality thresholds and the measurement flags, read once:
        for each key, the row with the highest id (campaign/alert-settings)."""


class AlertSettingsTransaction(ABC):
    """The transactional boundary of recording and reading the settings. A write takes no month lock and writes no
    review event: no value moves an amount."""

    @abstractmethod
    def campaign_exists(self, campaign_id: int) -> bool: ...

    @abstractmethod
    def campaign_lines(self, campaign_id: int) -> list[LineInfo]:
        """The lines of the campaign, by line number, whether or not any of its flights has started."""

    @abstractmethod
    def add_default_target_margin(
        self, channel_family: ChannelFamily, value: Decimal, user_id: int, at: datetime
    ) -> TargetMarginEntry: ...

    @abstractmethod
    def add_default_threshold(
        self, format_kind: FormatKind, metric: QualityMetric, value: Decimal, user_id: int, at: datetime
    ) -> ThresholdEntry: ...

    @abstractmethod
    def add_target_margin(
        self, campaign_id: int, campaign_line_id: int | None, value: Decimal | None, user_id: int, at: datetime
    ) -> TargetMarginEntry:
        """A campaign's (no line) or a line's target margin; no value is «Volver al valor heredado»."""

    @abstractmethod
    def add_threshold(
        self, campaign_id: int, campaign_line_id: int | None, format_kind: FormatKind | None, metric: QualityMetric,
        value: Decimal | None, user_id: int, at: datetime,
    ) -> ThresholdEntry:
        """A campaign's threshold (its kind, no line) or a line's (no kind)."""

    @abstractmethod
    def add_measurement(self, campaign_id: int, measurement: bool, user_id: int, at: datetime) -> MeasurementEntry: ...

    @abstractmethod
    def default_target_margins(self) -> list[TargetMarginEntry]:
        """Every default target margin row, latest first."""

    @abstractmethod
    def default_thresholds(self) -> list[ThresholdEntry]:
        """Every default threshold row, latest first."""

    @abstractmethod
    def campaign_target_margins(self, campaign_id: int) -> list[TargetMarginEntry]:
        """Every target margin row of the campaign and of its lines, latest first."""

    @abstractmethod
    def campaign_thresholds(self, campaign_id: int) -> list[ThresholdEntry]:
        """Every threshold row of the campaign and of its lines, latest first."""

    @abstractmethod
    def campaign_measurements(self, campaign_id: int) -> list[MeasurementEntry]:
        """Every measurement flag row of the campaign, latest first."""

    @abstractmethod
    def commit(self) -> None: ...

    @abstractmethod
    def rollback(self) -> None: ...
