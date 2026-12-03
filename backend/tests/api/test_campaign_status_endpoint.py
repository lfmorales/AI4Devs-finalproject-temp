"""GET /campaign-status: running flights of active campaigns, flags, ordering, no cost, open to operations, business, finance and trading."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.infrastructure.persistence.models.alert_settings import (
    CampaignMeasurementSettingRecord,
    QualityThresholdSettingRecord,
)
from app.infrastructure.persistence.models.campaign import CampaignLinePeriodRecord, CampaignLineRecord
from app.infrastructure.persistence.models.identity import UserRecord
from app.presentation.dependencies import providers
from app.presentation.schemas.campaign_status import CampaignStatusResponse
from tests.fixtures.delivery_data import (
    CONTRACTED_IMPRESSIONS,
    add_line_to_campaign,
    insert_campaign_line,
    insert_delivery,
    insert_ingestion_batch,
    insert_user,
    put_line_on_channel,
    replace_flights,
)
from tests.fixtures.margin_data import set_volume

TODAY = date(2026, 8, 11)  # D; D-1 is 10 August
COST_WORDS = ("cost", "cpm", "margin", "rebate", "revenue", "price")


@pytest.fixture
def business_client(client_for_roles):
    client = client_for_roles("business")
    client.app.dependency_overrides[providers.get_today] = lambda: TODAY
    return client


def _rows(client) -> list[dict]:
    response = client.get("/campaign-status")
    assert response.status_code == 200
    return response.json()


def _by_campaign(rows: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["campaign"]["name"], []).append(row)
    return grouped


def test_a_running_flight_is_listed_with_every_figure(business_client, test_db_session):
    line = insert_campaign_line(test_db_session, campaign_name="Spring")
    insert_delivery(test_db_session, line, date(2026, 8, 10), 40_000, insert_ingestion_batch(test_db_session))

    [row] = _rows(business_client)

    assert row["campaign"]["name"] == "Spring" and row["agency"]["name"] == "Spring agency"
    assert row["line_number"] == 1
    assert row["flight"] == {
        "id": row["flight"]["id"], "campaign_period_id": row["flight"]["campaign_period_id"], "year": 2026,
        "month": 8, "start": "2026-08-01", "end": "2026-08-31",
    }
    assert isinstance(row["flight"]["id"], int)
    assert row["contracted_impressions"] == CONTRACTED_IMPRESSIONS
    assert row["delivered_impressions"] == 40_000
    assert row["delivery_ratio"] == pytest.approx(0.04)
    assert row["pacing"]["days_remaining"] == 21
    assert row["pacing"]["expected_impressions"] == pytest.approx(CONTRACTED_IMPRESSIONS * 10 / 31)
    assert row["pacing"]["deviation"] == pytest.approx(40_000 / (CONTRACTED_IMPRESSIONS * 10 / 31) - 1)


def test_contracted_and_delivered_are_distinct_and_delivered_counts_from_the_flight_start(business_client, test_db_session):
    line = insert_campaign_line(test_db_session)
    replace_flights(test_db_session, line, [(date(2026, 8, 5), date(2026, 8, 31))])
    batch = insert_ingestion_batch(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 4), 9_000, batch)
    insert_delivery(test_db_session, line, date(2026, 8, 5), 100, batch)

    [row] = _rows(business_client)

    assert (row["contracted_impressions"], row["delivered_impressions"]) == (CONTRACTED_IMPRESSIONS, 100)


def test_a_finished_flight_and_one_not_started_are_not_listed(business_client, test_db_session):
    line = insert_campaign_line(test_db_session)
    replace_flights(test_db_session, line, [(date(2026, 8, 1), date(2026, 8, 9)), (date(2026, 8, 11), date(2026, 8, 31))])

    assert _rows(business_client) == []


def test_a_campaign_that_is_not_active_is_not_listed(business_client, test_db_session):
    insert_campaign_line(test_db_session, status="paused")

    assert _rows(business_client) == []


def test_a_line_with_two_flights_lists_only_the_one_containing_d_minus_1(business_client, test_db_session):
    line = insert_campaign_line(test_db_session, end_date=date(2026, 9, 30))
    replace_flights(test_db_session, line, [(date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))])

    [row] = _rows(business_client)

    assert row["flight"]["month"] == 8


def test_a_line_with_zero_impressions_in_a_running_flight_raises_the_pacing_flag(business_client, test_db_session):
    line = insert_campaign_line(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 10), 0, insert_ingestion_batch(test_db_session))

    [row] = _rows(business_client)

    assert row["delivered_impressions"] == 0
    assert row["pacing_flag"] is True
    assert row["pacing"]["status"] == "under_delivering"
    assert row["missing_data_flag"] is False  # a row of zeros is data received


def test_a_campaign_whose_latest_delivery_predates_d_minus_1_has_missing_data(business_client, test_db_session):
    line = insert_campaign_line(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 9), 500, insert_ingestion_batch(test_db_session))

    [row] = _rows(business_client)

    assert row["missing_data_flag"] is True


def test_a_campaign_with_no_delivery_at_all_has_missing_data(business_client, test_db_session):
    insert_campaign_line(test_db_session)

    [row] = _rows(business_client)

    assert row["missing_data_flag"] is True


def test_two_lines_of_a_campaign_repeat_the_same_missing_data_flag(business_client, test_db_session):
    first = insert_campaign_line(test_db_session)
    second = add_line_to_campaign(test_db_session, first, 2)
    # Only the second line delivers, on D-1: the campaign has data, so neither row is flagged.
    insert_delivery(test_db_session, second, date(2026, 8, 10), 5, insert_ingestion_batch(test_db_session))

    rows = _rows(business_client)

    assert [r["line_number"] for r in rows] == [1, 2]
    assert [r["missing_data_flag"] for r in rows] == [False, False]


def test_rows_with_a_flag_come_first_then_agency_campaign_and_line(business_client, test_db_session):
    batch = insert_ingestion_batch(test_db_session)
    ok_line = insert_campaign_line(test_db_session, campaign_name="A fine")
    insert_delivery(test_db_session, ok_line, date(2026, 8, 10), CONTRACTED_IMPRESSIONS * 10 // 31, batch)
    insert_campaign_line(test_db_session, campaign_name="Z stalled")

    names = [row["campaign"]["name"] for row in _rows(business_client)]

    assert names == ["Z stalled", "A fine"]


def test_no_field_of_the_response_is_a_cost_figure(business_client, test_db_session):
    line = insert_campaign_line(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 10), 40_000, insert_ingestion_batch(test_db_session))

    def names_in(value) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {n for v in value.values() for n in names_in(v)}
        if isinstance(value, list):
            return {n for v in value for n in names_in(v)}
        return set()

    def schema_names(model) -> set[str]:
        found: set[str] = set()
        for name, field in model.model_fields.items():
            found.add(name)
            annotation = field.annotation
            if hasattr(annotation, "model_fields"):
                found |= schema_names(annotation)
        return found

    returned = names_in(_rows(business_client))
    declared = schema_names(CampaignStatusResponse)

    assert returned and declared
    assert not [n for n in returned | declared if any(word in n.lower() for word in COST_WORDS)]


@pytest.mark.parametrize("role", ["operations", "business", "finance", "trading"])
def test_each_of_the_four_roles_may_read_the_status_and_gets_no_money_field(
    client_for_roles: Callable[..., TestClient], test_db_session: Session, role: str
) -> None:
    line = insert_campaign_line(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 10), 40_000, insert_ingestion_batch(test_db_session))
    client = client_for_roles(role)
    cast(FastAPI, client.app).dependency_overrides[providers.get_today] = lambda: TODAY

    response = client.get("/campaign-status")

    assert response.status_code == 200
    rows = response.json()
    assert rows

    def names_in(value: object) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {name for item in value.values() for name in names_in(item)}
        if isinstance(value, list):
            return {name for item in value for name in names_in(item)}
        return set()

    assert not [name for name in names_in(rows) if any(word in name.lower() for word in COST_WORDS)]


@pytest.mark.parametrize("roles", [()])
def test_a_user_without_any_role_is_forbidden(client_for_roles: Callable[..., TestClient], roles: tuple[str, ...]) -> None:
    response = client_for_roles(*roles).get("/campaign-status")

    assert response.status_code == 403
    assert set(response.json()) == {"code", "message"}


def test_a_request_without_a_token_is_unauthenticated(client):
    response = client.get("/campaign-status")

    assert response.status_code == 401
    assert set(response.json()) == {"code", "message"}


def _dooh_line(session: Session, name: str = "Billboard") -> int:
    """A DOOH flight of 300,000 contracted OTS that delivered 95,000.75 OTS over 4,800 impressions up to D-1."""
    line = insert_campaign_line(session, campaign_name=name, delivery_metric="ots")
    set_volume(session, line, 300_000)
    batch = insert_ingestion_batch(session)
    insert_delivery(session, line, date(2026, 8, 5), 2_400, batch, ots=Decimal("40000.2500"))
    insert_delivery(session, line, date(2026, 8, 10), 2_400, batch, ots=Decimal("55000.5000"))
    return line


def test_a_dooh_row_carries_ots_and_impressions_separately(business_client: TestClient, test_db_session: Session) -> None:
    _dooh_line(test_db_session)

    [row] = _rows(business_client)

    assert row["contracted_impressions"] == 300_000
    assert row["delivery_metric"] == "ots"
    assert row["delivered"] == "95000.7500"
    assert row["delivered_impressions"] == 4_800


def test_a_ctv_row_carries_impressions_in_both_fields_whatever_its_ots(
    business_client: TestClient, test_db_session: Session
) -> None:
    line = insert_campaign_line(test_db_session, campaign_name="Connected TV", delivery_metric="impressions")
    insert_delivery(
        test_db_session, line, date(2026, 8, 10), 50_000, insert_ingestion_batch(test_db_session),
        ots=Decimal("50000.0000"),
    )

    [row] = _rows(business_client)

    assert row["delivery_metric"] == "impressions"
    assert row["delivered"] == "50000.0000"
    assert row["delivered_impressions"] == 50_000


def test_delivered_is_always_a_text_with_four_decimals(business_client: TestClient, test_db_session: Session) -> None:
    insert_campaign_line(test_db_session, campaign_name="Nothing delivered yet")

    [row] = _rows(business_client)

    assert row["delivered"] == "0.0000" and isinstance(row["delivered"], str)


def test_the_delivery_ratio_stays_a_number_on_the_delivered_volume(
    business_client: TestClient, test_db_session: Session
) -> None:
    _dooh_line(test_db_session)

    [row] = _rows(business_client)

    assert isinstance(row["delivery_ratio"], float)
    assert row["delivery_ratio"] == pytest.approx(95_000.75 / 300_000)


def test_a_trading_user_reads_the_ots_of_a_dooh_row_and_finds_no_money_field_at_any_depth(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    trading = client_for_roles("trading")
    trading.app.dependency_overrides[providers.get_today] = lambda: TODAY
    _dooh_line(test_db_session)
    # A target line whose delivery carries every amount Equativ reports: none of them may reach trading.
    _target_line_with_reported_amounts(test_db_session)

    rows = _rows(trading)
    [row] = [r for r in rows if r["delivery_metric"] == "ots"]
    [target_row] = [r for r in rows if r["volume_commitment"] == "target"]

    assert row["delivered"] == "95000.7500" and row["delivery_metric"] == "ots"
    assert row["volume_commitment"] == "committed"

    def keys_of(value: object) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {key for item in value.values() for key in keys_of(item)}
        if isinstance(value, list):
            return {key for item in value for key in keys_of(item)}
        return set()

    # The reported revenue, the buyer's spend, the gross and the data costs are money too.
    money_words = (
        *COST_WORDS, "platform", "amount", "rate", "fee", "euro", "money", "spend", "price", "gross", "buyer",
        "reported", "data_cost",
    )
    names = keys_of(rows)
    assert {"campaign", "flight", "pacing", "delivered", "delivery_metric", "volume_commitment"} <= names
    assert not [name for name in names if any(word in name.lower() for word in money_words)]
    # No value of the target row is one of the amounts stored for it.
    assert not {str(value) for value in _leaf_values(target_row)} & {
        "4400.00", "4400.000000", "5500.00", "5500.000000", "1.25", "1.250000",
    }


def _target_line_with_reported_amounts(session: Session) -> int:
    """A target line that delivered 40,000 impressions on D-1 with every amount Equativ reports."""
    line = insert_campaign_line(session, campaign_name="Target with amounts")
    session.execute(update(CampaignLineRecord).where(CampaignLineRecord.id == line).values(volume_commitment="target"))
    insert_delivery(
        session, line, date(2026, 8, 10), 40_000, insert_ingestion_batch(session), buyer_spend=Decimal("5500.000000"),
        reported_revenue=Decimal("4400.000000"), third_party_data_cost=Decimal("0.25"),
        audience_data_cost=Decimal("1.00"),
    )
    return line


def _leaf_values(value: object) -> list[object]:
    """Every value of a response that is not itself an object or a list, however nested."""
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _leaf_values(item)]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _leaf_values(item)]
    return [value]


def test_every_row_carries_the_commitment_of_its_line(business_client: TestClient, test_db_session: Session) -> None:
    committed = insert_campaign_line(test_db_session, campaign_name="Both commitments")
    target = add_line_to_campaign(test_db_session, committed, 2)
    test_db_session.execute(
        update(CampaignLineRecord).where(CampaignLineRecord.id == target).values(volume_commitment="target")
    )

    rows = _rows(business_client)

    assert sorted((row["line_number"], row["volume_commitment"]) for row in rows) == [(1, "committed"), (2, "target")]


# --- The carry-over and the delivery target (campaign/carryover, campaign/daily-status) ------------------------------


def _carry_over(session: Session, line_id: int, volume: int, billable: bool = False) -> None:
    """Write a carry-over, its reason and its billable flag on the flight of the line, as the service will."""
    user_id = session.query(UserRecord.id).filter_by(email="carryover-author@example.com").scalar() or insert_user(
        session, "carryover-author@example.com"
    )
    session.execute(
        update(CampaignLinePeriodRecord).where(CampaignLinePeriodRecord.campaign_line_id == line_id).values(
            carryover=volume, carryover_reason="Recuperar lo no entregado en julio", carryover_set_by=user_id,
            carryover_set_at=date(2026, 8, 2), carryover_billable=billable,
            carryover_billable_set_by=user_id if billable else None,
            carryover_billable_set_at=date(2026, 8, 3) if billable else None,
        )
    )
    session.flush()


def _names(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {name for item in value.values() for name in _names(item)}
    if isinstance(value, list):
        return {name for item in value for name in _names(item)}
    return set()


SECRET_WORDS = ("billable", "reason", "adjust", "set_by", "set_at", "author")


def _line_with_a_carry_over(session: Session, billable: bool = False) -> int:
    line = insert_campaign_line(session, campaign_name="With carry-over")
    set_volume(session, line, 500_000)
    _carry_over(session, line, 100_000, billable)
    return line


@pytest.mark.parametrize("role", ["operations", "business", "finance", "trading"])
def test_a_row_with_a_carry_over_carries_it_and_its_delivery_target_for_every_role(
    client_for_roles: Callable[..., TestClient], test_db_session: Session, role: str
) -> None:
    _line_with_a_carry_over(test_db_session)
    client = client_for_roles(role)
    cast(FastAPI, client.app).dependency_overrides[providers.get_today] = lambda: TODAY

    [row] = _rows(client)

    assert (row["contracted_impressions"], row["carryover"], row["delivery_target"]) == (500_000, 100_000, 600_000)


@pytest.mark.parametrize("role", ["operations", "business", "finance", "trading"])
def test_no_role_receives_the_billable_flag_the_reason_or_an_amount_with_a_carry_over(
    client_for_roles: Callable[..., TestClient], test_db_session: Session, role: str
) -> None:
    _line_with_a_carry_over(test_db_session, billable=True)
    client = client_for_roles(role)
    cast(FastAPI, client.app).dependency_overrides[providers.get_today] = lambda: TODAY

    rows = _rows(client)
    names = _names(rows)

    assert {"carryover", "delivery_target"} <= names
    assert not [name for name in names if any(word in name.lower() for word in (*SECRET_WORDS, *COST_WORDS))]
    assert not [leaf for leaf in _leaf_values(rows) if isinstance(leaf, str) and "Recuperar" in leaf]


def test_the_declared_schema_has_no_billable_flag_reason_or_adjustment() -> None:
    def schema_names(model) -> set[str]:  # type: ignore[no-untyped-def]
        found: set[str] = set()
        for name, field in model.model_fields.items():
            found.add(name)
            if hasattr(field.annotation, "model_fields"):
                found |= schema_names(field.annotation)
        return found

    names = schema_names(CampaignStatusResponse)

    assert {"carryover", "delivery_target"} <= names
    assert not [name for name in names if any(word in name.lower() for word in SECRET_WORDS)]


def test_a_flight_without_a_carry_over_has_a_delivery_target_equal_to_its_contracted_volume(
    business_client: TestClient, test_db_session: Session
) -> None:
    insert_campaign_line(test_db_session, campaign_name="Plain")

    [row] = _rows(business_client)

    assert (row["carryover"], row["delivery_target"]) == (0, row["contracted_impressions"])


def test_the_billable_flag_changes_nothing_a_row_shows(business_client: TestClient, test_db_session: Session) -> None:
    line = _line_with_a_carry_over(test_db_session, billable=False)
    [not_billable] = _rows(business_client)
    _carry_over(test_db_session, line, 100_000, billable=True)

    [billable] = _rows(business_client)

    assert billable == not_billable


def test_the_pacing_and_the_ratio_are_measured_against_the_delivery_target(
    business_client: TestClient, test_db_session: Session
) -> None:
    line = _line_with_a_carry_over(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 10), 190_000, insert_ingestion_batch(test_db_session))

    [row] = _rows(business_client)

    assert row["pacing"]["expected_impressions"] == pytest.approx(600_000 * 10 / 31)
    assert row["delivery_ratio"] == pytest.approx(190_000 / 600_000)


def test_the_flight_of_a_row_is_the_flight_that_receives_the_carry_over(
    business_client: TestClient, test_db_session: Session
) -> None:
    line = _line_with_a_carry_over(test_db_session)
    flight_id = test_db_session.query(CampaignLinePeriodRecord.id).filter_by(campaign_line_id=line).scalar()

    [row] = _rows(business_client)

    assert row["flight"]["id"] == flight_id


# The fields of desk-costs, and every word they are made of: none of them reaches the daily status.
DESK_COSTS_FIELDS = ("extra_cost", "fixed_cost", "extra_rate", "rebate_exception", "extra_cost_difference")


@pytest.mark.parametrize("role", ["operations", "business", "finance", "trading"])
def test_no_role_reads_a_cost_or_the_rebate_exception_of_a_campaign_in_the_daily_status(
    client_for_roles: Callable[..., TestClient], test_db_session: Session, role: str
) -> None:
    from app.infrastructure.persistence.models.margin import (
        CampaignExtraCostRecord,
        CampaignFixedCostRecord,
        CampaignRebateExceptionRecord,
    )
    from tests.fixtures.delivery_data import insert_user

    line = insert_campaign_line(test_db_session)
    insert_delivery(test_db_session, line, date(2026, 8, 10), 40_000, insert_ingestion_batch(test_db_session))
    flight = test_db_session.query(CampaignLinePeriodRecord).filter_by(campaign_line_id=line).one()
    campaign_id = test_db_session.get(CampaignLineRecord, line).campaign_id  # type: ignore[union-attr]
    author = insert_user(test_db_session, "costs@adops360.example.test")
    test_db_session.add_all([
        CampaignFixedCostRecord(campaign_period_id=flight.campaign_period_id, amount=Decimal("777.77"),
                                concept="Producción", created_by=author),
        CampaignExtraCostRecord(campaign_id=campaign_id, rate_per_thousand=Decimal("0.123456"), concept="Audiencia",
                                created_by=author),
        CampaignRebateExceptionRecord(campaign_id=campaign_id, mode="fixed_rate", rate=Decimal("0.054321"),
                                      counts_towards_counter=False, reason="Acuerdo", created_by=author),
    ])
    test_db_session.flush()
    client = client_for_roles(role)
    cast(FastAPI, client.app).dependency_overrides[providers.get_today] = lambda: TODAY

    response = client.get("/campaign-status")

    assert response.status_code == 200
    body = response.text
    assert response.json()
    assert not [name for name in DESK_COSTS_FIELDS if f'"{name}"' in body]
    assert not [word for word in ("exception", "extra", "fixed", "concept", "reason") if word in body.lower()]
    assert not [value for value in ("777.77", "0.123456", "0.054321", "Producción", "Audiencia", "Acuerdo") if value in body]


# --- the quality checks of a row (campaign/daily-status, campaign/quality-alerts) -----------------------------------------------


def _quality_line(
    session: Session, name: str, channel: str = "Directo", impressions: int = 5_000, clicks: int = 50,
    measurable: int = 5_000, viewable: int = 3_500,
) -> int:
    """A flight that paces exactly (15,500 contracted over 31 days, 10 elapsed) and delivered `impressions` on D-1."""
    line = insert_campaign_line(session, campaign_name=name)
    put_line_on_channel(session, line, channel)
    set_volume(session, line, 15_500)
    insert_delivery(
        session, line, date(2026, 8, 10), impressions, insert_ingestion_batch(session), clicks=clicks,
        measurable_impressions=measurable, viewable_impressions=viewable,
    )
    return line


def _campaign_of(session: Session, line: int) -> int:
    record = session.get(CampaignLineRecord, line)
    assert record is not None
    return record.campaign_id


def test_a_row_carries_its_quality_checks_with_value_threshold_source_and_denominator(
    business_client: TestClient, test_db_session: Session
) -> None:
    _quality_line(test_db_session, "Low CTR", impressions=120_000, clicks=420, measurable=100_000, viewable=70_000)

    [row] = _rows(business_client)

    assert row["quality_checks"] == [
        {"metric": "ctr", "status": "below_threshold", "value_pct": "0.35", "threshold_pct": "0.40",
         "threshold_source": "default", "denominator": 120_000},
        {"metric": "viewability", "status": "met", "value_pct": "70.00", "threshold_pct": "65.00",
         "threshold_source": "default", "denominator": 100_000},
    ]
    assert row["quality_flag"] is True
    assert row["measurement_campaign"] is False


def test_a_row_with_only_a_quality_warning_comes_first(business_client: TestClient, test_db_session: Session) -> None:
    _quality_line(test_db_session, "Aaa quiet", clicks=50)
    _quality_line(test_db_session, "Zzz low ctr", clicks=0)
    _quality_line(test_db_session, "Bbb quiet", clicks=50)

    rows = _rows(business_client)

    assert [(r["campaign"]["name"], r["quality_flag"], r["pacing_flag"], r["missing_data_flag"]) for r in rows] == [
        ("Zzz low ctr", True, False, False), ("Aaa quiet", False, False, False), ("Bbb quiet", False, False, False),
    ]


def test_a_dooh_row_and_a_row_of_a_measurement_campaign_carry_no_checks(
    business_client: TestClient, test_db_session: Session
) -> None:
    _quality_line(test_db_session, "Billboard", channel="DOOH", clicks=0)
    measured = _quality_line(test_db_session, "Measured", clicks=0)
    test_db_session.add(CampaignMeasurementSettingRecord(
        campaign_id=_campaign_of(test_db_session, measured), measurement=True,
        created_by=insert_user(test_db_session, "operations@example.com"),
    ))
    test_db_session.flush()

    rows = _by_campaign(_rows(business_client))

    [dooh], [measurement] = rows["Billboard"], rows["Measured"]
    assert (dooh["quality_checks"], dooh["quality_flag"], dooh["measurement_campaign"]) == ([], False, False)
    assert (measurement["quality_checks"], measurement["quality_flag"], measurement["measurement_campaign"]) == ([], False, True)


def test_a_threshold_recorded_for_the_campaign_shows_the_source_campaign(
    business_client: TestClient, test_db_session: Session
) -> None:
    # 0.44 % of the clicks: met against the default of 0.40, below the 0.55 of the campaign.
    line = _quality_line(test_db_session, "Own threshold", clicks=22)
    test_db_session.add(QualityThresholdSettingRecord(
        level="campaign", format_kind="display", metric="ctr", campaign_id=_campaign_of(test_db_session, line),
        threshold_pct=Decimal("0.55"), created_by=insert_user(test_db_session, "operations@example.com"),
    ))
    test_db_session.flush()

    [row] = _rows(business_client)

    ctr = next(check for check in row["quality_checks"] if check["metric"] == "ctr")
    assert (ctr["threshold_pct"], ctr["threshold_source"], ctr["status"]) == ("0.55", "campaign", "below_threshold")
    assert row["quality_flag"] is True


@pytest.mark.parametrize("role", ["operations", "business", "finance", "trading"])
def test_every_role_that_reads_the_status_receives_the_quality_checks(
    client_for_roles: Callable[..., TestClient], test_db_session: Session, role: str
) -> None:
    client = client_for_roles(role)
    client.app.dependency_overrides[providers.get_today] = lambda: TODAY
    _quality_line(test_db_session, "Low CTR", impressions=120_000, clicks=420, measurable=100_000, viewable=70_000)

    [row] = _rows(client)

    assert [(c["metric"], c["status"]) for c in row["quality_checks"]] == [("ctr", "below_threshold"), ("viewability", "met")]
    assert row["quality_flag"] is True


def test_trading_receives_the_quality_checks_and_no_money_or_target_margin_field_at_any_depth(
    client_for_roles: Callable[..., TestClient], test_db_session: Session
) -> None:
    trading = client_for_roles("trading")
    trading.app.dependency_overrides[providers.get_today] = lambda: TODAY
    _quality_line(test_db_session, "Low CTR", impressions=120_000, clicks=420, measurable=100_000, viewable=70_000)

    rows = _rows(trading)

    [row] = rows
    assert row["quality_flag"] is True and row["quality_checks"][0]["value_pct"] == "0.35"
    names = {name.lower() for name in _names(rows)}
    assert {"quality_checks", "quality_flag", "measurement_campaign", "threshold_pct", "threshold_source"} <= names
    money_words = (*COST_WORDS, "platform", "amount", "fee", "euro", "money", "spend", "gross", "buyer", "reported", "data_cost")
    assert not [name for name in names if any(word in name for word in money_words)]
    assert not [name for name in names if "target_margin" in name or name in {"target_check", "evaluated_margin_pct"}]
