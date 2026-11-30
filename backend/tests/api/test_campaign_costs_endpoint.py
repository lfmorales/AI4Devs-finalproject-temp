"""The costs of a campaign: POST .../fixed-costs, .../extra-costs and .../rebate-exceptions, and GET .../costs
(finance/campaign-costs, finance/rebate-exception).

The worked campaign: one committed line of 1,000,000 impressions at 5.00 € with a flight in September, one in October
and one in November 2026, each delivering 700,000 impressions at a media cost of 1,200.00 €, under a flat 25 % rebate
and a platform rate of 1.00 €. Each bills 3,500.00 € and has a margin of 725.00 €. D-1 is 1 December, so the three have
ended; a test that closes September closes it before writing a cost.
"""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.persistence.models.campaign import CampaignLinePeriodRecord, CampaignLineRecord
from app.infrastructure.persistence.models.margin import (
    CampaignExtraCostRecord,
    CampaignFixedCostRecord,
    CampaignPeriodReviewRecord,
    CampaignRebateExceptionRecord,
    MonthClosingRecord,
)
from app.infrastructure.persistence.repositories import sqlalchemy_review_repository as review_repository
from app.presentation.dependencies import providers
from tests.fixtures.delivery_data import insert_campaign_line, insert_delivery, insert_ingestion_batch, replace_flights
from tests.fixtures.margin_data import add_schedule, group_of, load_months_last_day, make_month_closable

SEPTEMBER = (date(2026, 9, 1), date(2026, 9, 30))
OCTOBER = (date(2026, 10, 1), date(2026, 10, 31))
NOVEMBER = (date(2026, 11, 1), date(2026, 11, 30))
AFTER_NOVEMBER = date(2026, 12, 2)  # D-1 is 1 December
CONCEPT = "Producción de creatividades"
REASON = "Campaña institucional sin extraprima pactada"
ENTRY_FIELDS = {"id", "campaign_id", "created_by", "created_by_name", "created_at"}
FIXED_FIELDS = ENTRY_FIELDS | {"year", "month", "amount", "concept"}
EXTRA_FIELDS = ENTRY_FIELDS | {"rate_per_thousand", "concept"}
EXCEPTION_FIELDS = ENTRY_FIELDS | {"mode", "rate", "counts_towards_counter", "reason"}
TABLES = (CampaignFixedCostRecord, CampaignExtraCostRecord, CampaignRebateExceptionRecord)


def _on(client: TestClient, today: date = AFTER_NOVEMBER) -> TestClient:
    """Pin D and confirm the data prepared so far: a refused request rolls the service back, and the test session joins
    an outer transaction through a savepoint, so what was only flushed would be lost with it."""
    overrides = client.app.dependency_overrides
    overrides[providers.get_today] = lambda: today
    next(overrides[providers.get_db_session]()).commit()
    return client


def _campaign(session: Session, name: str = "Costs", months: tuple[tuple[date, date], ...] = (SEPTEMBER, OCTOBER, NOVEMBER),
              rate: str = "0.25") -> tuple[int, int]:
    """The worked campaign with a flight in each of `months`; returns the campaign and its line."""
    line_id = insert_campaign_line(session, campaign_name=name, start_date=months[0][0], end_date=months[-1][1])
    replace_flights(session, line_id, list(months))
    batch = insert_ingestion_batch(session)
    for start, _ in months:
        insert_delivery(session, line_id, start.replace(day=10), 700_000, batch, Decimal("1200.00"))
        load_months_last_day(session, start.year, start.month)  # as a review and a closing require
    add_schedule(session, group_of(session, line_id), ("0", None, rate))
    campaign_id = int(session.get(CampaignLineRecord, line_id).campaign_id)  # type: ignore[union-attr]
    return campaign_id, line_id


def _fixed(client: TestClient, campaign_id: int, amount: object = "1000.00", month: object = 10, year: object = 2026,
           concept: object = CONCEPT) -> Any:
    body: dict[str, object] = {"year": year, "month": month, "amount": amount, "concept": concept}
    return client.post(f"/margin/campaigns/{campaign_id}/fixed-costs", json={k: v for k, v in body.items() if v is not None})


def _extra(client: TestClient, campaign_id: int, rate: object = "0.50", concept: object = "Activación de audiencia") -> Any:
    body: dict[str, object] = {"rate_per_thousand": rate, "concept": concept}
    return client.post(f"/margin/campaigns/{campaign_id}/extra-costs", json={k: v for k, v in body.items() if v is not None})


