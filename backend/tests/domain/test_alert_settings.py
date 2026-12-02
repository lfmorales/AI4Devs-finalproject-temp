"""The families, the kinds and the resolution of a value (campaign/alert-settings, finance/target-margin,
campaign/quality-alerts): line first, then campaign, then the default, each result with its source."""

import dataclasses
import itertools
from decimal import Decimal

import pytest

from app.domain.services.alert_settings import resolve_setting, row_in_force
from app.domain.value_objects.alert_settings import (
    CHANNEL_FAMILIES,
    AlertSettings,
    ChannelFamily,
    FormatKind,
    QualityMetric,
    ResolvedSetting,
    SettingSource,
    SettingValue,
    applicable_metrics,
    channel_family,
    threshold_kind,
)

LINE_ID = 7
CAMPAIGN_ID = 3


def _value(pct: str | None, setting_id: int = 1) -> SettingValue:
    return SettingValue(value=None if pct is None else Decimal(pct), setting_id=setting_id)


def _settings(
    target_margins_by_line: dict[int, SettingValue] | None = None,
    target_margins_by_campaign: dict[int, SettingValue] | None = None,
    target_margins_by_family: dict[ChannelFamily, Decimal] | None = None,
    thresholds_by_line: dict[tuple[int, QualityMetric], SettingValue] | None = None,
    thresholds_by_campaign: dict[tuple[int, FormatKind, QualityMetric], SettingValue] | None = None,
    thresholds_by_kind: dict[tuple[FormatKind, QualityMetric], Decimal] | None = None,
    measurement_by_campaign: dict[int, bool] | None = None,
) -> AlertSettings:
    """The domain object has no default for any of its fields: the helper gives the empty ones."""
    return AlertSettings(
        target_margins_by_line=target_margins_by_line or {},
        target_margins_by_campaign=target_margins_by_campaign or {},
        target_margins_by_family=target_margins_by_family or {},
        thresholds_by_line=thresholds_by_line or {},
        thresholds_by_campaign=thresholds_by_campaign or {},
        thresholds_by_kind=thresholds_by_kind or {},
        measurement_by_campaign=measurement_by_campaign or {},
    )


def _resolved(pct: str, source: SettingSource) -> ResolvedSetting:
    return ResolvedSetting(value=Decimal(pct), source=source)


# ---------------------------------------------------------------- the channel family


def test_the_four_channels_of_the_catalogue_are_the_only_ones_with_a_family() -> None:
    assert dict(CHANNEL_FAMILIES) == {
        "Directo": ChannelFamily.DISPLAY,
        "Deal": ChannelFamily.DISPLAY,
        "DOOH": ChannelFamily.DOOH,
        "CTV": ChannelFamily.CTV,
    }


@pytest.mark.parametrize(
    ("name", "family"),
    [("Directo", ChannelFamily.DISPLAY), ("Deal", ChannelFamily.DISPLAY), ("DOOH", ChannelFamily.DOOH),
     ("CTV", ChannelFamily.CTV)],
)
def test_a_channel_of_the_catalogue_maps_to_its_family(name: str, family: ChannelFamily) -> None:
    assert channel_family(name) is family


@pytest.mark.parametrize("name", ["DEMO Channel", "Programática", "directo", "", "Directo "])
def test_any_other_name_has_no_family(name: str) -> None:
    assert channel_family(name) is None


def test_the_family_values_are_the_ones_the_database_stores() -> None:
    assert {family.value for family in ChannelFamily} == {"display", "dooh", "ctv"}
    assert {kind.value for kind in FormatKind} == {"display", "video"}
    assert {metric.value for metric in QualityMetric} == {"ctr", "viewability", "vtr"}
    assert {source.value for source in SettingSource} == {"line", "campaign", "default"}


# ---------------------------------------------------------------- the threshold kind


@pytest.mark.parametrize("format_kind", list(FormatKind))
def test_a_ctv_line_takes_the_video_thresholds_whatever_its_format(format_kind: FormatKind) -> None:
    assert threshold_kind("CTV", format_kind) is FormatKind.VIDEO


@pytest.mark.parametrize("channel", ["Directo", "Deal", "DOOH", "DEMO Channel"])
@pytest.mark.parametrize("format_kind", list(FormatKind))
def test_any_other_line_takes_the_thresholds_of_its_formats_kind(channel: str, format_kind: FormatKind) -> None:
    assert threshold_kind(channel, format_kind) is format_kind


# ---------------------------------------------------------------- resolve_setting


def test_the_line_prevails_over_the_campaign_and_the_default() -> None:
    resolved = resolve_setting(_value("30.00"), _value("35.00"), Decimal("40.00"))

    assert resolved == _resolved("30.00", SettingSource.LINE)


