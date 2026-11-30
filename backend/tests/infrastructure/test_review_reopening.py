"""The reopening of a reviewed campaign month by an edit of the campaign itself, which names no flight (desk-costs).

A fixed cost, an extra cost or a rebate exception returns a reviewed campaign month to pending review, on the session
of the edit, so the reopening and the edit are written or lost together. A month that is not reviewed gets nothing.
"""

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.value_objects.review import ReviewCause
from app.infrastructure.persistence.models.campaign import CampaignLinePeriodRecord
from app.infrastructure.persistence.models.margin import CampaignPeriodReviewRecord
from app.infrastructure.persistence.repositories.sqlalchemy_review_repository import (
    reopen_campaign_period_if_reviewed,
)
from tests.fixtures.delivery_data import insert_campaign_line, insert_user

AT = datetime(2026, 10, 20, 9, 30)
COSTS = (ReviewCause.FIXED_COST, ReviewCause.EXTRA_COST, ReviewCause.REBATE_EXCEPTION)


def _period_of(session: Session, line_id: int) -> int:
    return session.scalars(
        select(CampaignLinePeriodRecord.campaign_period_id).where(CampaignLinePeriodRecord.campaign_line_id == line_id)
    ).one()


def _event(session: Session, period_id: int, kind: str, user_id: int, cause: str | None = None) -> None:
    session.add(CampaignPeriodReviewRecord(
        campaign_period_id=period_id, kind=kind, cause=cause, created_by=user_id, created_at=datetime(2026, 10, 1),
    ))
    session.flush()


def _events(session: Session, period_id: int) -> list[tuple[str, str | None, int | None, int, datetime]]:
    return [
        (event.kind, event.cause, event.campaign_line_period_id, event.created_by, event.created_at)
        for event in session.scalars(
            select(CampaignPeriodReviewRecord).where(CampaignPeriodReviewRecord.campaign_period_id == period_id)
            .order_by(CampaignPeriodReviewRecord.id)
        )
    ]


@pytest.mark.parametrize("cause", COSTS)
def test_a_reviewed_campaign_month_is_reopened_naming_the_cost_and_no_flight(
    rolled_back_session: Session, cause: ReviewCause
) -> None:
    period_id = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    user_id = insert_user(rolled_back_session)
    _event(rolled_back_session, period_id, "reviewed", user_id)

    wrote = reopen_campaign_period_if_reviewed(rolled_back_session, period_id, cause, user_id, AT)

    assert wrote is True
    assert _events(rolled_back_session, period_id)[-1] == ("reopened", cause.value, None, user_id, AT)


def test_a_campaign_month_without_a_review_gets_nothing(rolled_back_session: Session) -> None:
    period_id = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    user_id = insert_user(rolled_back_session)

    assert reopen_campaign_period_if_reviewed(rolled_back_session, period_id, ReviewCause.FIXED_COST, user_id, AT) is False
    assert _events(rolled_back_session, period_id) == []


def test_a_campaign_month_already_reopened_gets_nothing(rolled_back_session: Session) -> None:
    period_id = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    user_id = insert_user(rolled_back_session)
    _event(rolled_back_session, period_id, "reviewed", user_id)
    _event(rolled_back_session, period_id, "reopened", user_id, cause="withdrawn")

    assert reopen_campaign_period_if_reviewed(rolled_back_session, period_id, ReviewCause.EXTRA_COST, user_id, AT) is False
    assert len(_events(rolled_back_session, period_id)) == 2


def test_another_campaign_month_is_not_reopened(rolled_back_session: Session) -> None:
    period_id = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    other = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session, campaign_name="Other"))
    user_id = insert_user(rolled_back_session)
    _event(rolled_back_session, period_id, "reviewed", user_id)
    _event(rolled_back_session, other, "reviewed", user_id)

    reopen_campaign_period_if_reviewed(rolled_back_session, period_id, ReviewCause.REBATE_EXCEPTION, user_id, AT)

    assert [kind for kind, *_ in _events(rolled_back_session, other)] == ["reviewed"]


@pytest.mark.parametrize(
    "cause", [ReviewCause.ADJUSTMENT, ReviewCause.CARRYOVER, ReviewCause.CARRYOVER_BILLABLE, ReviewCause.WITHDRAWN]
)
def test_a_cause_that_is_not_a_cost_of_the_campaign_is_refused(rolled_back_session: Session, cause: ReviewCause) -> None:
    period_id = _period_of(rolled_back_session, insert_campaign_line(rolled_back_session))
    user_id = insert_user(rolled_back_session)
    _event(rolled_back_session, period_id, "reviewed", user_id)

    with pytest.raises(ValueError):
        reopen_campaign_period_if_reviewed(rolled_back_session, period_id, cause, user_id, AT)

    assert len(_events(rolled_back_session, period_id)) == 1
