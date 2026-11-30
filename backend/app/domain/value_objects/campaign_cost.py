"""The costs of a campaign as they are stored: every row with its author and its moment (finance/campaign-costs,
finance/rebate-exception). Rows are only added; the latest of a key is the one in force."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.domain.value_objects.rebate import RebateExceptionMode


@dataclass(frozen=True)
class CampaignMonth:
    """A campaign period: the campaign in one calendar month."""

    period_id: int
    year: int
    month: int


@dataclass(frozen=True)
class FixedCostEntry:
    entry_id: int
    campaign_id: int
    year: int
    month: int
    amount: Decimal
    concept: str
    created_by: int
    created_at: datetime


@dataclass(frozen=True)
class ExtraCostEntry:
    entry_id: int
    campaign_id: int
    rate_per_thousand: Decimal
    concept: str
    created_by: int
    created_at: datetime


@dataclass(frozen=True)
class RebateExceptionEntry:
    """A row of a campaign's rebate exceptions. `schedule` returns the campaign to its scale: it has no rate and no
    flag."""

    entry_id: int
    campaign_id: int
    mode: RebateExceptionMode
    rate: Decimal | None
    counts_towards_counter: bool | None
    reason: str
    created_by: int
    created_at: datetime

    @property
    def is_an_exception(self) -> bool:
        return self.mode is not RebateExceptionMode.SCHEDULE


@dataclass(frozen=True)
class NewRebateException:
    """A rebate exception to store, already validated by the request: a rate only with `fixed_rate`, a flag with every
    mode but `schedule`."""

    mode: RebateExceptionMode
    rate: Decimal | None
    counts_towards_counter: bool | None
    reason: str

    def __post_init__(self) -> None:
        if (self.mode is RebateExceptionMode.FIXED_RATE) != (self.rate is not None):
            raise ValueError("a fixed rate needs its rate, and only a fixed rate has one")
        if (self.mode is RebateExceptionMode.SCHEDULE) != (self.counts_towards_counter is None):
            raise ValueError("every mode but schedule says whether the campaign adds to its counter")
        if not self.reason.strip():
            raise ValueError("an exception needs its reason")


@dataclass(frozen=True)
class CampaignCosts:
    """Every row of a campaign's costs, latest first: the fixed costs by month (in calendar order), the extra costs and
    the rebate exceptions. The first row of each is the one in force."""

    campaign_id: int
    fixed_costs: tuple[tuple[CampaignMonth, tuple[FixedCostEntry, ...]], ...]
    extra_costs: tuple[ExtraCostEntry, ...]
    rebate_exceptions: tuple[RebateExceptionEntry, ...]
