from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal

from app.domain.value_objects.campaign_cost import (
    CampaignMonth,
    ExtraCostEntry,
    FixedCostEntry,
    NewRebateException,
    RebateExceptionEntry,
)
from app.domain.value_objects.review import ReviewCause


class CampaignCostTransaction(ABC):
    """The transactional boundary of writing a cost of a campaign: the cost and the reopenings it causes land whole or
    not at all."""

    @abstractmethod
    def campaign_exists(self, campaign_id: int) -> bool: ...

    @abstractmethod
    def campaign_month(self, campaign_id: int, year: int, month: int) -> CampaignMonth | None:
        """The campaign period of the month, or None when the campaign has no flight in it."""

    @abstractmethod
    def months_with_a_flight_not_frozen(self, campaign_id: int) -> list[CampaignMonth]:
        """The campaign periods holding a flight no closing froze, in calendar order."""

    @abstractmethod
    def lock_month(self, year: int, month: int) -> None:
        """Serialise this write with the closing of the month and with the other edits of it, until the end."""

    @abstractmethod
    def month_has_closing(self, year: int, month: int) -> bool:
        """Whether the month holds a closing header."""

    @abstractmethod
    def add_fixed_cost(
        self, campaign_month: CampaignMonth, amount: Decimal, concept: str, user_id: int, at: datetime
    ) -> FixedCostEntry: ...

    @abstractmethod
    def add_extra_cost(
        self, campaign_id: int, rate_per_thousand: Decimal, concept: str, user_id: int, at: datetime
    ) -> ExtraCostEntry: ...

    @abstractmethod
    def add_rebate_exception(
        self, campaign_id: int, exception: NewRebateException, user_id: int, at: datetime
    ) -> RebateExceptionEntry: ...

    @abstractmethod
    def reopen_review_if_reviewed(self, period_id: int, cause: ReviewCause, user_id: int, at: datetime) -> None:
        """Return the campaign month to pending review when it was reviewed, naming the cost and no flight, in this very
        transaction (finance/monthly-review)."""

    @abstractmethod
    def fixed_costs(self, campaign_id: int) -> list[tuple[CampaignMonth, list[FixedCostEntry]]]:
        """Every fixed cost of the campaign by month, months in calendar order, rows latest first."""

    @abstractmethod
    def extra_costs(self, campaign_id: int) -> list[ExtraCostEntry]:
        """Every extra cost of the campaign, latest first."""

    @abstractmethod
    def rebate_exceptions(self, campaign_id: int) -> list[RebateExceptionEntry]:
        """Every rebate exception of the campaign, latest first."""

    @abstractmethod
    def commit(self) -> None: ...

    @abstractmethod
    def rollback(self) -> None: ...
