"""The settings in force read from the three append-only tables (campaign/alert-settings): for each key, the row with the
highest id, whatever its moment; a campaign or line row without a value is «Volver al valor heredado»."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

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
from app.infrastructure.persistence.repositories.sqlalchemy_alert_settings_repository import (
    SqlAlchemyAlertSettingsRepository,
)
from tests.fixtures.alert_settings import INITIAL_THRESHOLDS, INITIAL_TARGET_MARGINS
from tests.fixtures.delivery_data import add_line_to_campaign, insert_campaign_line, insert_user

CTR, VIEWABILITY, VTR = QualityMetric.CTR, QualityMetric.VIEWABILITY, QualityMetric.VTR
DISPLAY, VIDEO = FormatKind.DISPLAY, FormatKind.VIDEO


def _current(session: Session) -> AlertSettings:
    return SqlAlchemyAlertSettingsRepository(session).current()


def _target(session: Session, user_id: int | None, value: str | None, *, family: str | None = None,
            campaign_id: int | None = None, line_id: int | None = None, created_at: datetime | None = None) -> int:
    level = "default" if family is not None else "campaign" if campaign_id is not None else "line"
    row = TargetMarginSettingRecord(
        level=level, channel_family=family, campaign_id=campaign_id, campaign_line_id=line_id,
        target_margin_pct=None if value is None else Decimal(value), created_by=user_id,
    )
    if created_at is not None:
        row.created_at = created_at
    session.add(row)
    session.flush()
    return row.id


def _threshold(session: Session, user_id: int, metric: str, value: str | None, *, kind: str | None = None,
               campaign_id: int | None = None, line_id: int | None = None) -> int:
    level = "campaign" if campaign_id is not None else "line" if line_id is not None else "default"
    row = QualityThresholdSettingRecord(
        level=level, format_kind=kind, metric=metric, campaign_id=campaign_id, campaign_line_id=line_id,
        threshold_pct=None if value is None else Decimal(value), created_by=user_id,
    )
    session.add(row)
    session.flush()
    return row.id


def _measurement(session: Session, user_id: int, campaign_id: int, flag: bool) -> int:
    row = CampaignMeasurementSettingRecord(campaign_id=campaign_id, measurement=flag, created_by=user_id)
    session.add(row)
    session.flush()
    return row.id


def _campaign_of(session: Session, line_id: int) -> int:
    from app.infrastructure.persistence.models.campaign import CampaignLineRecord

    line = session.get(CampaignLineRecord, line_id)
    assert line is not None
    return line.campaign_id


def test_a_new_database_reads_the_eight_defaults_and_nothing_else(rolled_back_session: Session) -> None:
    assert _current(rolled_back_session) == AlertSettings(
        target_margins_by_line={}, target_margins_by_campaign={}, target_margins_by_family=INITIAL_TARGET_MARGINS,
        thresholds_by_line={}, thresholds_by_campaign={}, thresholds_by_kind=INITIAL_THRESHOLDS,
        measurement_by_campaign={},
    )


def test_the_latest_default_of_a_family_is_in_force_and_the_others_keep_theirs(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    _target(rolled_back_session, user_id, "45.00", family="display")
    _target(rolled_back_session, user_id, "42.00", family="display")

    families = _current(rolled_back_session).target_margins_by_family

    assert families == {
        ChannelFamily.DISPLAY: Decimal("42.00"), ChannelFamily.DOOH: Decimal("25.00"), ChannelFamily.CTV: Decimal("25.00"),
    }


def test_the_row_with_the_highest_id_is_in_force_whatever_its_moment(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    campaign_id = _campaign_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    _target(rolled_back_session, user_id, "30.00", campaign_id=campaign_id)
    _target(rolled_back_session, user_id, "35.00", campaign_id=campaign_id)
    # Written last with an earlier moment: the id decides, never the moment.
    latest = _target(rolled_back_session, user_id, "32.00", campaign_id=campaign_id, created_at=datetime(2020, 1, 1))

    assert _current(rolled_back_session).target_margins_by_campaign == {
        campaign_id: SettingValue(value=Decimal("32.00"), setting_id=latest),
    }


def test_a_value_set_back_to_the_inherited_one_is_read_without_a_value(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    line_id = insert_campaign_line(rolled_back_session)
    campaign_id = _campaign_of(rolled_back_session, line_id)
    _target(rolled_back_session, user_id, "30.00", line_id=line_id)
    line_back = _target(rolled_back_session, user_id, None, line_id=line_id)
    _target(rolled_back_session, user_id, "35.00", campaign_id=campaign_id)
    campaign_back = _target(rolled_back_session, user_id, None, campaign_id=campaign_id)

    settings = _current(rolled_back_session)

    assert settings.target_margins_by_line == {line_id: SettingValue(value=None, setting_id=line_back)}
    assert settings.target_margins_by_campaign == {campaign_id: SettingValue(value=None, setting_id=campaign_back)}


def test_a_value_after_a_set_back_is_in_force_again(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    line_id = insert_campaign_line(rolled_back_session)
    _target(rolled_back_session, user_id, "30.00", line_id=line_id)
    _target(rolled_back_session, user_id, None, line_id=line_id)
    latest = _target(rolled_back_session, user_id, "28.00", line_id=line_id)

    assert _current(rolled_back_session).target_margins_by_line == {
        line_id: SettingValue(value=Decimal("28.00"), setting_id=latest),
    }


def test_each_line_and_each_campaign_keeps_its_own_row(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    first = insert_campaign_line(rolled_back_session, campaign_name="First")
    second = add_line_to_campaign(rolled_back_session, first, 2)
    other = insert_campaign_line(rolled_back_session, campaign_name="Other")
    first_row = _target(rolled_back_session, user_id, "20.00", line_id=first)
    second_row = _target(rolled_back_session, user_id, "21.00", line_id=second)
    campaign_row = _target(rolled_back_session, user_id, "22.00", campaign_id=_campaign_of(rolled_back_session, first))
    other_row = _target(rolled_back_session, user_id, "23.00", campaign_id=_campaign_of(rolled_back_session, other))

    settings = _current(rolled_back_session)

    assert settings.target_margins_by_line == {
        first: SettingValue(Decimal("20.00"), first_row), second: SettingValue(Decimal("21.00"), second_row),
    }
    assert settings.target_margins_by_campaign == {
        _campaign_of(rolled_back_session, first): SettingValue(Decimal("22.00"), campaign_row),
        _campaign_of(rolled_back_session, other): SettingValue(Decimal("23.00"), other_row),
    }


def test_the_thresholds_are_read_by_line_and_metric_by_campaign_kind_and_metric_and_by_kind_and_metric(
    rolled_back_session: Session,
) -> None:
    user_id = insert_user(rolled_back_session)
    line_id = insert_campaign_line(rolled_back_session)
    campaign_id = _campaign_of(rolled_back_session, line_id)
    _threshold(rolled_back_session, user_id, "ctr", "0.50", line_id=line_id)
    line_ctr = _threshold(rolled_back_session, user_id, "ctr", "0.60", line_id=line_id)
    line_viewability = _threshold(rolled_back_session, user_id, "viewability", None, line_id=line_id)
    video_vtr = _threshold(rolled_back_session, user_id, "vtr", "80.00", kind="video", campaign_id=campaign_id)
    display_ctr = _threshold(rolled_back_session, user_id, "ctr", "0.45", kind="display", campaign_id=campaign_id)
    _threshold(rolled_back_session, user_id, "viewability", "70.00", kind="video")

    settings = _current(rolled_back_session)

    assert settings.thresholds_by_line == {
        (line_id, CTR): SettingValue(Decimal("0.60"), line_ctr),
        (line_id, VIEWABILITY): SettingValue(None, line_viewability),
    }
    assert settings.thresholds_by_campaign == {
        (campaign_id, VIDEO, VTR): SettingValue(Decimal("80.00"), video_vtr),
        (campaign_id, DISPLAY, CTR): SettingValue(Decimal("0.45"), display_ctr),
    }
    assert settings.thresholds_by_kind == {**INITIAL_THRESHOLDS, (VIDEO, VIEWABILITY): Decimal("70.00")}


def test_the_latest_measurement_flag_of_a_campaign_is_in_force(rolled_back_session: Session) -> None:
    user_id = insert_user(rolled_back_session)
    marked = _campaign_of(rolled_back_session, insert_campaign_line(rolled_back_session, campaign_name="Marked"))
    unmarked = _campaign_of(rolled_back_session, insert_campaign_line(rolled_back_session, campaign_name="Unmarked"))
    _measurement(rolled_back_session, user_id, marked, False)
    _measurement(rolled_back_session, user_id, marked, True)
    _measurement(rolled_back_session, user_id, unmarked, True)
    _measurement(rolled_back_session, user_id, unmarked, False)

    assert _current(rolled_back_session).measurement_by_campaign == {marked: True, unmarked: False}


def test_the_values_read_are_decimals(rolled_back_session: Session) -> None:
    settings = _current(rolled_back_session)

    assert all(type(value) is Decimal for value in settings.target_margins_by_family.values())
    assert all(type(value) is Decimal for value in settings.thresholds_by_kind.values())
    assert all(type(family) is ChannelFamily for family in settings.target_margins_by_family)
    assert all(type(kind) is FormatKind and type(metric) is QualityMetric for kind, metric in settings.thresholds_by_kind)
