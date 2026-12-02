"""GET /margin: campaigns, lines and flights with totals; closed, pending close, running; operations and finance only."""

from collections.abc import Callable, Iterator
from typing import Any
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.domain.services.flight_margin import round_amount
from app.infrastructure.persistence.models.campaign import CampaignLinePeriodRecord, CampaignLineRecord
from app.infrastructure.persistence.models.identity import UserRecord
from app.infrastructure.persistence.models.margin import (
    AppliedRateBracketRecord,
    AppliedRateRecord,
    CampaignExtraCostRecord,
    CampaignFixedCostRecord,
    CampaignRebateExceptionRecord,
    PlatformRateSettingRecord,
    RebateBracketRecord,
    RebateScheduleRecord,
)
from app.presentation.dependencies import providers
from tests.fixtures.delivery_data import (
    add_line_to_campaign,
    insert_campaign_line,
    insert_delivery,
    insert_ingestion_batch,
    insert_user,
    replace_flights,
)
from tests.fixtures.margin_data import add_schedule, group_of, make_month_closable, set_volume

SEPTEMBER_FIRST = date(2026, 9, 1)  # as_of is 31 August: August is over
AUGUST_11 = date(2026, 8, 11)       # as_of is 10 August: August is running
AMOUNTS = ("revenue", "media_cost", "rebate", "platform_cost", "margin")


def _client(client_for_roles, today: date, roles: tuple[str, ...] = ("finance",)):
    client = client_for_roles(*roles)
    client.app.dependency_overrides[providers.get_today] = lambda: today
    return client


def _get(client: TestClient, **params: object) -> dict[str, Any]:
    response = client.get("/margin", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _flights(body) -> list[dict]:
    return [f for c in body["campaigns"] for l in c["lines"] for f in l["flights"]]


def _count_rows(session) -> dict[str, int]:
    return {
        model.__tablename__: session.scalar(select(func.count()).select_from(model))
        for model in (AppliedRateRecord, AppliedRateBracketRecord, PlatformRateSettingRecord, RebateScheduleRecord, RebateBracketRecord)
    }


def _walk(value: object) -> Iterator[object]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def _deliver(session: Session, line_id: int, impressions: int, day: date = date(2026, 8, 5)) -> None:
    """A committed flight earns its billing (committed-billing-and-review): give it the delivery it bills."""
    insert_delivery(session, line_id, day, impressions, insert_ingestion_batch(session))


def test_a_flight_that_ended_and_is_not_closed_is_pending_close_and_provisional(client_for_roles, test_db_session):
    # It delivered its whole volume, so its billing is its contracted sale.
    _deliver(test_db_session, insert_campaign_line(test_db_session), 1_000_000)

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))
    (flight,) = _flights(body)

    assert flight["state"] == "pending_close"
    assert flight["provisional"] is True
    assert flight["revenue"] == "5000.00"
    assert body["as_of"] == "2026-08-31"


def test_a_closed_flight_is_read_from_what_was_frozen_and_is_not_provisional(client_for_roles, test_db_session):
    line_id = insert_campaign_line(test_db_session)
    _deliver(test_db_session, line_id, 1_000_000)  # billed 5,000.00 €, so a 25 % rebate of 1,250.00 €
    add_schedule(test_db_session, group_of(test_db_session, line_id), ("0", None, "0.25"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert client.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200

    (flight,) = _flights(_get(client))

    assert flight["state"] == "closed"
    assert flight["provisional"] is False
    assert flight["rebate"] == "1250.00"
    assert flight["rates"]["rebate_step"] == 6 and flight["rates"]["platform_rate"] == "1.000000"


# Changed by committed-billing-and-review: a running flight was pro-rated, 5,000 x 10 / 31; it now bills its delivery
# to date, 180,000 at 5.00 € = 900.00 €.
def test_a_running_flight_bills_its_delivery_to_date_and_is_provisional(client_for_roles, test_db_session):
    _deliver(test_db_session, insert_campaign_line(test_db_session), 180_000)

    (flight,) = _flights(_get(_client(client_for_roles, AUGUST_11)))

    assert flight["state"] == "running"
    assert flight["provisional"] is True
    assert Decimal(flight["revenue"]) == round_amount(Decimal("180000") / 1000 * 5) == Decimal("900.00")


def test_the_effective_rebate_rate_has_six_decimals_in_every_state(client_for_roles: Any, test_db_session: Session) -> None:
    # desk-costs: a running flight read 22 decimals and a closed one 12; the rate is a RateString like the others.
    line_id = insert_campaign_line(test_db_session, start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])
    _deliver(test_db_session, line_id, 300_000)
    _deliver(test_db_session, line_id, 100_000, date(2026, 9, 5))
    add_schedule(test_db_session, group_of(test_db_session, line_id), ("0", None, "0.10"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    (pending,) = _flights(_get(client))
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert client.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    client.app.dependency_overrides[providers.get_today] = lambda: date(2026, 9, 11)

    closed, running = _flights(_get(client))

    assert [pending["state"], closed["state"], running["state"]] == ["pending_close", "closed", "running"]
    assert [f["rates"]["effective_rebate_rate"] for f in (pending, closed, running)] == ["0.100000"] * 3


def test_a_flight_that_has_not_started_does_not_appear(client_for_roles, test_db_session):
    line_id = insert_campaign_line(test_db_session, start_date=date(2026, 8, 1), end_date=date(2026, 10, 31))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 10, 1), date(2026, 10, 31))])

    flights = _flights(_get(_client(client_for_roles, SEPTEMBER_FIRST)))

    assert [f["flight_start"] for f in flights] == ["2026-08-01"]