def _exception(client: TestClient, campaign_id: int, **body: object) -> Any:
    payload: dict[str, object] = {"mode": "fixed_rate", "rate": "0.05", "counts_towards_counter": False, "reason": REASON}
    payload.update(body)
    return client.post(
        f"/margin/campaigns/{campaign_id}/rebate-exceptions", json={k: v for k, v in payload.items() if v is not None},
    )


WRITES: dict[str, Callable[..., Any]] = {"fixed": _fixed, "extra": _extra, "exception": _exception}


def _rows(session: Session) -> dict[str, int]:
    session.expire_all()
    return {
        table.__tablename__: int(session.scalar(select(func.count()).select_from(table)) or 0) for table in TABLES
    }


NOTHING_WRITTEN = {"campaign_fixed_costs": 0, "campaign_extra_costs": 0, "campaign_rebate_exceptions": 0}


def _flights(client: TestClient, line_id: int) -> dict[str, dict[str, Any]]:
    """The flights of the line in `GET /margin`, by the month they start in."""
    body = client.get("/margin").json()
    return {
        flight["flight_start"][:7]: flight
        for campaign in body["campaigns"] for line in campaign["lines"] if line["campaign_line_id"] == line_id
        for flight in line["flights"]
    }


def _close_september(session: Session, client: TestClient) -> None:
    make_month_closable(session, 2026, 9, None, AFTER_NOVEMBER)
    assert _on(client).post("/margin/closings", json={"year": 2026, "month": 9}).status_code == 200


# ---------------------------------------------------------------- the fixed cost of a campaign month


