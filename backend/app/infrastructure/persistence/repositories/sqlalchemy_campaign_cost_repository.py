from datetime import datetime
from decimal import Decimal

from sqlalchemy import exists, select, text
from sqlalchemy.orm import Session

from app.domain.repositories.campaign_cost_repository import CampaignCostTransaction
from app.domain.value_objects.campaign_cost import (
    CampaignMonth,
    ExtraCostEntry,
    FixedCostEntry,
    NewRebateException,
    RebateExceptionEntry,
)
from app.domain.value_objects.rebate import RebateExceptionMode
from app.domain.value_objects.review import ReviewCause
from app.infrastructure.persistence.models.campaign import (
    CampaignLinePeriodRecord,
    CampaignPeriodRecord,
    CampaignRecord,
)
from app.infrastructure.persistence.models.margin import (
    AppliedRateRecord,
    CampaignExtraCostRecord,
    CampaignFixedCostRecord,
    CampaignRebateExceptionRecord,
    MonthClosingRecord,
)
from app.infrastructure.persistence.repositories import sqlalchemy_review_repository as reviews
from app.infrastructure.persistence.repositories.sqlalchemy_margin_repositories import CLOSING_LOCK_NAMESPACE


def _month(record: CampaignPeriodRecord) -> CampaignMonth:
    return CampaignMonth(period_id=record.id, year=record.period_year, month=record.period_month)


def _fixed(record: CampaignFixedCostRecord, period: CampaignPeriodRecord) -> FixedCostEntry:
    return FixedCostEntry(
        entry_id=record.id, campaign_id=period.campaign_id, year=period.period_year, month=period.period_month,
        amount=record.amount, concept=record.concept, created_by=record.created_by, created_at=record.created_at,
    )


def _extra(record: CampaignExtraCostRecord) -> ExtraCostEntry:
    return ExtraCostEntry(
        entry_id=record.id, campaign_id=record.campaign_id, rate_per_thousand=record.rate_per_thousand,
        concept=record.concept, created_by=record.created_by, created_at=record.created_at,
    )


def _exception(record: CampaignRebateExceptionRecord) -> RebateExceptionEntry:
    return RebateExceptionEntry(
        entry_id=record.id, campaign_id=record.campaign_id, mode=RebateExceptionMode(record.mode), rate=record.rate,
        counts_towards_counter=record.counts_towards_counter, reason=record.reason, created_by=record.created_by,
        created_at=record.created_at,
    )


class SqlAlchemyCampaignCostTransaction(CampaignCostTransaction):
    """One database transaction on the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def campaign_exists(self, campaign_id: int) -> bool:
        return bool(self._session.scalar(select(exists().where(CampaignRecord.id == campaign_id))))

    def campaign_month(self, campaign_id: int, year: int, month: int) -> CampaignMonth | None:
        record = self._session.scalars(
            select(CampaignPeriodRecord).where(
                CampaignPeriodRecord.campaign_id == campaign_id, CampaignPeriodRecord.period_year == year,
                CampaignPeriodRecord.period_month == month,
                exists().where(CampaignLinePeriodRecord.campaign_period_id == CampaignPeriodRecord.id),
            ).order_by(CampaignPeriodRecord.id).limit(1)
        ).first()
        return None if record is None else _month(record)

    def months_with_a_flight_not_frozen(self, campaign_id: int) -> list[CampaignMonth]:
        flight = CampaignLinePeriodRecord
        not_frozen = exists().where(
            flight.campaign_period_id == CampaignPeriodRecord.id,
            ~exists().where(AppliedRateRecord.campaign_line_period_id == flight.id),
        )
        records = self._session.scalars(
            select(CampaignPeriodRecord).where(CampaignPeriodRecord.campaign_id == campaign_id, not_frozen)
            .order_by(CampaignPeriodRecord.period_year, CampaignPeriodRecord.period_month, CampaignPeriodRecord.id)
        )
        return [_month(record) for record in records]

    def lock_month(self, year: int, month: int) -> None:
        self._session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
            {"namespace": CLOSING_LOCK_NAMESPACE, "key": year * 100 + month},
        )

    def month_has_closing(self, year: int, month: int) -> bool:
        return bool(self._session.scalar(select(exists().where(
            MonthClosingRecord.period_year == year, MonthClosingRecord.period_month == month,
        ))))

    def add_fixed_cost(
        self, campaign_month: CampaignMonth, amount: Decimal, concept: str, user_id: int, at: datetime
    ) -> FixedCostEntry:
        record = CampaignFixedCostRecord(
            campaign_period_id=campaign_month.period_id, amount=amount, concept=concept, created_by=user_id,
            created_at=at,
        )
        self._session.add(record)
        self._session.flush()
        period = self._session.get(CampaignPeriodRecord, campaign_month.period_id)
        assert period is not None
        return _fixed(record, period)

    def add_extra_cost(
        self, campaign_id: int, rate_per_thousand: Decimal, concept: str, user_id: int, at: datetime
    ) -> ExtraCostEntry:
        record = CampaignExtraCostRecord(
            campaign_id=campaign_id, rate_per_thousand=rate_per_thousand, concept=concept, created_by=user_id,
            created_at=at,
        )
        self._session.add(record)
        self._session.flush()
        return _extra(record)

    def add_rebate_exception(
        self, campaign_id: int, exception: NewRebateException, user_id: int, at: datetime
    ) -> RebateExceptionEntry:
        record = CampaignRebateExceptionRecord(
            campaign_id=campaign_id, mode=exception.mode.value, rate=exception.rate,
            counts_towards_counter=exception.counts_towards_counter, reason=exception.reason, created_by=user_id,
            created_at=at,
        )
        self._session.add(record)
        self._session.flush()
        return _exception(record)

    def reopen_review_if_reviewed(self, period_id: int, cause: ReviewCause, user_id: int, at: datetime) -> None:
        reviews.reopen_campaign_period_if_reviewed(self._session, period_id, cause, user_id, at)

    def fixed_costs(self, campaign_id: int) -> list[tuple[CampaignMonth, list[FixedCostEntry]]]:
        rows = self._session.execute(
            select(CampaignFixedCostRecord, CampaignPeriodRecord)
            .join(CampaignPeriodRecord, CampaignPeriodRecord.id == CampaignFixedCostRecord.campaign_period_id)
            .where(CampaignPeriodRecord.campaign_id == campaign_id)
            .order_by(
                CampaignPeriodRecord.period_year, CampaignPeriodRecord.period_month, CampaignPeriodRecord.id,
                CampaignFixedCostRecord.id.desc(),
            )
        ).all()
        by_month: dict[int, tuple[CampaignMonth, list[FixedCostEntry]]] = {}
        for record, period in rows:
            by_month.setdefault(period.id, (_month(period), []))[1].append(_fixed(record, period))
        return list(by_month.values())

    def extra_costs(self, campaign_id: int) -> list[ExtraCostEntry]:
        records = self._session.scalars(
            select(CampaignExtraCostRecord).where(CampaignExtraCostRecord.campaign_id == campaign_id)
            .order_by(CampaignExtraCostRecord.id.desc())
        )
        return [_extra(record) for record in records]

    def rebate_exceptions(self, campaign_id: int) -> list[RebateExceptionEntry]:
        records = self._session.scalars(
            select(CampaignRebateExceptionRecord).where(CampaignRebateExceptionRecord.campaign_id == campaign_id)
            .order_by(CampaignRebateExceptionRecord.id.desc())
        )
        return [_exception(record) for record in records]

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
