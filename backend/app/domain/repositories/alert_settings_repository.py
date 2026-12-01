from abc import ABC, abstractmethod

from app.domain.value_objects.alert_settings import AlertSettings


class AlertSettingsRepository(ABC):
    @abstractmethod
    def current(self) -> AlertSettings:
        """The rows in force of the target margins, the quality thresholds and the measurement flags, read once:
        for each key, the row with the highest id (campaign/alert-settings)."""