def test_the_campaign_prevails_over_the_default() -> None:
    resolved = resolve_setting(None, _value("35.00"), Decimal("40.00"))

    assert resolved == _resolved("35.00", SettingSource.CAMPAIGN)


def test_the_default_is_taken_when_the_line_and_the_campaign_have_nothing() -> None:
    resolved = resolve_setting(None, None, Decimal("40.00"))

    assert resolved == _resolved("40.00", SettingSource.DEFAULT)


def test_a_line_set_back_to_the_inherited_value_takes_the_campaigns() -> None:
    resolved = resolve_setting(_value(None, setting_id=9), _value("35.00"), Decimal("40.00"))

    assert resolved == _resolved("35.00", SettingSource.CAMPAIGN)


def test_a_line_and_a_campaign_both_set_back_take_the_default() -> None:
    resolved = resolve_setting(_value(None, setting_id=9), _value(None, setting_id=8), Decimal("40.00"))

    assert resolved == _resolved("40.00", SettingSource.DEFAULT)


def test_a_campaign_set_back_to_the_inherited_value_takes_the_default() -> None:
    resolved = resolve_setting(None, _value(None), Decimal("40.00"))

    assert resolved == _resolved("40.00", SettingSource.DEFAULT)


def test_a_line_value_still_prevails_when_the_campaign_was_set_back() -> None:
    resolved = resolve_setting(_value("30.00"), _value(None), Decimal("40.00"))

    assert resolved == _resolved("30.00", SettingSource.LINE)


def test_a_line_with_a_value_and_no_default_still_has_a_target() -> None:
    assert resolve_setting(_value("30.00"), None, None) == _resolved("30.00", SettingSource.LINE)
    assert resolve_setting(None, _value("35.00"), None) == _resolved("35.00", SettingSource.CAMPAIGN)


@pytest.mark.parametrize(
    ("line", "campaign"),
    [(None, None), (_value(None), None), (None, _value(None)), (_value(None), _value(None))],
    ids=["nothing", "line-set-back", "campaign-set-back", "both-set-back"],
)
def test_no_level_with_a_value_gives_nothing(line: SettingValue | None, campaign: SettingValue | None) -> None:
    assert resolve_setting(line, campaign, None) is None


@pytest.mark.parametrize("pct", ["0.00", "0"])
def test_a_value_of_zero_is_a_value_and_is_not_skipped(pct: str) -> None:
    resolved = resolve_setting(_value(pct), _value("35.00"), Decimal("40.00"))

    assert resolved == ResolvedSetting(value=Decimal(pct), source=SettingSource.LINE)


# ---------------------------------------------------------------- the latest row is in force


def test_the_row_with_the_highest_id_is_in_force() -> None:
    rows = [_value("35.00", setting_id=4), _value("32.00", setting_id=9), _value("33.00", setting_id=6)]

    assert row_in_force(rows) == _value("32.00", setting_id=9)


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_the_order_of_the_rows_does_not_matter(order: tuple[int, ...]) -> None:
    rows = [_value("35.00", setting_id=4), _value("32.00", setting_id=9), _value("33.00", setting_id=6)]

    assert row_in_force([rows[index] for index in order]) == _value("32.00", setting_id=9)


def test_a_later_row_without_a_value_is_the_one_in_force() -> None:
    rows = [_value("30.00", setting_id=2), _value(None, setting_id=5)]

    assert row_in_force(rows) == _value(None, setting_id=5)
    assert resolve_setting(row_in_force(rows), _value("35.00", setting_id=1), Decimal("40.00")) == _resolved(
        "35.00", SettingSource.CAMPAIGN
    )


def test_a_later_value_replaces_an_earlier_one_that_was_set_back() -> None:
    rows = [_value("30.00", setting_id=2), _value(None, setting_id=5), _value("28.00", setting_id=8)]

    assert resolve_setting(row_in_force(rows), None, Decimal("40.00")) == _resolved("28.00", SettingSource.LINE)


def test_a_key_without_rows_has_no_row_in_force() -> None:
    assert row_in_force([]) is None


# ---------------------------------------------------------------- the defaults of AlertSettings


def test_the_default_target_margin_is_the_one_of_the_channels_family() -> None:
    settings = _settings(target_margins_by_family={
        ChannelFamily.DISPLAY: Decimal("40.00"), ChannelFamily.DOOH: Decimal("25.00"), ChannelFamily.CTV: Decimal("26.00"),
    })

    assert settings.default_target_margin("Directo") == Decimal("40.00")
    assert settings.default_target_margin("Deal") == Decimal("40.00")
    assert settings.default_target_margin("DOOH") == Decimal("25.00")
    assert settings.default_target_margin("CTV") == Decimal("26.00")