def test_a_line_with_a_closed_flight_and_a_running_one_shows_both_and_is_provisional(client_for_roles, test_db_session):
    line_id = insert_campaign_line(test_db_session, start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    client.post("/margin/closings", json={"year": 2026, "month": 8})
    client.app.dependency_overrides[providers.get_today] = lambda: date(2026, 9, 11)

    body = _get(client)
    (line,) = body["campaigns"][0]["lines"]

    assert [f["state"] for f in line["flights"]] == ["closed", "running"]
    assert line["totals"]["provisional"] is True
    assert Decimal(line["totals"]["revenue"]) == sum(Decimal(f["revenue"]) for f in line["flights"])
    assert body["campaigns"][0]["totals"]["provisional"] is True and body["totals"]["provisional"] is True


def test_totals_are_the_sum_of_their_detail_at_every_level(client_for_roles, test_db_session):
    first = insert_campaign_line(test_db_session)
    add_line_to_campaign(test_db_session, first, 2)
    insert_campaign_line(test_db_session, campaign_name="Second campaign")

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))

    for campaign in body["campaigns"]:
        for line in campaign["lines"]:
            for amount in AMOUNTS:
                assert Decimal(line["totals"][amount]) == sum(Decimal(f[amount]) for f in line["flights"])
        for amount in AMOUNTS:
            assert Decimal(campaign["totals"][amount]) == sum(Decimal(l["totals"][amount]) for l in campaign["lines"])
    for amount in AMOUNTS:
        assert Decimal(body["totals"][amount]) == sum(Decimal(c["totals"][amount]) for c in body["campaigns"])
    assert len(body["campaigns"]) == 2


def test_filters_by_year_month_and_campaign(client_for_roles, test_db_session):
    first = insert_campaign_line(test_db_session, campaign_name="Alpha")
    second = insert_campaign_line(test_db_session, campaign_name="Beta", start_date=date(2026, 7, 1), end_date=date(2026, 7, 31))
    replace_flights(test_db_session, second, [(date(2026, 7, 1), date(2026, 7, 31))])
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    campaign_ids = {c["name"]: c["campaign_id"] for c in _get(client)["campaigns"]}

    assert {f["period_month"] for f in _flights(_get(client, month=7))} == {7}
    assert _flights(_get(client, year=2025)) == []
    assert len(_flights(_get(client, year=2026, month=8))) == 1
    only_beta = _get(client, campaign_id=campaign_ids["Beta"])
    assert [c["name"] for c in only_beta["campaigns"]] == ["Beta"]
    assert first != second


def test_an_unknown_campaign_is_not_found(client_for_roles, test_db_session):
    response = _client(client_for_roles, SEPTEMBER_FIRST).get("/margin", params={"campaign_id": 999999})

    assert response.status_code == 404
    assert response.json()["code"] == "campaign_not_found"
    assert set(response.json()) == {"code", "message"}


def test_inactive_campaigns_are_included(client_for_roles, test_db_session):
    insert_campaign_line(test_db_session, status="inactive")

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))

    assert [c["status"] for c in body["campaigns"]] == ["inactive"]


def test_every_amount_is_a_decimal_string_and_no_float_appears_anywhere(client_for_roles, test_db_session):
    first = insert_campaign_line(test_db_session)
    _deliver(test_db_session, first, 1_000_000)  # a billing to put a rebate on
    add_schedule(test_db_session, group_of(test_db_session, first), ("0", "1000", "0.15"), ("1000", None, "0.2"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    client.post("/margin/closings", json={"year": 2026, "month": 8})

    body = _get(client)

    assert not [value for value in _walk(body) if isinstance(value, float)]
    for flight in _flights(body):
        assert all(isinstance(flight[amount], str) for amount in AMOUNTS)
    for totals in (body["totals"], body["campaigns"][0]["totals"]):
        assert all(isinstance(totals[amount], str) for amount in AMOUNTS)
    assert Decimal(_flights(body)[0]["rates"]["effective_rebate_rate"]) > 0


def test_below_cost_flights_are_counted_at_every_level_without_changing_totals(client_for_roles, test_db_session):
    first = insert_campaign_line(test_db_session)
    second = add_line_to_campaign(test_db_session, first, 2)
    batch = insert_ingestion_batch(test_db_session)
    insert_delivery(test_db_session, second, date(2026, 8, 10), 1000, batch, Decimal("9000.00"))  # costs more than 5,000

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))
    lines = body["campaigns"][0]["lines"]

    assert [line["totals"]["below_cost_count"] for line in lines] == [0, 1]
    assert [f["below_cost"] for f in _flights(body)] == [False, True]
    assert body["campaigns"][0]["totals"]["below_cost_count"] == 1 and body["totals"]["below_cost_count"] == 1
    assert Decimal(body["totals"]["margin"]) == sum(Decimal(f["margin"]) for f in _flights(body))
    assert Decimal(lines[1]["totals"]["margin"]) < 0