def test_operations_records_the_fixed_cost_of_a_month(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    response = _fixed(operations, campaign_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == FIXED_FIELDS
    assert (body["campaign_id"], body["year"], body["month"], body["amount"], body["concept"]) == (
        campaign_id, 2026, 10, "1000.00", CONCEPT,
    )
    assert body["created_by_name"] == "Role Test User"
    assert _rows(test_db_session)["campaign_fixed_costs"] == 1


def test_the_fixed_cost_reaches_the_margin_of_its_month_whole(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    _fixed(operations, campaign_id, "500.00")

    flights = _flights(operations, line_id)
    # 725.00 − 500.00; September and November keep theirs.
    assert (flights["2026-09"]["margin"], flights["2026-10"]["margin"], flights["2026-11"]["margin"]) == (
        "725.00", "225.00", "725.00",
    )


def test_a_second_fixed_cost_of_the_month_replaces_the_first_and_zero_removes_it(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    _fixed(operations, campaign_id, "1000.00")
    _fixed(operations, campaign_id, "200.00", concept="Otro concepto")
    assert _flights(operations, line_id)["2026-10"]["margin"] == "525.00"  # 725.00 − 200.00, not − 1,200.00

    _fixed(operations, campaign_id, "0.00", concept="Anulado: lo paga el cliente")

    assert _flights(operations, line_id)["2026-10"]["margin"] == "725.00"
    assert _rows(test_db_session)["campaign_fixed_costs"] == 3


def test_a_month_without_flights_of_the_campaign_is_not_found(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = _fixed(_on(client_for_roles("operations")), campaign_id, month=12)

    assert (response.status_code, response.json()) == (
        404, {"code": "campaign_month_not_found", "message": response.json()["message"]},
    )
    assert _rows(test_db_session) == NOTHING_WRITTEN


def test_a_month_that_holds_a_closing_header_refuses_a_fixed_cost(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _close_september(test_db_session, operations)
    before = _flights(operations, line_id)["2026-09"]

    response = _fixed(operations, campaign_id, month=9)

    assert (response.status_code, response.json()["code"]) == (409, "month_closed")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == NOTHING_WRITTEN
    assert _flights(operations, line_id)["2026-09"] == before


def test_the_fixed_cost_takes_the_lock_of_its_month_before_it_checks_the_closing_and_writes(
    client_for_roles: Any, test_db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    calls = _spy(monkeypatch)

    assert _fixed(operations, campaign_id).status_code == 201

    assert calls == [("lock", (2026, 10)), ("closed", (2026, 10)), ("add", ())]


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, tuple[int, ...]]]:
    """Record, in order, the month locks the writes take, the closing checks and the inserts."""
    from app.infrastructure.persistence.repositories import sqlalchemy_campaign_cost_repository as repository

    calls: list[tuple[str, tuple[int, ...]]] = []
    transaction = repository.SqlAlchemyCampaignCostTransaction
    lock, closed = transaction.lock_month, transaction.month_has_closing
    adds = {name: getattr(transaction, name) for name in ("add_fixed_cost", "add_extra_cost", "add_rebate_exception")}

    def spy_lock(self: Any, year: int, month: int) -> None:
        calls.append(("lock", (year, month)))
        lock(self, year, month)

    def spy_closed(self: Any, year: int, month: int) -> bool:
        calls.append(("closed", (year, month)))
        return closed(self, year, month)

    def spy_add(name: str) -> Any:
        def add(self: Any, *args: Any, **kwargs: Any) -> Any:
            calls.append(("add", ()))
            return adds[name](self, *args, **kwargs)
        return add

    monkeypatch.setattr(transaction, "lock_month", spy_lock)
    monkeypatch.setattr(transaction, "month_has_closing", spy_closed)
    for name in adds:
        monkeypatch.setattr(transaction, name, spy_add(name))
    return calls


@pytest.mark.parametrize(
    "body",
    [
        {"amount": "1000.00", "concept": ""},
        {"amount": "1000.00", "concept": "   "},
        {"amount": "1000.00"},
        {"amount": "-1.00", "concept": CONCEPT},
        {"amount": "10.005", "concept": CONCEPT},
        {"amount": 100, "concept": CONCEPT},
        {"amount": "abc", "concept": CONCEPT},
        {"concept": CONCEPT},
        {"amount": "1000.00", "concept": CONCEPT, "month": 13},
        {"amount": "1000.00", "concept": CONCEPT, "year": 1999},
    ],
    ids=["empty-concept", "blank-concept", "no-concept", "negative", "three-decimals", "json-number", "text",
         "no-amount", "month-13", "year-1999"],
)
def test_an_invalid_fixed_cost_is_a_validation_error_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, body: dict[str, object]
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    payload: dict[str, object] = {"year": 2026, "month": 10}
    payload.update(body)

    response = _on(client_for_roles("operations")).post(f"/margin/campaigns/{campaign_id}/fixed-costs", json=payload)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == NOTHING_WRITTEN


# ---------------------------------------------------------------- the extra cost of a campaign


def test_operations_records_an_extra_cost(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = _extra(_on(client_for_roles("operations")), campaign_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == EXTRA_FIELDS
    assert (body["campaign_id"], body["rate_per_thousand"], body["concept"], body["created_by_name"]) == (
        campaign_id, "0.500000", "Activación de audiencia", "Role Test User",
    )


def test_the_latest_extra_rate_prices_every_flight_not_frozen_and_zero_removes_it(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    _extra(operations, campaign_id, "0.50")
    _extra(operations, campaign_id, "0.30")
    # 700,000 impressions at 0.30 € per thousand: 210.00 €.
    assert {month: flight["margin"] for month, flight in _flights(operations, line_id).items()} == {
        "2026-09": "515.00", "2026-10": "515.00", "2026-11": "515.00",
    }

    _extra(operations, campaign_id, "0", concept="Ya no se activa la audiencia")

    assert {flight["margin"] for flight in _flights(operations, line_id).values()} == {"725.00"}
    assert _rows(test_db_session)["campaign_extra_costs"] == 3


@pytest.mark.parametrize(
    "body",
    [
        {"rate_per_thousand": "0.50", "concept": ""},
        {"rate_per_thousand": "0.50", "concept": "   "},
        {"rate_per_thousand": "0.50"},
        {"rate_per_thousand": "-0.10", "concept": CONCEPT},
        {"rate_per_thousand": "0.1234567", "concept": CONCEPT},
        {"rate_per_thousand": 0.5, "concept": CONCEPT},
        {"concept": CONCEPT},
    ],
    ids=["empty-concept", "blank-concept", "no-concept", "negative", "seven-decimals", "json-number", "no-rate"],
)
def test_an_invalid_extra_cost_is_a_validation_error_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, body: dict[str, object]
) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = _on(client_for_roles("operations")).post(f"/margin/campaigns/{campaign_id}/extra-costs", json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == NOTHING_WRITTEN


# ---------------------------------------------------------------- the rebate exception of a campaign


def test_operations_exempts_a_campaign_from_the_rebate(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    response = _exception(operations, campaign_id, mode="none", rate=None, counts_towards_counter=True)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == EXCEPTION_FIELDS
    assert (body["mode"], body["rate"], body["counts_towards_counter"], body["reason"], body["created_by_name"]) == (
        "none", None, True, REASON, "Role Test User",
    )
    flight = _flights(operations, line_id)["2026-10"]
    # No rebate: 3,500.00 − 1,200.00 − 700.00.
    assert (flight["rebate"], flight["margin"]) == ("0.00", "1600.00")


def test_a_fixed_rate_prices_the_flights_not_frozen_and_the_scale_returns(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    response = _exception(operations, campaign_id)
    assert (response.status_code, response.json()["rate"], response.json()["counts_towards_counter"]) == (
        201, "0.050000", False,
    )
    # 5 % of 3,500.00 €.
    assert {flight["rebate"] for flight in _flights(operations, line_id).values()} == {"175.00"}

    back = _exception(operations, campaign_id, mode="schedule", rate=None, counts_towards_counter=None,
                      reason="Vuelve a la escala")

    assert (back.status_code, back.json()["mode"], back.json()["rate"], back.json()["counts_towards_counter"]) == (
        201, "schedule", None, None,
    )
    assert {flight["rebate"] for flight in _flights(operations, line_id).values()} == {"875.00"}


@pytest.mark.parametrize(
    "body",
    [
        {"mode": "fixed_rate", "rate": None},
        {"mode": "none", "rate": "0.05", "counts_towards_counter": True},
        {"mode": "none", "rate": None, "counts_towards_counter": None},
        {"mode": "schedule", "rate": None, "counts_towards_counter": True},
        {"mode": "schedule", "rate": "0.05", "counts_towards_counter": None},
        {"mode": "fixed_rate", "counts_towards_counter": None},
        {"rate": "1.5"},
        {"rate": "-0.01"},
        {"rate": "0.1234567"},
        {"rate": 0.05},
        {"reason": ""},
        {"reason": "   "},
        {"reason": None},
        {"mode": "other"},
        {"counts_towards_counter": "yes"},
    ],
    ids=["fixed-without-rate", "none-with-rate", "none-without-flag", "schedule-with-flag", "schedule-with-rate",
         "fixed-without-flag", "rate-above-1", "rate-below-0", "seven-decimals", "json-number", "empty-reason",
         "blank-reason", "no-reason", "unknown-mode", "flag-not-a-boolean"],
)
def test_an_invalid_exception_is_a_validation_error_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, body: dict[str, object]
) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = _exception(_on(client_for_roles("operations")), campaign_id, **body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == NOTHING_WRITTEN


# ---------------------------------------------------------------- what every write shares


@pytest.mark.parametrize("write", ["fixed", "extra", "exception"])
def test_an_unknown_campaign_is_not_found_and_nothing_is_written(
    client_for_roles: Any, test_db_session: Session, write: str
) -> None:
    operations = _on(client_for_roles("operations"))

    response = WRITES[write](operations, 999_999)

    assert (response.status_code, response.json()["code"]) == (404, "campaign_not_found")
    assert _rows(test_db_session) == NOTHING_WRITTEN


def test_an_extra_cost_and_an_exception_leave_a_closed_month_as_it_was(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _close_september(test_db_session, operations)
    before = _flights(operations, line_id)

    assert _extra(operations, campaign_id, "1.00").status_code == 201
    assert _exception(operations, campaign_id).status_code == 201

    after = _flights(operations, line_id)
    assert after["2026-09"] == before["2026-09"]  # not a figure moves
    # October and November: the rebate at 5 % (175.00) and an extra cost of 700.00 €.
    for month in ("2026-10", "2026-11"):
        assert (after[month]["rebate"], after[month]["margin"]) == ("175.00", "725.00")


def test_an_extra_cost_and_an_exception_lock_the_months_with_a_flight_not_frozen_in_order_before_writing(
    client_for_roles: Any, test_db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _close_september(test_db_session, operations)
    calls = _spy(monkeypatch)

    assert _extra(operations, campaign_id).status_code == 201
    assert _exception(operations, campaign_id).status_code == 201

    # September is frozen: it is neither locked nor reopened.
    locks = [("lock", (2026, 10)), ("lock", (2026, 11)), ("add", ())]
    assert calls == locks + locks


@pytest.mark.parametrize("role", ["finance", "business", "trading"])
def test_only_operations_writes_the_costs(client_for_roles: Any, test_db_session: Session, role: str) -> None:
    campaign_id, _ = _campaign(test_db_session)
    client = _on(client_for_roles(role))

    for response in (_fixed(client, campaign_id), _extra(client, campaign_id), _exception(client, campaign_id)):
        assert response.status_code == 403
        assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == NOTHING_WRITTEN


def test_a_request_without_a_token_is_unauthenticated(client: TestClient) -> None:
    for response in (_fixed(client, 1), _extra(client, 1), _exception(client, 1), client.get("/margin/campaigns/1/costs")):
        assert response.status_code == 401


def test_the_routes_answer_for_real_and_not_501(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    for response in (_fixed(operations, campaign_id), _extra(operations, campaign_id), _exception(operations, campaign_id),
                     operations.get(f"/margin/campaigns/{campaign_id}/costs")):
        assert response.status_code != 501


# ---------------------------------------------------------------- the reopening, in the transaction of the edit


def _review(client: TestClient, campaign_id: int, month: int) -> None:
    response = client.post("/billing/reviews", json={"campaign_id": campaign_id, "year": 2026, "month": month})
    assert response.status_code == 201, response.text


def _events(session: Session) -> list[tuple[int, str, str | None, int | None]]:
    session.expire_all()
    return [
        (event.campaign_period_id, event.kind, event.cause, event.campaign_line_period_id)
        for event in session.scalars(select(CampaignPeriodReviewRecord).order_by(CampaignPeriodReviewRecord.id))
    ]


def _periods(session: Session, line_id: int) -> dict[int, int]:
    """The campaign periods of the line, by month."""
    flights = session.scalars(
        select(CampaignLinePeriodRecord).where(CampaignLinePeriodRecord.campaign_line_id == line_id)
    ).all()
    return {flight.flight_start.month: flight.campaign_period_id for flight in flights}


def _reviewed_october_and_november_with_september_closed(
    client_for_roles: Any, session: Session
) -> tuple[TestClient, int, dict[int, int]]:
    campaign_id, line_id = _campaign(session)
    operations = _on(client_for_roles("operations"))
    _close_september(session, operations)
    _review(operations, campaign_id, 10)
    _review(operations, campaign_id, 11)
    return operations, campaign_id, _periods(session, line_id)


def test_a_fixed_cost_reopens_the_review_of_its_month_naming_no_flight(
    client_for_roles: Any, test_db_session: Session
) -> None:
    operations, campaign_id, periods = _reviewed_october_and_november_with_september_closed(
        client_for_roles, test_db_session
    )
    before = _events(test_db_session)

    assert _fixed(operations, campaign_id).status_code == 201

    assert _events(test_db_session)[len(before):] == [(periods[10], "reopened", "fixed_cost", None)]


@pytest.mark.parametrize(("write", "cause"), [("extra", "extra_cost"), ("exception", "rebate_exception")])
def test_an_extra_cost_or_an_exception_reopens_each_reviewed_month_with_a_flight_not_frozen(
    client_for_roles: Any, test_db_session: Session, write: str, cause: str
) -> None:
    operations, campaign_id, periods = _reviewed_october_and_november_with_september_closed(
        client_for_roles, test_db_session
    )
    before = _events(test_db_session)

    assert WRITES[write](operations, campaign_id).status_code == 201

    assert _events(test_db_session)[len(before):] == [
        (periods[10], "reopened", cause, None), (periods[11], "reopened", cause, None),
    ]


def test_a_cost_of_a_campaign_pending_review_writes_no_event(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    _fixed(operations, campaign_id)
    _extra(operations, campaign_id)
    _exception(operations, campaign_id)

    assert _events(test_db_session) == []


def test_a_refused_cost_does_not_reopen_the_review(client_for_roles: Any, test_db_session: Session) -> None:
    operations, campaign_id, _ = _reviewed_october_and_november_with_september_closed(client_for_roles, test_db_session)
    before = _events(test_db_session)

    assert _fixed(operations, campaign_id, amount="-1.00").status_code == 422
    assert _fixed(operations, campaign_id, month=9).status_code == 409
    assert _extra(operations, campaign_id, concept="").status_code == 422
    assert _exception(operations, campaign_id, mode="none", rate="0.05").status_code == 422

    assert _events(test_db_session) == before


def test_an_exception_does_not_reopen_another_campaign_of_its_group(client_for_roles: Any, test_db_session: Session) -> None:
    operations, campaign_id, _ = _reviewed_october_and_november_with_september_closed(client_for_roles, test_db_session)
    other_id, other_line = _campaign(test_db_session, name="Other", months=(OCTOBER,))
    _on(operations)
    _review(operations, other_id, 10)
    other_events = [event for event in _events(test_db_session) if event[0] == _periods(test_db_session, other_line)[10]]

    assert _exception(operations, campaign_id, counts_towards_counter=True).status_code == 201

    assert [event for event in _events(test_db_session) if event[0] == _periods(test_db_session, other_line)[10]] == (
        other_events
    )


@pytest.mark.parametrize("write", ["fixed", "extra", "exception"])
def test_when_the_reopening_fails_the_cost_is_not_written_either(
    client_for_roles: Any, test_db_session: Session, monkeypatch: pytest.MonkeyPatch, write: str
) -> None:
    operations, campaign_id, _ = _reviewed_october_and_november_with_september_closed(client_for_roles, test_db_session)
    before = _events(test_db_session)

    def fail(*args: Any, **kwargs: Any) -> bool:
        raise RuntimeError("the reopening failed")

    monkeypatch.setattr(review_repository, "reopen_campaign_period_if_reviewed", fail)

    with pytest.raises(RuntimeError):
        WRITES[write](operations, campaign_id)

    assert _rows(test_db_session) == NOTHING_WRITTEN
    assert _events(test_db_session) == before


# ---------------------------------------------------------------- the costs of a campaign, read with their history


def test_the_costs_of_a_campaign_are_read_with_their_history_latest_first(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _fixed(operations, campaign_id, "1000.00")
    _fixed(operations, campaign_id, "1200.00", concept="Segundo")
    _fixed(operations, campaign_id, "300.00", month=11)
    _extra(operations, campaign_id, "0.50")
    _extra(operations, campaign_id, "0.30")
    _exception(operations, campaign_id)

    response = _on(client_for_roles("finance")).get(f"/margin/campaigns/{campaign_id}/costs")

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"campaign_id", "fixed_costs", "extra_cost", "rebate_exception"}
    october, november = body["fixed_costs"]
    assert (october["year"], october["month"], october["in_force"]["amount"]) == (2026, 10, "1200.00")
    assert [item["amount"] for item in october["history"]] == ["1200.00", "1000.00"]
    assert [item["amount"] for item in november["history"]] == ["300.00"]
    assert body["extra_cost"]["in_force"]["rate_per_thousand"] == "0.300000"
    assert [item["rate_per_thousand"] for item in body["extra_cost"]["history"]] == ["0.300000", "0.500000"]
    assert body["rebate_exception"]["in_force"]["mode"] == "fixed_rate"
    assert len(body["rebate_exception"]["history"]) == 1
    every_item = [*october["history"], *november["history"], *body["extra_cost"]["history"],
                  *body["rebate_exception"]["history"]]
    assert all(item["created_by_name"] == "Role Test User" for item in every_item)
    assert set(october["history"][0]) == FIXED_FIELDS
    assert set(body["extra_cost"]["history"][0]) == EXTRA_FIELDS
    assert set(body["rebate_exception"]["history"][0]) == EXCEPTION_FIELDS


def test_a_campaign_whose_latest_exception_returns_to_the_scale_has_none_in_force(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _exception(operations, campaign_id)
    _exception(operations, campaign_id, mode="schedule", rate=None, counts_towards_counter=None, reason="Vuelve")

    body = operations.get(f"/margin/campaigns/{campaign_id}/costs").json()

    assert body["rebate_exception"]["in_force"] is None
    assert [item["mode"] for item in body["rebate_exception"]["history"]] == ["schedule", "fixed_rate"]


def test_a_campaign_without_costs_carries_none(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)

    body = _on(client_for_roles("operations")).get(f"/margin/campaigns/{campaign_id}/costs").json()

    assert body == {
        "campaign_id": campaign_id, "fixed_costs": [],
        "extra_cost": {"in_force": None, "history": []}, "rebate_exception": {"in_force": None, "history": []},
    }


def test_reading_the_costs_writes_nothing_and_an_unknown_campaign_is_not_found(
    client_for_roles: Any, test_db_session: Session
) -> None:
    operations = _on(client_for_roles("operations"))

    response = operations.get("/margin/campaigns/999999/costs")

    assert (response.status_code, response.json()["code"]) == (404, "campaign_not_found")
    assert _rows(test_db_session) == NOTHING_WRITTEN
    assert _events(test_db_session) == []
    assert test_db_session.scalar(select(func.count()).select_from(MonthClosingRecord)) == 0


@pytest.mark.parametrize("role", ["business", "trading"])
def test_business_and_trading_cannot_read_the_costs(client_for_roles: Any, test_db_session: Session, role: str) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = _on(client_for_roles(role)).get(f"/margin/campaigns/{campaign_id}/costs")

    assert response.status_code == 403
    assert set(response.json()) == {"code", "message"}