def test_a_demonstration_channel_has_no_default_target_margin() -> None:
    settings = _settings(target_margins_by_family={
        ChannelFamily.DISPLAY: Decimal("40.00"), ChannelFamily.DOOH: Decimal("25.00"), ChannelFamily.CTV: Decimal("25.00"),
    })

    assert settings.default_target_margin("DEMO Channel") is None
    assert resolve_setting(None, None, settings.default_target_margin("DEMO Channel")) is None


def test_a_campaign_or_line_value_still_gives_a_demonstration_channel_a_target() -> None:
    settings = _settings(target_margins_by_family={ChannelFamily.DISPLAY: Decimal("40.00")})
    default = settings.default_target_margin("DEMO Channel")

    assert resolve_setting(None, _value("35.00"), default) == _resolved("35.00", SettingSource.CAMPAIGN)
    assert resolve_setting(_value("30.00"), None, default) == _resolved("30.00", SettingSource.LINE)


def test_a_family_with_no_default_stored_has_none() -> None:
    assert _settings().default_target_margin("Directo") is None


def test_the_default_threshold_is_the_one_of_the_kind_and_the_metric() -> None:
    settings = _settings(thresholds_by_kind={
        (FormatKind.DISPLAY, QualityMetric.CTR): Decimal("0.40"),
        (FormatKind.VIDEO, QualityMetric.CTR): Decimal("0.10"),
    })

    assert settings.default_threshold(FormatKind.DISPLAY, QualityMetric.CTR) == Decimal("0.40")
    assert settings.default_threshold(FormatKind.VIDEO, QualityMetric.CTR) == Decimal("0.10")
    assert settings.default_threshold(FormatKind.DISPLAY, QualityMetric.VTR) is None


def test_the_campaign_value_for_the_lines_kind_prevails_and_the_other_kind_keeps_its_default() -> None:
    settings = _settings(
        thresholds_by_campaign={(CAMPAIGN_ID, FormatKind.VIDEO, QualityMetric.VIEWABILITY): _value("70.00")},
        thresholds_by_kind={
            (FormatKind.DISPLAY, QualityMetric.VIEWABILITY): Decimal("65.00"),
            (FormatKind.VIDEO, QualityMetric.VIEWABILITY): Decimal("65.00"),
        },
    )

    def threshold(channel: str, format_kind: FormatKind) -> ResolvedSetting | None:
        kind = threshold_kind(channel, format_kind)
        return resolve_setting(
            settings.thresholds_by_line.get((LINE_ID, QualityMetric.VIEWABILITY)),
            settings.thresholds_by_campaign.get((CAMPAIGN_ID, kind, QualityMetric.VIEWABILITY)),
            settings.default_threshold(kind, QualityMetric.VIEWABILITY),
        )

    assert threshold("Deal", FormatKind.VIDEO) == _resolved("70.00", SettingSource.CAMPAIGN)
    assert threshold("CTV", FormatKind.DISPLAY) == _resolved("70.00", SettingSource.CAMPAIGN)
    assert threshold("Directo", FormatKind.DISPLAY) == _resolved("65.00", SettingSource.DEFAULT)


def test_the_alert_settings_are_immutable_and_carry_no_default() -> None:
    fields = dataclasses.fields(AlertSettings)

    assert all(field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING for field in fields)
    with pytest.raises(dataclasses.FrozenInstanceError):
        _settings().target_margins_by_line = {}  # type: ignore[misc]


# The metrics that apply to a line (campaign/quality-alerts): the writes refuse the others, the reads list these.

CTR, VIEWABILITY, VTR = QualityMetric.CTR, QualityMetric.VIEWABILITY, QualityMetric.VTR


@pytest.mark.parametrize(
    ("channel", "kind", "metrics"),
    [
        ("Directo", FormatKind.DISPLAY, (CTR, VIEWABILITY)),
        ("Deal", FormatKind.DISPLAY, (CTR, VIEWABILITY)),
        ("Directo", FormatKind.VIDEO, (CTR, VIEWABILITY, VTR)),
        ("Deal", FormatKind.VIDEO, (CTR, VIEWABILITY, VTR)),
        ("CTV", FormatKind.VIDEO, (VTR,)),
        ("DOOH", FormatKind.DISPLAY, ()),
        ("DOOH", FormatKind.VIDEO, ()),
        ("DEMO Channel", FormatKind.DISPLAY, ()),
        ("DEMO Channel", FormatKind.VIDEO, ()),
    ],
)
def test_the_metrics_that_apply_to_a_line(channel: str, kind: FormatKind, metrics: tuple[QualityMetric, ...]) -> None:
    assert applicable_metrics(channel, kind) == metrics


def test_a_ctv_line_takes_the_video_kind_so_a_display_format_adds_nothing() -> None:
    assert applicable_metrics("CTV", threshold_kind("CTV", FormatKind.DISPLAY)) == (VTR,)
