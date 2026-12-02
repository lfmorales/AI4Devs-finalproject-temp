"""The settings of the control desk's warnings: the target margins, the quality thresholds and the measurement flag
(campaign/alert-settings). Only operations writes them and only operations and finance read them: business and trading
receive none of them. A percentage goes in and out as a decimal string with two decimals, never as a JSON number."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, PlainSerializer, StrictBool, model_validator

from app.domain.value_objects.alert_setting_entries import (
    CampaignValues,
    DefaultSettings,
    LineThreshold,
    LineValues,
    MeasurementEntry,
    TargetMarginEntry,
    ThresholdEntry,
)
from app.domain.value_objects.alert_settings import ResolvedSetting

_HUNDREDTH = Decimal("0.01")
# A percentage leaves with exactly two decimals, the precision it is stored with ("27.5" is "27.50").
PercentString = Annotated[Decimal, PlainSerializer(lambda value: format(value.quantize(_HUNDREDTH), "f"), return_type=str)]


def _only_strings(value: object) -> object:
    """A percentage is a decimal string: a JSON number, whole or not, is refused, since it may already have lost precision."""
    if not isinstance(value, str):
        raise ValueError("send percentages as decimal strings, not as numbers")
    return value


PercentText = Annotated[Decimal, BeforeValidator(_only_strings)]
PERCENT_DESCRIPTION = "Percentage points, a decimal string from 0 to 100 with at most two decimals."
INHERIT_DESCRIPTION = " Null is «Volver al valor heredado»: the key returns to the next level."

FamilyName = Literal["display", "dooh", "ctv"]
KindName = Literal["display", "video"]
MetricName = Literal["ctr", "viewability", "vtr"]


# ---------------------------------------------------------------- requests


class DefaultTargetMarginRequest(BaseModel):
    channel_family: FamilyName = Field(description="The channel family whose default target margin is recorded.")
    target_margin_pct: PercentText = Field(ge=0, le=100, decimal_places=2, description=PERCENT_DESCRIPTION)


class DefaultThresholdRequest(BaseModel):
    format_kind: KindName = Field(description="The format kind whose default threshold is recorded.")
    metric: MetricName
    threshold_pct: PercentText = Field(ge=0, le=100, decimal_places=2, description=PERCENT_DESCRIPTION)

    @model_validator(mode="after")
    def _there_is_no_display_vtr(self) -> "DefaultThresholdRequest":
        if self.format_kind == "display" and self.metric == "vtr":
            raise ValueError("there is no display VTR")
        return self


class CampaignTargetMarginRequest(BaseModel):
    campaign_line_id: int | None = Field(default=None, description="The line, or null for the campaign itself.")
    target_margin_pct: PercentText | None = Field(
        ge=0, le=100, decimal_places=2, description=PERCENT_DESCRIPTION + INHERIT_DESCRIPTION
    )


class CampaignThresholdRequest(BaseModel):
    campaign_line_id: int | None = Field(default=None, description="The line, or null for the campaign itself.")
    format_kind: KindName | None = Field(
        default=None, description="Mandatory for a campaign threshold, refused for a line threshold."
    )
    metric: MetricName
    threshold_pct: PercentText | None = Field(
        ge=0, le=100, decimal_places=2, description=PERCENT_DESCRIPTION + INHERIT_DESCRIPTION
    )

    @model_validator(mode="after")
    def _the_kind_goes_with_the_campaign_only(self) -> "CampaignThresholdRequest":
        if (self.campaign_line_id is None) != (self.format_kind is not None):
            raise ValueError("a campaign threshold names its format kind, and a line threshold does not")
        if self.format_kind == "display" and self.metric == "vtr":
            raise ValueError("there is no display VTR")
        return self


class MeasurementRequest(BaseModel):
    measurement: StrictBool = Field(description="True marks the campaign as a measurement campaign, false unmarks it.")


# ---------------------------------------------------------------- what a write answers


class _Written(BaseModel):
    id: int
    created_by: int = Field(description="The user who recorded it.")
    created_by_name: str = Field(description="The name of that user, or the email when the name is blank.")
    created_at: datetime


class DefaultTargetMarginResponse(_Written):
    channel_family: FamilyName
    target_margin_pct: PercentString

    @classmethod
    def from_entry(cls, entry: TargetMarginEntry, names: dict[int, str]) -> "DefaultTargetMarginResponse":
        assert entry.channel_family is not None and entry.value is not None and entry.created_by is not None
        return cls(
            id=entry.entry_id, channel_family=entry.channel_family.value, target_margin_pct=entry.value,
            created_by=entry.created_by, created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


class DefaultThresholdResponse(_Written):
    format_kind: KindName
    metric: MetricName
    threshold_pct: PercentString

    @classmethod
    def from_entry(cls, entry: ThresholdEntry, names: dict[int, str]) -> "DefaultThresholdResponse":
        assert entry.format_kind is not None and entry.value is not None and entry.created_by is not None
        return cls(
            id=entry.entry_id, format_kind=entry.format_kind.value, metric=entry.metric.value,
            threshold_pct=entry.value, created_by=entry.created_by,
            created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


class CampaignTargetMarginResponse(_Written):
    campaign_id: int
    campaign_line_id: int | None = Field(description="The line it was recorded for; null for the campaign itself.")
    target_margin_pct: PercentString | None = Field(description="Null is «Volver al valor heredado».")

    @classmethod
    def from_entry(cls, entry: TargetMarginEntry, campaign_id: int, names: dict[int, str]) -> "CampaignTargetMarginResponse":
        assert entry.created_by is not None
        return cls(
            id=entry.entry_id, campaign_id=campaign_id, campaign_line_id=entry.campaign_line_id,
            target_margin_pct=entry.value, created_by=entry.created_by,
            created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


class CampaignThresholdResponse(_Written):
    campaign_id: int
    campaign_line_id: int | None = Field(description="The line it was recorded for; null for the campaign itself.")
    format_kind: KindName | None = Field(description="A campaign threshold's kind; null for a line threshold.")
    metric: MetricName
    threshold_pct: PercentString | None = Field(description="Null is «Volver al valor heredado».")

    @classmethod
    def from_entry(cls, entry: ThresholdEntry, campaign_id: int, names: dict[int, str]) -> "CampaignThresholdResponse":
        assert entry.created_by is not None
        return cls(
            id=entry.entry_id, campaign_id=campaign_id, campaign_line_id=entry.campaign_line_id,
            format_kind=None if entry.format_kind is None else entry.format_kind.value, metric=entry.metric.value,
            threshold_pct=entry.value, created_by=entry.created_by,
            created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


class MeasurementResponse(_Written):
    campaign_id: int
    measurement: bool

    @classmethod
    def from_entry(cls, entry: MeasurementEntry, names: dict[int, str]) -> "MeasurementResponse":
        return cls(
            id=entry.entry_id, campaign_id=entry.campaign_id, measurement=entry.measurement,
            created_by=entry.created_by, created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


# ---------------------------------------------------------------- what a read answers


class SettingRowResponse(BaseModel):
    id: int
    value: PercentString | None = Field(description="Null is «Volver al valor heredado».")
    created_by: int | None = Field(description="The user who recorded it; null for a default the migration inserted.")
    created_by_name: str | None = Field(description="The name of that user, or the email when the name is blank.")
    created_at: datetime


class SettingHistoryResponse(BaseModel):
    in_force: SettingRowResponse | None = Field(description="The latest row; null when the key has none.")
    history: list[SettingRowResponse] = Field(description="Every row of the key, latest first.")


class ResolvedResponse(BaseModel):
    value: PercentString
    source: Literal["line", "campaign", "default"] = Field(description="The level that gave the value.")

    @classmethod
    def of(cls, resolved: ResolvedSetting | None) -> "ResolvedResponse | None":
        return None if resolved is None else cls(value=resolved.value, source=resolved.source.value)


class ResolvedHistoryResponse(SettingHistoryResponse):
    resolved: ResolvedResponse | None = Field(
        description="The value the line takes, with its source; null when no level gives one."
    )


class MeasurementRowResponse(BaseModel):
    id: int
    measurement: bool
    created_by: int
    created_by_name: str
    created_at: datetime


class MeasurementHistoryResponse(BaseModel):
    in_force: bool = Field(description="The latest flag; false when none was ever recorded.")
    history: list[MeasurementRowResponse] = Field(description="Every flag recorded, latest first.")


class DefaultMarginHistoryResponse(SettingHistoryResponse):
    channel_family: FamilyName


class ThresholdHistoryResponse(SettingHistoryResponse):
    format_kind: KindName
    metric: MetricName


class DefaultsResponse(BaseModel):
    target_margins: list[DefaultMarginHistoryResponse] = Field(description="One entry per channel family.")
    thresholds: list[ThresholdHistoryResponse] = Field(description="One entry per format kind and metric that exists.")


class LineThresholdResponse(ResolvedHistoryResponse):
    metric: MetricName


class LineValuesResponse(BaseModel):
    campaign_line_id: int
    line_number: int
    channel: str
    target_margin: ResolvedHistoryResponse
    thresholds: list[LineThresholdResponse] = Field(description="One entry per metric that applies to the line.")


class CampaignValuesResponse(BaseModel):
    campaign_id: int
    target_margin: SettingHistoryResponse
    thresholds: list[ThresholdHistoryResponse] = Field(description="The campaign's, per format kind and metric.")
    measurement: MeasurementHistoryResponse
    lines: list[LineValuesResponse]


def _row(entry: TargetMarginEntry | ThresholdEntry, names: dict[int, str]) -> SettingRowResponse:
    return SettingRowResponse(
        id=entry.entry_id, value=entry.value, created_by=entry.created_by,
        created_by_name=None if entry.created_by is None else names.get(entry.created_by, ""),
        created_at=entry.created_at,
    )


def _history(entries: tuple[TargetMarginEntry, ...] | tuple[ThresholdEntry, ...], names: dict[int, str]) -> dict[str, object]:
    rows = [_row(entry, names) for entry in entries]
    return {"in_force": rows[0] if rows else None, "history": rows}


def defaults_response(defaults: DefaultSettings, names: dict[int, str]) -> DefaultsResponse:
    return DefaultsResponse(
        target_margins=[
            DefaultMarginHistoryResponse(channel_family=family.value, **_history(entries, names))
            for family, entries in defaults.target_margins
        ],
        thresholds=[
            ThresholdHistoryResponse(format_kind=kind.value, metric=metric.value, **_history(entries, names))
            for kind, metric, entries in defaults.thresholds
        ],
    )


def _line_threshold(threshold: LineThreshold, names: dict[int, str]) -> LineThresholdResponse:
    return LineThresholdResponse(
        metric=threshold.metric.value, resolved=ResolvedResponse.of(threshold.resolved),
        **_history(threshold.history, names),
    )


def _line(values: LineValues, names: dict[int, str]) -> LineValuesResponse:
    return LineValuesResponse(
        campaign_line_id=values.line.campaign_line_id, line_number=values.line.line_number,
        channel=values.line.channel_name,
        target_margin=ResolvedHistoryResponse(
            resolved=ResolvedResponse.of(values.target_margin_resolved),
            **_history(values.target_margin, names),
        ),
        thresholds=[_line_threshold(threshold, names) for threshold in values.thresholds],
    )


def campaign_values_response(values: CampaignValues, names: dict[int, str]) -> CampaignValuesResponse:
    return CampaignValuesResponse(
        campaign_id=values.campaign_id,
        target_margin=SettingHistoryResponse(**_history(values.target_margin, names)),
        thresholds=[
            ThresholdHistoryResponse(format_kind=kind.value, metric=metric.value, **_history(entries, names))
            for kind, metric, entries in values.thresholds
        ],
        measurement=MeasurementHistoryResponse(
            in_force=values.measurement[0].measurement if values.measurement else False,
            history=[
                MeasurementRowResponse(
                    id=entry.entry_id, measurement=entry.measurement, created_by=entry.created_by,
                    created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
                )
                for entry in values.measurement
            ],
        ),
        lines=[_line(line, names) for line in values.lines],
    )


def defaults_authors(defaults: DefaultSettings) -> list[int]:
    """Every author of the defaults, to name them; a default the migration inserted has none."""
    return [
        entry.created_by
        for _, entries in defaults.target_margins for entry in entries if entry.created_by is not None
    ] + [
        entry.created_by for _, _, entries in defaults.thresholds for entry in entries if entry.created_by is not None
    ]


def campaign_authors(values: CampaignValues) -> list[int]:
    """Every author of the values of a campaign and of its lines, to name them."""
    authors = [entry.created_by for entry in values.target_margin if entry.created_by is not None]
    authors += [entry.created_by for _, _, entries in values.thresholds for entry in entries if entry.created_by is not None]
    authors += [entry.created_by for entry in values.measurement]
    for line in values.lines:
        authors += [entry.created_by for entry in line.target_margin if entry.created_by is not None]
        authors += [
            entry.created_by for threshold in line.thresholds for entry in threshold.history if entry.created_by is not None
        ]
    return authors
