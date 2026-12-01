from sqlalchemy.orm import Session

from app.domain.repositories.alert_settings_repository import AlertSettingsRepository
from app.domain.value_objects.alert_settings import AlertSettings


class SqlAlchemyAlertSettingsRepository(AlertSettingsRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def current(self) -> AlertSettings:
        # TODO(desk-alerts 7.4): read the rows in force of the three settings tables. Until then nothing reads the
        # target, so the empty settings change no figure; no default is copied from the migration.
        return AlertSettings(
            target_margins_by_line={}, target_margins_by_campaign={}, target_margins_by_family={},
            thresholds_by_line={}, thresholds_by_campaign={}, thresholds_by_kind={}, measurement_by_campaign={},
        )
