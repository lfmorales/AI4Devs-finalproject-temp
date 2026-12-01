"""The resolution of a value, line first (finance/target-margin, campaign/quality-alerts): the first level whose row in
force has a value gives it, with its source. «Volver al valor heredado» passes to the next level."""

from collections.abc import Iterable
from decimal import Decimal

from app.domain.value_objects.alert_settings import ResolvedSetting, SettingSource, SettingValue


def resolve_setting(
    line: SettingValue | None, campaign: SettingValue | None, default: Decimal | None
) -> ResolvedSetting | None:
    """The value of the line, else of the campaign, else the default, or None when no level has one."""
    if line is not None and line.value is not None:
        return ResolvedSetting(value=line.value, source=SettingSource.LINE)
    if campaign is not None and campaign.value is not None:
        return ResolvedSetting(value=campaign.value, source=SettingSource.CAMPAIGN)
    if default is not None:
        return ResolvedSetting(value=default, source=SettingSource.DEFAULT)
    return None


def row_in_force(rows: Iterable[SettingValue]) -> SettingValue | None:
    """The row with the highest id, whatever the order of the rows, or None when there is none."""
    return max(rows, key=lambda row: row.setting_id, default=None)
