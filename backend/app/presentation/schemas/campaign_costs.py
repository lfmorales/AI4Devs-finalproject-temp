"""The costs of a campaign: the fixed cost of a month, the extra cost per thousand and the rebate exception
(finance/campaign-costs, finance/rebate-exception). Only operations writes them and only operations and finance read
them: business and trading receive none of them."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, PlainSerializer, StrictBool, model_validator

from app.domain.value_objects.campaign_cost import (
    CampaignCosts,
    CampaignMonth,
    ExtraCostEntry,
    FixedCostEntry,
    RebateExceptionEntry,
)
from app.presentation.schemas.billing_adjustments import MoneyString

_MILLIONTH = Decimal("0.000001")

# A rate leaves as a decimal string with exactly six decimals, the precision it is stored with ("0.5" is "0.500000").
RateString = Annotated[Decimal, PlainSerializer(lambda value: format(value.quantize(_MILLIONTH), "f"), return_type=str)]


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


NotBlank = Annotated[str, AfterValidator(_not_blank)]


def _only_strings(value: object) -> object:
    """A cost is a decimal string: a JSON number, whole or not, is refused, since it may already have lost precision."""
    if not isinstance(value, str):
        raise ValueError("send amounts and rates as decimal strings, not as numbers")
    return value


DecimalText = Annotated[Decimal, BeforeValidator(_only_strings)]


class FixedCostRequest(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    amount: DecimalText = Field(
        ge=0, max_digits=18, decimal_places=2,
        description="Euros, a decimal string, zero or above, with at most two decimals. Zero removes the fixed cost.",
    )
    concept: NotBlank = Field(description="What it pays for. Mandatory: an empty or blank concept is refused.")


class ExtraCostRequest(BaseModel):
    rate_per_thousand: DecimalText = Field(
        ge=0, max_digits=18, decimal_places=6,
        description=(
            "Euros per thousand delivered impressions, a decimal string, zero or above, with at most six decimals. Only "
            "for a cost the DSP does not include in its own: the media cost of Adform already includes its fees and the "
            "data costs of Equativ are flagged apart. Zero removes it."
        ),
    )
    concept: NotBlank = Field(description="What it pays for. Mandatory: an empty or blank concept is refused.")


class RebateExceptionRequest(BaseModel):
    mode: Literal["none", "fixed_rate", "schedule"] = Field(
        description="`none`: no rebate; `fixed_rate`: a rebate of `rate`; `schedule`: back to the group's scale."
    )
    rate: DecimalText | None = Field(
        default=None, ge=0, le=1, decimal_places=6,
        description="Only with `fixed_rate`: a decimal string from 0 to 1 with at most six decimals (0.05 is 5 %).",
    )
    counts_towards_counter: StrictBool | None = Field(
        default=None,
        description="With `none` and `fixed_rate`, mandatory: whether the campaign's billing adds to its annual counter. "
        "Not given with `schedule`.",
    )
    reason: NotBlank = Field(description="Why. Mandatory: an empty or blank reason is refused.")

    @model_validator(mode="after")
    def _the_rate_and_the_flag_of_the_mode(self) -> "RebateExceptionRequest":
        if (self.mode == "fixed_rate") != (self.rate is not None):
            raise ValueError("a rate is given with fixed_rate, and only with it")
        if (self.mode == "schedule") != (self.counts_towards_counter is None):
            raise ValueError("counts_towards_counter is given with none and fixed_rate, and only with them")
        return self


class _Entry(BaseModel):
    id: int
    campaign_id: int
    created_by: int = Field(description="The user who recorded it.")
    created_by_name: str = Field(description="The name of that user, or the email when the name is blank.")
    created_at: datetime


class FixedCostResponse(_Entry):
    year: int
    month: int
    amount: MoneyString = Field(description="Euros, two decimals.")
    concept: str

    @classmethod
    def from_entry(cls, entry: FixedCostEntry, names: dict[int, str]) -> "FixedCostResponse":
        return cls(
            id=entry.entry_id, campaign_id=entry.campaign_id, year=entry.year, month=entry.month, amount=entry.amount,
            concept=entry.concept, created_by=entry.created_by, created_by_name=names.get(entry.created_by, ""),
            created_at=entry.created_at,
        )


class ExtraCostResponse(_Entry):
    rate_per_thousand: RateString = Field(description="Euros per thousand delivered impressions, six decimals.")
    concept: str

    @classmethod
    def from_entry(cls, entry: ExtraCostEntry, names: dict[int, str]) -> "ExtraCostResponse":
        return cls(
            id=entry.entry_id, campaign_id=entry.campaign_id, rate_per_thousand=entry.rate_per_thousand,
            concept=entry.concept, created_by=entry.created_by, created_by_name=names.get(entry.created_by, ""),
            created_at=entry.created_at,
        )


class RebateExceptionResponse(_Entry):
    mode: Literal["none", "fixed_rate", "schedule"]
    rate: RateString | None = Field(description="A fixed rate's only, six decimals; null with the other modes.")
    counts_towards_counter: bool | None = Field(
        description="Whether the campaign's billing adds to its annual counter; null with `schedule`."
    )
    reason: str

    @classmethod
    def from_entry(cls, entry: RebateExceptionEntry, names: dict[int, str]) -> "RebateExceptionResponse":
        return cls(
            id=entry.entry_id, campaign_id=entry.campaign_id, mode=entry.mode.value, rate=entry.rate,
            counts_towards_counter=entry.counts_towards_counter, reason=entry.reason, created_by=entry.created_by,
            created_by_name=names.get(entry.created_by, ""), created_at=entry.created_at,
        )


class FixedCostMonthResponse(BaseModel):
    year: int
    month: int
    in_force: FixedCostResponse = Field(description="The latest fixed cost of the month; an amount of zero removed it.")
    history: list[FixedCostResponse] = Field(description="Every fixed cost of the month, latest first.")


class ExtraCostHistoryResponse(BaseModel):
    in_force: ExtraCostResponse | None = Field(description="The latest extra rate; null when none was recorded.")
    history: list[ExtraCostResponse] = Field(description="Every extra rate of the campaign, latest first.")


class RebateExceptionHistoryResponse(BaseModel):
    in_force: RebateExceptionResponse | None = Field(
        description="The latest exception; null when none was recorded or the latest returns the campaign to its scale."
    )
    history: list[RebateExceptionResponse] = Field(description="Every exception of the campaign, latest first.")


class CampaignCostsResponse(BaseModel):
    campaign_id: int
    fixed_costs: list[FixedCostMonthResponse] = Field(
        description="Each month of the campaign that has a fixed cost, in calendar order."
    )
    extra_cost: ExtraCostHistoryResponse
    rebate_exception: RebateExceptionHistoryResponse

    @classmethod
    def from_costs(cls, costs: CampaignCosts, names: dict[int, str]) -> "CampaignCostsResponse":
        def month(campaign_month: CampaignMonth, entries: tuple[FixedCostEntry, ...]) -> FixedCostMonthResponse:
            history = [FixedCostResponse.from_entry(entry, names) for entry in entries]
            return FixedCostMonthResponse(
                year=campaign_month.year, month=campaign_month.month, in_force=history[0], history=history,
            )

        extra = [ExtraCostResponse.from_entry(entry, names) for entry in costs.extra_costs]
        exceptions = [RebateExceptionResponse.from_entry(entry, names) for entry in costs.rebate_exceptions]
        latest_exception = costs.rebate_exceptions[0] if costs.rebate_exceptions else None
        return cls(
            campaign_id=costs.campaign_id,
            fixed_costs=[month(campaign_month, entries) for campaign_month, entries in costs.fixed_costs],
            extra_cost=ExtraCostHistoryResponse(in_force=extra[0] if extra else None, history=extra),
            rebate_exception=RebateExceptionHistoryResponse(
                in_force=exceptions[0] if latest_exception is not None and latest_exception.is_an_exception else None,
                history=exceptions,
            ),
        )


def costs_authors(costs: CampaignCosts) -> list[int]:
    """Every author of the costs of a campaign, to name them."""
    return [
        *(entry.created_by for _, entries in costs.fixed_costs for entry in entries),
        *(entry.created_by for entry in costs.extra_costs),
        *(entry.created_by for entry in costs.rebate_exceptions),
    ]