def test_reading_writes_nothing(client_for_roles, test_db_session):
    line_id = insert_campaign_line(test_db_session)
    add_schedule(test_db_session, group_of(test_db_session, line_id), ("0", None, "0.25"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    before = _count_rows(test_db_session)

    _get(client)
    _get(client, year=2026, month=8)

    assert _count_rows(test_db_session) == before
    assert before["applied_rates"] == 0
    assert not test_db_session.new and not test_db_session.dirty


def test_an_invalid_filter_is_code_and_message_only(client_for_roles, test_db_session):
    response = _client(client_for_roles, SEPTEMBER_FIRST).get("/margin", params={"month": 13})

    assert response.status_code == 422
    assert set(response.json()) == {"code", "message"}
    assert response.json()["code"] == "validation_error"


@pytest.mark.parametrize(
    ("role", "status"), [("operations", 200), ("finance", 200), ("business", 403), ("trading", 403)]
)
def test_each_role_gets_the_outcome_of_the_access_matrix_and_the_forbidden_ones_see_no_margin_field(
    client_for_roles, test_db_session, role, status
):
    insert_campaign_line(test_db_session)

    response = _client(client_for_roles, SEPTEMBER_FIRST, (role,)).get("/margin")

    assert response.status_code == status
    if status == 403:
        assert set(response.json()) == {"code", "message"}
        assert not any(word in response.text.lower() for word in ("revenue", "rebate", "margin", "cost"))


@pytest.mark.parametrize("roles", [(), ("business", "trading")])
def test_a_user_without_operations_or_finance_gets_403(client_for_roles, test_db_session, roles):
    insert_campaign_line(test_db_session)

    assert _client(client_for_roles, SEPTEMBER_FIRST, roles).get("/margin").status_code == 403


def test_a_request_without_a_token_is_unauthenticated(client):
    response = client.get("/margin")

    assert response.status_code == 401
    assert set(response.json()) == {"code", "message"}


def test_a_user_holding_an_accepted_role_among_others_reads_the_margin(client_for_roles, test_db_session):
    insert_campaign_line(test_db_session)

    assert _client(client_for_roles, SEPTEMBER_FIRST, ("trading", "operations")).get("/margin").status_code == 200


def test_delivery_is_aggregated_in_the_database_and_no_delivery_row_reaches_the_application(client_for_roles, test_db_session):
    from sqlalchemy import event

    line_id = insert_campaign_line(test_db_session)
    batch = insert_ingestion_batch(test_db_session)
    for day in range(1, 11):
        insert_delivery(test_db_session, line_id, date(2026, 8, day), 100, batch, Decimal("1.00"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    statements: list[str] = []
    bind = test_db_session.get_bind()

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(" ".join(statement.split()).lower())

    event.listen(bind, "before_cursor_execute", record)
    try:
        body = _get(client)
    finally:
        event.remove(bind, "before_cursor_execute", record)

    touching_delivery = [s for s in statements if "daily_deliveries" in s]
    assert touching_delivery, "the margin read should aggregate delivery"
    assert all("sum(daily_deliveries." in s for s in touching_delivery)
    assert not any(s.startswith("select daily_deliveries.") for s in touching_delivery)
    assert _flights(body)[0]["media_cost"] == "10.00"


# ---------------------------------------------------------------- delivered and delivery_metric on every level

def _dooh_campaign(session: Session, name: str, first_ots: str = "280000.5000", first_impressions: int = 12_000) -> tuple[int, int]:
    """A closed DOOH campaign: line 1 of 300,000 contracted OTS, line 2 of 5,000, over one August flight each."""
    first = insert_campaign_line(session, campaign_name=name, delivery_metric="ots")
    second = add_line_to_campaign(session, first, 2)
    set_volume(session, first, 300_000)
    set_volume(session, second, 5_000)
    batch = insert_ingestion_batch(session)
    insert_delivery(session, first, date(2026, 8, 10), first_impressions, batch, ots=Decimal(first_ots))
    insert_delivery(session, second, date(2026, 8, 10), 300, batch, ots=Decimal("1499.2500"))
    insert_delivery(session, first, date(2026, 9, 1), 7_777, batch, ots=Decimal("7777.0000"))  # outside the window
    return first, second


def test_a_closed_dooh_flight_reports_ots_and_impressions_separately(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    first, _ = _dooh_campaign(test_db_session, "Billboards")

    flight = next(f for f in _flights(_get(_client(client_for_roles, SEPTEMBER_FIRST))) if f["contracted_impressions"] == 300_000)

    assert flight["delivery_metric"] == "ots"
    assert flight["delivered"] == "280000.5000"
    assert flight["delivered_impressions"] == 12_000


def test_a_ctv_flight_reports_impressions_in_both_fields(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    line = insert_campaign_line(test_db_session, campaign_name="Connected TV")
    set_volume(test_db_session, line, 200_000)
    insert_delivery(
        test_db_session, line, date(2026, 8, 10), 198_500, insert_ingestion_batch(test_db_session),
        ots=Decimal("55.0000"),
    )

    (flight,) = _flights(_get(_client(client_for_roles, SEPTEMBER_FIRST)))

    assert (flight["delivery_metric"], flight["delivered"], flight["delivered_impressions"]) == (
        "impressions", "198500.0000", 198_500,
    )
    assert flight["contracted_impressions"] == 200_000


def test_a_line_and_a_campaign_add_their_flights_exactly_and_keep_the_one_metric(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    _dooh_campaign(test_db_session, "Billboards")

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))
    (campaign,) = body["campaigns"]

    assert [line["totals"]["delivered"] for line in campaign["lines"]] == ["280000.5000", "1499.2500"]
    assert {line["totals"]["delivery_metric"] for line in campaign["lines"]} == {"ots"}
    assert campaign["totals"]["delivered"] == "281499.7500"
    assert campaign["totals"]["delivered_impressions"] == 12_300
    assert campaign["totals"]["contracted_impressions"] == 305_000
    assert campaign["totals"]["delivery_metric"] == "ots"


def test_the_totals_of_one_metric_are_summed_with_that_metric(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    for name, impressions in (("First", 1_000), ("Second", 250)):
        line = insert_campaign_line(test_db_session, campaign_name=name)
        insert_delivery(test_db_session, line, date(2026, 8, 10), impressions, insert_ingestion_batch(test_db_session))

    totals = _get(_client(client_for_roles, SEPTEMBER_FIRST))["totals"]

    assert totals["delivery_metric"] == "impressions"
    assert totals["delivered"] == "1250.0000" and totals["delivered_impressions"] == 1_250
    assert totals["contracted_impressions"] == 2_000_000


def test_totals_that_mix_metrics_null_the_volumes_but_still_sum_impressions_and_amounts(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    _dooh_campaign(test_db_session, "Billboards")
    ctv = insert_campaign_line(test_db_session, campaign_name="Connected TV")
    set_volume(test_db_session, ctv, 200_000)
    insert_delivery(test_db_session, ctv, date(2026, 8, 10), 198_500, insert_ingestion_batch(test_db_session))

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))

    totals = body["totals"]
    assert totals["delivery_metric"] is None and totals["contracted_impressions"] is None and totals["delivered"] is None
    assert totals["delivered_impressions"] == 210_800
    assert Decimal(totals["revenue"]) == sum((Decimal(c["totals"]["revenue"]) for c in body["campaigns"]), Decimal(0))


def test_reading_and_closing_agree_on_the_volumes_of_a_dooh_flight(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    _dooh_campaign(test_db_session, "Billboards")
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    fields = ("contracted_impressions", "delivered", "delivered_impressions", "delivery_metric")

    before = [{name: f[name] for name in fields} for f in _flights(_get(client))]
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert client.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    after = [{name: f[name] for name in fields} for f in _flights(_get(client))]

    assert before == after and before[0]["delivered"] == "280000.5000"


# ---------------------------------------------------------------- the billable volume and the billing basis


def _flight_id(session: Session, line_id: int, month: int = 8) -> int:
    return int(session.scalars(
        select(CampaignLinePeriodRecord.id).where(
            CampaignLinePeriodRecord.campaign_line_id == line_id,
            func.extract("month", CampaignLinePeriodRecord.flight_start) == month,
        )
    ).one())


def _adjust(client: TestClient, flight_id: int, basis: str, amount: str | None = None) -> None:
    response = client.post(
        f"/billing/flights/{flight_id}/adjustments", json={"basis": basis, "amount": amount, "reason": "Acuerdo"},
    )
    assert response.status_code == 201, response.text


def test_a_flight_adjusted_to_its_contracted_volume_names_its_basis_and_bills_its_cap(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session)
    _deliver(test_db_session, line_id, 700_000)
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    _adjust(client, _flight_id(test_db_session, line_id), "contracted")

    (flight,) = _flights(_get(client))

    assert (flight["state"], flight["billing_basis"], flight["billable"], flight["revenue"]) == (
        "pending_close", "contracted", "1000000.0000", "5000.00",
    )


def test_the_cap_of_a_contracted_adjustment_includes_a_billable_carry_over(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    # July delivered 900,000 of its million: its 100,000 short are carried to August and made billable.
    line_id = insert_campaign_line(test_db_session, start_date=date(2026, 7, 1), end_date=date(2026, 8, 31))
    replace_flights(test_db_session, line_id, [(date(2026, 7, 1), date(2026, 7, 31)), (date(2026, 8, 1), date(2026, 8, 31))])
    _deliver(test_db_session, line_id, 900_000, date(2026, 7, 10))
    _deliver(test_db_session, line_id, 700_000)
    august = _flight_id(test_db_session, line_id)
    operations = _client(client_for_roles, SEPTEMBER_FIRST, roles=("operations",))
    carried = operations.put(f"/flights/{august}/carryover", json={"volume": 100_000, "reason": "Falta de julio"})
    assert carried.status_code == 200, carried.text
    assert operations.put(f"/billing/flights/{august}/carryover/billable", json={"billable": True}).status_code == 200
    _adjust(operations, august, "contracted")

    flights = {f["flight_id"]: f for f in _flights(_get(operations))}

    assert (flights[august]["billing_basis"], flights[august]["billable"], flights[august]["revenue"]) == (
        "contracted", "1100000.0000", "5500.00",
    )


def test_a_custom_billing_has_no_billable_volume(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session)
    _deliver(test_db_session, line_id, 700_000)
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    _adjust(client, _flight_id(test_db_session, line_id), "custom", "4200.00")

    (flight,) = _flights(_get(client))

    assert (flight["billing_basis"], flight["billable"], flight["revenue"]) == ("custom", None, "4200.00")


def test_a_closed_target_flight_bills_what_was_reported_with_no_billable_volume(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session)
    test_db_session.execute(
        update(CampaignLineRecord).where(CampaignLineRecord.id == line_id).values(volume_commitment="target")
    )
    insert_delivery(test_db_session, line_id, date(2026, 8, 30), 1_100_000, insert_ingestion_batch(test_db_session),
                    reported_revenue=Decimal("4400.00"), buyer_spend=Decimal("5500.00"))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert client.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200

    (flight,) = _flights(_get(client))

    assert (flight["state"], flight["revenue"], flight["billable"], flight["billing_basis"]) == (
        "closed", "4400.00", None, "reported",
    )


def test_no_level_above_the_flight_sums_the_billable_volume(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    first = insert_campaign_line(test_db_session)
    _deliver(test_db_session, first, 700_000)

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))

    (campaign,) = body["campaigns"]
    for totals in (campaign["lines"][0]["totals"], campaign["totals"], body["totals"]):
        assert "billable" not in totals and "billing_basis" not in totals


# ---------------------------------------------------------------- the extra cost and the fixed cost at every level (desk-costs)


def _campaign_of(session: Session, line_id: int) -> int:
    return int(session.get(CampaignLineRecord, line_id).campaign_id)  # type: ignore[union-attr]


def _period_of(session: Session, line_id: int, month: int = 8) -> int:
    return int(session.scalars(
        select(CampaignLinePeriodRecord.campaign_period_id).where(
            CampaignLinePeriodRecord.campaign_line_id == line_id,
            func.extract("month", CampaignLinePeriodRecord.flight_start) == month,
        )
    ).one())


def _costs(session: Session, line_id: int, *, fixed: dict[int, str] | None = None, extra: str | None = None,
           exception: tuple[str, str | None, bool] | None = None) -> None:
    """Record, as rows, the fixed cost of some months, the extra rate and the rebate exception of the line's campaign."""
    user_id = session.scalar(select(UserRecord.id).where(UserRecord.email == "costs@adops360.example.test")) or insert_user(
        session, "costs@adops360.example.test"
    )
    campaign_id = _campaign_of(session, line_id)
    for month, amount in (fixed or {}).items():
        session.add(CampaignFixedCostRecord(
            campaign_period_id=_period_of(session, line_id, month), amount=Decimal(amount), concept="Producción",
            created_by=user_id,
        ))
    if extra is not None:
        session.add(CampaignExtraCostRecord(
            campaign_id=campaign_id, rate_per_thousand=Decimal(extra), concept="Audiencia", created_by=user_id,
        ))
    if exception is not None:
        mode, rate, counts = exception
        session.add(CampaignRebateExceptionRecord(
            campaign_id=campaign_id, mode=mode, rate=None if rate is None else Decimal(rate),
            counts_towards_counter=counts, reason="Acuerdo", created_by=user_id,
        ))
    session.flush()


def _worked_flight(session: Session) -> int:
    """The committed flight of the example: 700,000 delivered of 1,000,000 at 5.00 € (3,500.00 €), 1,200.00 € of media
    cost, a flat 25 % rebate (875.00 €) and a platform cost of 700.00 €: a margin of 725.00 € before its costs."""
    line_id = insert_campaign_line(session)
    insert_delivery(session, line_id, date(2026, 8, 5), 700_000, insert_ingestion_batch(session), Decimal("1200.00"))
    add_schedule(session, group_of(session, line_id), ("0", None, "0.25"))
    return line_id


def test_the_worked_flight_reports_its_extra_cost_and_its_fixed_cost_at_every_level(
    client_for_roles: Any, test_db_session: Session
) -> None:
    line_id = _worked_flight(test_db_session)
    _costs(test_db_session, line_id, fixed={8: "500.00"}, extra="0.50")

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))
    (campaign,) = body["campaigns"]
    (flight,) = _flights(body)

    assert (flight["extra_cost"], flight["fixed_cost"], flight["margin"], flight["margin_pct"]) == (
        "350.00", "500.00", "-125.00", "-3.57",
    )
    assert flight["below_cost"] is True
    assert (flight["rates"]["extra_rate"], flight["rates"]["rebate_exception"]) == ("0.500000", None)
    for totals in (campaign["lines"][0]["totals"], campaign["totals"], body["totals"]):
        assert (totals["extra_cost"], totals["fixed_cost"], totals["margin"]) == ("350.00", "500.00", "-125.00")


def test_a_flight_without_costs_carries_zeros_and_no_exception(client_for_roles: Any, test_db_session: Session) -> None:
    _worked_flight(test_db_session)

    body = _get(_client(client_for_roles, SEPTEMBER_FIRST))
    (flight,) = _flights(body)

    assert (flight["extra_cost"], flight["fixed_cost"], flight["margin"]) == ("0.00", "0.00", "725.00")
    assert (flight["rates"]["extra_rate"], flight["rates"]["rebate_exception"]) == ("0.000000", None)
    assert (body["totals"]["extra_cost"], body["totals"]["fixed_cost"]) == ("0.00", "0.00")


def test_an_exempted_flight_reports_its_exception_at_step_zero(client_for_roles: Any, test_db_session: Session) -> None:
    line_id = _worked_flight(test_db_session)
    _costs(test_db_session, line_id, exception=("fixed_rate", "0.05", False))

    (flight,) = _flights(_get(_client(client_for_roles, SEPTEMBER_FIRST)))

    assert flight["rebate"] == "175.00"
    assert flight["rates"]["rebate_step"] == 0
    assert flight["rates"]["rebate_exception"] == {"mode": "fixed_rate", "rate": "0.050000", "counts_towards_counter": False}
    assert flight["rates"]["effective_rebate_rate"] == "0.050000"  # the exception's rate as stored


def test_a_closed_flight_reports_the_extra_rate_and_the_exception_its_closing_froze(
    client_for_roles: Any, test_db_session: Session
) -> None:
    line_id = _worked_flight(test_db_session)
    _costs(test_db_session, line_id, fixed={8: "500.00"}, extra="0.50", exception=("none", None, True))
    client = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert client.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    # Changed after the closing: the closed flight keeps what was frozen.
    _costs(test_db_session, line_id, extra="1.00", exception=("fixed_rate", "0.10", False))

    (flight,) = _flights(_get(client))

    assert flight["state"] == "closed"
    assert (flight["extra_cost"], flight["fixed_cost"], flight["rebate"]) == ("350.00", "500.00", "0.00")
    assert flight["rates"]["extra_rate"] == "0.500000"
    assert flight["rates"]["rebate_exception"] == {"mode": "none", "rate": None, "counts_towards_counter": True}
    assert flight["delivery_change"]["extra_cost_difference"] == "0.00"


def test_a_month_filtered_carries_its_own_fixed_cost_and_no_other(client_for_roles: Any, test_db_session: Session) -> None:
    line_id = insert_campaign_line(test_db_session, start_date=date(2026, 10, 1), end_date=date(2026, 11, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 10, 1), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 30))])
    _costs(test_db_session, line_id, fixed={10: "1000.00", 11: "300.00"})
    client = _client(client_for_roles, date(2026, 12, 2))

    october = _get(client, year=2026, month=10)
    november = _get(client, year=2026, month=11)
    both = _get(client, year=2026)

    assert october["campaigns"][0]["totals"]["fixed_cost"] == "1000.00"
    assert november["campaigns"][0]["totals"]["fixed_cost"] == "300.00"
    assert both["totals"]["fixed_cost"] == "1300.00"


@pytest.mark.parametrize("role", ["business", "trading"])
def test_business_and_trading_read_neither_the_margin_nor_the_costs(
    client_for_roles: Any, test_db_session: Session, role: str
) -> None:
    line_id = _worked_flight(test_db_session)
    _costs(test_db_session, line_id, fixed={8: "500.00"}, extra="0.50", exception=("none", None, True))
    client = _client(client_for_roles, SEPTEMBER_FIRST, roles=(role,))

    for response in (client.get("/margin"), client.get(f"/margin/campaigns/{_campaign_of(test_db_session, line_id)}/costs")):
        assert response.status_code == 403
        assert set(response.json()) == {"code", "message"}


# ---------------------------------------------------------------- the target margin (desk-alerts, finance/margin-reporting)
#
# The example of group 7: four campaigns of one August line each, on Directo (the display default of 40.00), Deal (a
# campaign target of 35.00), CTV (a line target of 90.00) and a DEMO Channel (a measurement campaign, no default). Each
# delivers its 1,000,000 contracted impressions: 5,000.00 € of revenue less 1,000.00 € of platform cost, a margin of
# 4,000.00 € (80.00 %) and 5,000.00 € before the platform cost (100.00 %).

TARGET_FLIGHT_FIELDS = {
    "target_margin_pct", "target_margin_source", "target_check", "margin_before_platform_cost",
    "margin_before_platform_cost_pct",
}
TARGET_TOTALS_FIELDS = {
    "target_margin_pct", "evaluated_margin_pct", "target_check", "target_check_provisional", "below_target_count",
    "target_evaluated_count", "margin_before_platform_cost", "margin_before_platform_cost_pct",
}


def _on_channel(session: Session, line_id: int, channel: str) -> None:
    from app.infrastructure.persistence.models.masters import ChannelRecord

    line = session.get(CampaignLineRecord, line_id)
    assert line is not None
    session.execute(text("INSERT INTO channels (name) VALUES (:name) ON CONFLICT DO NOTHING"), {"name": channel})
    line.channel_id = session.scalars(select(ChannelRecord.id).where(ChannelRecord.name == channel)).one()
    session.flush()


def _target_campaigns(session: Session) -> dict[str, tuple[int, int]]:
    """The four campaigns of the example, by channel, as (campaign, line); the values of each are recorded by operations."""
    lines: dict[str, tuple[int, int]] = {}
    for channel in ("Directo", "Deal", "CTV", "DEMO Channel"):
        line_id = insert_campaign_line(session, campaign_name=f"Target {channel}")
        _on_channel(session, line_id, channel)
        _deliver(session, line_id, 1_000_000)
        lines[channel] = (_campaign_of(session, line_id), line_id)
    return lines


def _set_targets(operations: TestClient, campaigns: dict[str, tuple[int, int]]) -> None:
    deal_campaign, _ = campaigns["Deal"]
    ctv_campaign, ctv_line = campaigns["CTV"]
    demo_campaign, _ = campaigns["DEMO Channel"]
    assert operations.post(f"/targets/campaigns/{deal_campaign}/target-margins",
                           json={"campaign_line_id": None, "target_margin_pct": "35.00"}).status_code == 201
    assert operations.post(f"/targets/campaigns/{ctv_campaign}/target-margins",
                           json={"campaign_line_id": ctv_line, "target_margin_pct": "90.00"}).status_code == 201
    assert operations.post(f"/targets/campaigns/{demo_campaign}/measurement", json={"measurement": True}).status_code == 201


def _by_name(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {campaign["name"].removeprefix("Target "): campaign for campaign in body["campaigns"]}


def _example(client_for_roles: Any, session: Session, today: date = SEPTEMBER_FIRST) -> tuple[TestClient, TestClient, dict[str, tuple[int, int]]]:
    campaigns = _target_campaigns(session)
    operations = client_for_roles("operations")
    _set_targets(operations, campaigns)
    finance = _client(client_for_roles, today)
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()
    return finance, operations, campaigns


def test_every_flight_carries_its_target_its_source_its_check_and_the_margin_before_the_platform_cost(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, _, _ = _example(client_for_roles, test_db_session)

    campaigns = _by_name(_get(finance))

    flights = {name: campaign["lines"][0]["flights"][0] for name, campaign in campaigns.items()}
    assert all(TARGET_FLIGHT_FIELDS <= set(flight) for flight in flights.values())
    assert {name: (f["target_margin_pct"], f["target_margin_source"], f["target_check"]) for name, f in flights.items()} == {
        "Directo": ("40.00", "default", "on_target"),
        "Deal": ("35.00", "campaign", "on_target"),
        "CTV": ("90.00", "line", "below_target"),
        "DEMO Channel": (None, None, "measurement_campaign"),
    }
    assert all(f["margin"] == "4000.00" and f["margin_pct"] == "80.00" for f in flights.values())
    assert all((f["margin_before_platform_cost"], f["margin_before_platform_cost_pct"]) == ("5000.00", "100.00")
               for f in flights.values())


def test_a_flight_below_its_target_makes_its_line_and_its_campaign_count_one(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, _, _ = _example(client_for_roles, test_db_session)

    ctv = _by_name(_get(finance))["CTV"]

    for level in (ctv["lines"][0]["totals"], ctv["totals"]):
        assert TARGET_TOTALS_FIELDS <= set(level)
        assert (level["target_margin_pct"], level["evaluated_margin_pct"], level["target_check"]) == (
            "90.00", "80.00", "below_target",
        )
        assert (level["below_target_count"], level["target_evaluated_count"]) == (1, 1)
        assert (level["margin_before_platform_cost"], level["margin_before_platform_cost_pct"]) == ("5000.00", "100.00")


def test_every_level_carries_its_weighted_target_and_a_measurement_campaign_is_not_evaluated(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, _, _ = _example(client_for_roles, test_db_session)

    campaigns = _by_name(_get(finance))

    assert {name: (c["totals"]["target_margin_pct"], c["totals"]["target_check"], c["measurement_campaign"])
            for name, c in campaigns.items()} == {
        "Directo": ("40.00", "on_target", False),
        "Deal": ("35.00", "on_target", False),
        "CTV": ("90.00", "below_target", False),
        "DEMO Channel": (None, "not_evaluated", True),
    }
    demo = campaigns["DEMO Channel"]["totals"]
    assert (demo["evaluated_margin_pct"], demo["below_target_count"], demo["target_evaluated_count"]) == (None, 0, 0)
    assert demo["target_check_provisional"] is False


def test_the_totals_weigh_three_channels_and_the_measurement_campaign_adds_revenue_and_margin_but_no_target(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, _, _ = _example(client_for_roles, test_db_session)

    totals = _get(finance)["totals"]

    # Revenue and margin hold the four campaigns; the target and the evaluated margin hold the three evaluated:
    # (5,000 x 40 + 5,000 x 35 + 5,000 x 90) / 15,000 = 55.00, and 12,000.00 € of 15,000.00 € = 80.00 %.
    assert (totals["revenue"], totals["margin"], totals["margin_pct"]) == ("20000.00", "16000.00", "80.00")
    assert (totals["target_margin_pct"], totals["evaluated_margin_pct"], totals["target_check"]) == (
        "55.00", "80.00", "on_target",
    )
    assert (totals["below_target_count"], totals["target_evaluated_count"]) == (1, 3)
    assert (totals["margin_before_platform_cost"], totals["margin_before_platform_cost_pct"]) == ("20000.00", "100.00")


def test_a_pending_close_check_is_provisional_and_a_closed_one_is_not(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, _, _ = _example(client_for_roles, test_db_session)
    pending = _get(finance)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200

    closed = _get(finance)

    assert pending["totals"]["target_check_provisional"] is True
    assert closed["totals"]["target_check_provisional"] is False
    assert all(not campaign["totals"]["target_check_provisional"] for campaign in closed["campaigns"])


def test_a_closed_month_reads_what_was_frozen_whatever_is_recorded_afterwards(
    client_for_roles: Any, test_db_session: Session
) -> None:
    finance, operations, campaigns = _example(client_for_roles, test_db_session)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    before = _get(finance)
    deal_campaign, _ = campaigns["Deal"]
    ctv_campaign, ctv_line = campaigns["CTV"]
    demo_campaign, _ = campaigns["DEMO Channel"]

    for family, pct in (("display", "70.00"), ("ctv", "10.00")):
        assert operations.post("/targets/defaults/target-margins",
                               json={"channel_family": family, "target_margin_pct": pct}).status_code == 201
    operations.post(f"/targets/campaigns/{deal_campaign}/target-margins", json={"campaign_line_id": None, "target_margin_pct": "20.00"})
    operations.post(f"/targets/campaigns/{ctv_campaign}/target-margins", json={"campaign_line_id": ctv_line, "target_margin_pct": None})
    operations.post(f"/targets/campaigns/{demo_campaign}/measurement", json={"measurement": False})
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()

    after = _get(finance)

    # Nothing moves, not even the flag of a campaign whose flights are all closed: it keeps the one frozen with them.
    assert _by_name(before)["DEMO Channel"]["measurement_campaign"] is True
    assert after == before
    flights = {name: campaign["lines"][0]["flights"][0] for name, campaign in _by_name(after).items()}
    assert (flights["CTV"]["target_margin_pct"], flights["CTV"]["target_check"]) == ("90.00", "below_target")
    assert flights["DEMO Channel"]["target_check"] == "measurement_campaign"
    assert all(not f["delivery_changed"] for f in flights.values())


def test_an_open_month_reads_the_value_in_force_and_the_closed_one_keeps_its_own(
    client_for_roles: Any, test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session, campaign_name="Two months", start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])
    _on_channel(test_db_session, line_id, "Directo")
    _deliver(test_db_session, line_id, 1_000_000)
    _deliver(test_db_session, line_id, 1_000_000, date(2026, 9, 5))
    operations = client_for_roles("operations")
    finance = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    finance.app.dependency_overrides[providers.get_today] = lambda: date(2026, 9, 11)

    def targets() -> list[tuple[str, str | None, str | None, str]]:
        (campaign,) = _get(finance)["campaigns"]
        return [(f["state"], f["target_margin_pct"], f["target_margin_source"], f["target_check"])
                for f in campaign["lines"][0]["flights"]]

    assert targets() == [("closed", "40.00", "default", "on_target"), ("running", "40.00", "default", "on_target")]
    assert operations.post("/targets/defaults/target-margins",
                           json={"channel_family": "display", "target_margin_pct": "90.00"}).status_code == 201
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()

    assert targets() == [("closed", "40.00", "default", "on_target"), ("running", "90.00", "default", "below_target")]


def test_a_campaign_with_a_flight_not_closed_carries_the_measurement_flag_in_force_and_its_closed_flight_the_frozen_one(
    client_for_roles: Any, test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session, campaign_name="Two months", start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])
    _on_channel(test_db_session, line_id, "Directo")
    _deliver(test_db_session, line_id, 1_000_000)
    _deliver(test_db_session, line_id, 1_000_000, date(2026, 9, 5))
    operations = client_for_roles("operations")
    finance = _client(client_for_roles, SEPTEMBER_FIRST)
    campaign_id = _campaign_of(test_db_session, line_id)
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": True}).status_code == 201
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    finance.app.dependency_overrides[providers.get_today] = lambda: date(2026, 9, 11)

    def read() -> tuple[bool, list[tuple[str, str]]]:
        (campaign,) = _get(finance)["campaigns"]
        return campaign["measurement_campaign"], [(f["state"], f["target_check"]) for f in campaign["lines"][0]["flights"]]

    assert read() == (True, [("closed", "measurement_campaign"), ("running", "measurement_campaign")])
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": False}).status_code == 201
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()

    assert read() == (False, [("closed", "measurement_campaign"), ("running", "on_target")])


def test_a_campaign_whose_closed_flights_were_frozen_with_different_flags_is_a_measurement_campaign(
    client_for_roles: Any, test_db_session: Session
) -> None:
    line_id = insert_campaign_line(test_db_session, campaign_name="Two months", start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line_id, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])
    _on_channel(test_db_session, line_id, "Directo")
    _deliver(test_db_session, line_id, 1_000_000)
    _deliver(test_db_session, line_id, 1_000_000, date(2026, 9, 5))
    operations = client_for_roles("operations")
    finance = _client(client_for_roles, SEPTEMBER_FIRST)
    campaign_id = _campaign_of(test_db_session, line_id)
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": True}).status_code == 201
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": False}).status_code == 201
    october_second = date(2026, 10, 2)
    make_month_closable(test_db_session, 2026, 9, None, october_second)
    finance.app.dependency_overrides[providers.get_today] = lambda: october_second
    assert finance.post("/margin/closings", json={"year": 2026, "month": 9}).status_code == 200

    (campaign,) = _get(finance)["campaigns"]

    assert [f["state"] for f in campaign["lines"][0]["flights"]] == ["closed", "closed"]
    assert [f["target_check"] for f in campaign["lines"][0]["flights"]] == ["measurement_campaign", "on_target"]
    assert campaign["measurement_campaign"] is True


def test_the_counts_and_the_weighted_target_of_every_level_use_the_flag_of_each_flight_and_not_the_one_the_campaign_shows(
    client_for_roles: Any, test_db_session: Session
) -> None:
    """August closed while the campaign was a measurement campaign, September open and the mark removed since."""
    august_line = insert_campaign_line(test_db_session, campaign_name="Mixed", start_date=date(2026, 8, 1), end_date=date(2026, 9, 30))
    september_line = add_line_to_campaign(test_db_session, august_line, 2)
    replace_flights(test_db_session, august_line, [(date(2026, 8, 1), date(2026, 8, 31))])
    replace_flights(test_db_session, september_line, [(date(2026, 9, 1), date(2026, 9, 30))])
    for line in (august_line, september_line):
        _on_channel(test_db_session, line, "Directo")
    _deliver(test_db_session, august_line, 1_000_000)
    _deliver(test_db_session, september_line, 1_000_000, date(2026, 9, 5))
    operations = client_for_roles("operations")
    finance = _client(client_for_roles, SEPTEMBER_FIRST)
    campaign_id = _campaign_of(test_db_session, august_line)
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": True}).status_code == 201
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    assert operations.post(f"/targets/campaigns/{campaign_id}/measurement", json={"measurement": False}).status_code == 201
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()
    alone = _get(finance, month=8)
    finance.app.dependency_overrides[providers.get_today] = lambda: date(2026, 9, 11)

    together = _get(finance)

    def counts(level: dict[str, Any]) -> dict[str, Any]:
        keys = ("target_margin_pct", "evaluated_margin_pct", "target_check", "below_target_count", "target_evaluated_count")
        return {key: level["totals"][key] if "totals" in level else level[key] for key in keys}

    (alone_campaign,) = alone["campaigns"]
    (campaign,) = together["campaigns"]
    august, september = campaign["lines"]
    # Read alone, the closed month is a measurement campaign and nothing is evaluated; the line of August reads the same
    # beside the open month, whatever the campaign shows now.
    assert alone_campaign["measurement_campaign"] is True
    assert counts(alone_campaign)["target_evaluated_count"] == 0
    assert counts(august) == counts(alone_campaign["lines"][0])
    assert [f["target_check"] for f in august["flights"]] == ["measurement_campaign"]
    assert counts(september)["target_evaluated_count"] == 1
    assert [f["target_check"] for f in september["flights"]] == ["on_target"]
    # The campaign and the totals count the open flight only, with its own target.
    assert campaign["measurement_campaign"] is False
    for level in (campaign, together):
        assert (level["totals"]["target_evaluated_count"], level["totals"]["below_target_count"]) == (1, 0)
        assert (level["totals"]["target_margin_pct"], level["totals"]["target_check"]) == ("40.00", "on_target")
        assert level["totals"]["evaluated_margin_pct"] == september["totals"]["evaluated_margin_pct"]


def test_a_flight_closed_before_this_change_has_no_target_and_reads_no_target(
    client_for_roles: Any, test_db_session: Session
) -> None:
    _deliver(test_db_session, insert_campaign_line(test_db_session), 1_000_000)
    finance = _client(client_for_roles, SEPTEMBER_FIRST)
    make_month_closable(test_db_session, 2026, 8, None, SEPTEMBER_FIRST)
    assert finance.post("/margin/closings", json={"year": 2026, "month": 8}).status_code == 200
    test_db_session.execute(text("SELECT set_config('session_replication_role', 'replica', true)"))
    test_db_session.execute(text("UPDATE applied_rates SET target_margin_pct = NULL, target_margin_source = NULL, measurement_campaign = false"))
    next(finance.app.dependency_overrides[providers.get_db_session]()).commit()

    (flight,) = _flights(_get(finance))

    assert (flight["target_margin_pct"], flight["target_margin_source"], flight["target_check"]) == (None, None, "no_target")


@pytest.mark.parametrize("role", ["business", "trading"])
def test_business_and_trading_receive_none_of_the_target_fields(
    client_for_roles: Any, test_db_session: Session, role: str
) -> None:
    _example(client_for_roles, test_db_session)
    client = _client(client_for_roles, SEPTEMBER_FIRST, (role,))

    margin = client.get("/margin")
    status_body = client.get("/campaign-status")

    assert margin.status_code == 403 and set(margin.json()) == {"code", "message"}
    assert status_body.status_code == 200
    keys = {key for item in _walk(status_body.json()) if isinstance(item, dict) for key in item}
    words = ("target_margin", "target_check", "target_evaluated", "evaluated_margin", "before_platform", "below_target")
    assert [key for key in keys if any(word in key for word in words)] == []
