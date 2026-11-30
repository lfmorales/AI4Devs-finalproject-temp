from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import TypeVar

from app.domain.exceptions import CampaignCostError, CampaignNotFoundError
from app.domain.repositories.campaign_cost_repository import CampaignCostTransaction
from app.domain.value_objects.campaign_cost import (
    CampaignCosts,
    CampaignMonth,
    ExtraCostEntry,
    FixedCostEntry,
    NewRebateException,
    RebateExceptionEntry,
)
from app.domain.value_objects.review import ReviewCause

_Entry = TypeVar("_Entry")


class CampaignCostService:
    """Records the costs of a campaign and reads them, each write in one transaction (finance/campaign-costs,
    finance/rebate-exception).

    A write takes the locks of the months it touches before it checks or writes anything, the lock the closing takes:
    a closing never freezes a flight while its cost is written, and a write that waited for a closing finds the month
    as the closing left it. The months of a campaign are locked in ascending order, so two writes and a closing never
    wait for each other in a cycle. Each write reopens, in its own transaction, the reviewed months it changes.
    """

    def __init__(self, transaction: CampaignCostTransaction, now: Callable[[], datetime]) -> None:
        self._transaction = transaction
        self._now = now

    def record_fixed_cost(
        self, campaign_id: int, year: int, month: int, amount: Decimal, concept: str, user_id: int
    ) -> FixedCostEntry:
        """The fixed cost of a campaign month: refused in a month that holds a closing header."""
        return self._in_transaction(lambda: self._record_fixed_cost(campaign_id, year, month, amount, concept, user_id))

    def record_extra_cost(
        self, campaign_id: int, rate_per_thousand: Decimal, concept: str, user_id: int
    ) -> ExtraCostEntry:
        """The extra rate of a campaign: it prices the flights no closing froze."""
        return self._in_transaction(lambda: self._record_for_the_open_months(
            campaign_id, ReviewCause.EXTRA_COST, user_id,
            lambda at: self._transaction.add_extra_cost(campaign_id, rate_per_thousand, concept, user_id, at),
        ))

    def record_rebate_exception(
        self, campaign_id: int, exception: NewRebateException, user_id: int
    ) -> RebateExceptionEntry:
        """The rebate exception of a campaign: it prices the flights no closing froze."""
        return self._in_transaction(lambda: self._record_for_the_open_months(
            campaign_id, ReviewCause.REBATE_EXCEPTION, user_id,
            lambda at: self._transaction.add_rebate_exception(campaign_id, exception, user_id, at),
        ))

    def costs(self, campaign_id: int) -> CampaignCosts:
        """Every cost of the campaign with its history, latest first. Writes nothing."""
        self._require_campaign(campaign_id)
        return CampaignCosts(
            campaign_id=campaign_id,
            fixed_costs=tuple(
                (campaign_month, tuple(entries)) for campaign_month, entries in self._transaction.fixed_costs(campaign_id)
            ),
            extra_costs=tuple(self._transaction.extra_costs(campaign_id)),
            rebate_exceptions=tuple(self._transaction.rebate_exceptions(campaign_id)),
        )

    def _in_transaction(self, write: Callable[[], _Entry]) -> _Entry:
        try:
            entry = write()
        except BaseException:
            self._transaction.rollback()
            raise
        self._transaction.commit()
        return entry

    def _require_campaign(self, campaign_id: int) -> None:
        if not self._transaction.campaign_exists(campaign_id):
            raise CampaignNotFoundError(f"campaign {campaign_id} does not exist")

    def _record_fixed_cost(
        self, campaign_id: int, year: int, month: int, amount: Decimal, concept: str, user_id: int
    ) -> FixedCostEntry:
        self._require_campaign(campaign_id)
        campaign_month = self._transaction.campaign_month(campaign_id, year, month)
        if campaign_month is None:
            raise CampaignCostError("campaign_month_not_found", f"campaign {campaign_id} has no flight in {year}-{month:02d}")
        self._transaction.lock_month(year, month)
        # Under the lock: a closing that held it has written its header by now.
        if self._transaction.month_has_closing(year, month):
            raise CampaignCostError("month_closed", f"{year}-{month:02d} holds a closing header")
        at = self._now()
        entry = self._transaction.add_fixed_cost(campaign_month, amount, concept, user_id, at)
        self._reopen([campaign_month], ReviewCause.FIXED_COST, user_id, at)
        return entry

    def _record_for_the_open_months(
        self, campaign_id: int, cause: ReviewCause, user_id: int, add: Callable[[datetime], _Entry]
    ) -> _Entry:
        self._require_campaign(campaign_id)
        locked = self._transaction.months_with_a_flight_not_frozen(campaign_id)
        for campaign_month in sorted(locked, key=lambda item: (item.year, item.month)):
            self._transaction.lock_month(campaign_month.year, campaign_month.month)
        # Read again under the locks: a closing that held one may have frozen its flights meanwhile.
        locked_ids = {campaign_month.period_id for campaign_month in locked}
        open_months = [
            campaign_month for campaign_month in self._transaction.months_with_a_flight_not_frozen(campaign_id)
            if campaign_month.period_id in locked_ids
        ]
        at = self._now()
        entry = add(at)
        self._reopen(open_months, cause, user_id, at)
        return entry

    def _reopen(self, months: list[CampaignMonth], cause: ReviewCause, user_id: int, at: datetime) -> None:
        """Return each reviewed month to pending review, in this transaction: if a reopening fails, the cost is not
        written either."""
        for campaign_month in months:
            self._transaction.reopen_review_if_reviewed(campaign_month.period_id, cause, user_id, at)
