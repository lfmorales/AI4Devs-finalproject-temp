"""The routes of the settings (campaign/alert-settings): the defaults, the values of a campaign and its lines and the
measurement flag are recorded by operations, read by operations and finance, only ever added, and never move an amount,
a month or a review.

Each campaign has one August line on a channel of the catalogue (the masters of the fixture hold Directo, Deal, DOOH and
CTV, the formats Banner and Video). A refused request rolls the service back, and the test session joins an outer
transaction through a savepoint, so a test confirms what it prepared before it sends one (`_on`).
"""

from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.infrastructure.persistence.models.alert_settings import (
    CampaignMeasurementSettingRecord,
    QualityThresholdSettingRecord,
    TargetMarginSettingRecord,
)
from app.infrastructure.persistence.models.campaign import CampaignLineRecord
from app.infrastructure.persistence.models.margin import CampaignPeriodReviewRecord
from app.infrastructure.persistence.models.masters import ChannelRecord, FormatRecord
from app.infrastructure.persistence.repositories import sqlalchemy_campaign_cost_repository as cost_repository
from app.infrastructure.persistence.repositories import sqlalchemy_margin_repositories as margin_repositories
from app.presentation.dependencies import providers
from tests.fixtures.delivery_data import (
    add_line_to_campaign,
    insert_campaign_line,
    insert_delivery,
    insert_ingestion_batch,
    insert_user,
)
from tests.fixtures.margin_data import load_months_last_day, review_month

TABLES = (TargetMarginSettingRecord, QualityThresholdSettingRecord, CampaignMeasurementSettingRecord)
INITIAL_ROWS = {"target_margin_settings": 3, "quality_threshold_settings": 5, "campaign_measurement_settings": 0}
TODAY = date(2026, 9, 1)
WRITE_FIELDS = {"id", "created_by", "created_by_name", "created_at"}
ROW_FIELDS = {"id", "value", "created_by", "created_by_name", "created_at"}


def _on(client: TestClient, today: date = TODAY) -> TestClient:
    overrides = client.app.dependency_overrides
    overrides[providers.get_today] = lambda: today
    next(overrides[providers.get_db_session]()).commit()
    return client


def _rows(session: Session) -> dict[str, int]:
    session.expire_all()
    return {
        table.__tablename__: int(session.scalar(select(func.count()).select_from(table)) or 0) for table in TABLES
    }


def _line_of(session: Session, line_id: int, channel: str, format_name: str) -> int:
    line = session.get(CampaignLineRecord, line_id)
    assert line is not None
    line.channel_id = session.scalars(select(ChannelRecord.id).where(ChannelRecord.name == channel)).one()
    line.format_id = session.scalars(select(FormatRecord.id).where(FormatRecord.name == format_name)).one()
    session.flush()
    return line_id


def _campaign(session: Session, name: str = "Settings", channel: str = "Directo", format_name: str = "Banner") -> tuple[int, int]:
    """A campaign with one August line on `channel` and `format_name`; returns the campaign and the line."""
    line_id = _line_of(session, insert_campaign_line(session, campaign_name=name), channel, format_name)
    line = session.get(CampaignLineRecord, line_id)
    assert line is not None
    return line.campaign_id, line_id


def _post(client: TestClient, path: str, body: dict[str, object]) -> Any:
    return client.post(path, json=body)


def _default_margin(client: TestClient, family: object = "display", pct: object = "42.00") -> Any:
    return _post(client, "/targets/defaults/target-margins", {"channel_family": family, "target_margin_pct": pct})


def _default_threshold(client: TestClient, kind: object = "video", metric: object = "ctr", pct: object = "0.15") -> Any:
    return _post(client, "/targets/defaults/quality-thresholds",
                 {"format_kind": kind, "metric": metric, "threshold_pct": pct})


def _margin(client: TestClient, campaign_id: int, pct: object = "35.00", line_id: int | None = None) -> Any:
    return _post(client, f"/targets/campaigns/{campaign_id}/target-margins",
                 {"campaign_line_id": line_id, "target_margin_pct": pct})


def _threshold(client: TestClient, campaign_id: int, metric: object = "viewability", pct: object = "60.00",
               line_id: int | None = None, kind: object = None) -> Any:
    body: dict[str, object] = {"campaign_line_id": line_id, "metric": metric, "threshold_pct": pct}
    if line_id is None:
        body["format_kind"] = "video" if kind is None else kind
    elif kind is not None:
        body["format_kind"] = kind
    return _post(client, f"/targets/campaigns/{campaign_id}/quality-thresholds", body)


def _measurement(client: TestClient, campaign_id: int, flag: object = True) -> Any:
    return _post(client, f"/targets/campaigns/{campaign_id}/measurement", {"measurement": flag})


WRITES: dict[str, Callable[[TestClient, int], Any]] = {
    "default_margin": lambda client, _campaign_id: _default_margin(client),
    "default_threshold": lambda client, _campaign_id: _default_threshold(client),
    "margin": lambda client, campaign_id: _margin(client, campaign_id),
    "threshold": lambda client, campaign_id: _threshold(client, campaign_id),
    "measurement": lambda client, campaign_id: _measurement(client, campaign_id),
}


# ---------------------------------------------------------------- permissions


@pytest.mark.parametrize("write", WRITES)
def test_operations_records_every_kind_of_value_and_the_routes_are_not_501(
    client_for_roles: Any, test_db_session: Session, write: str
) -> None:
    campaign_id, _ = _campaign(test_db_session)

    response = WRITES[write](_on(client_for_roles("operations")), campaign_id)

    assert response.status_code == 201
    assert response.status_code != 501


@pytest.mark.parametrize("role", ["finance", "business", "trading"])
def test_only_operations_writes_and_nothing_is_written_by_the_others(
    client_for_roles: Any, test_db_session: Session, role: str
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    client = _on(client_for_roles(role))
    before = _rows(test_db_session)

    for write in WRITES.values():
        response = write(client, campaign_id)
        assert response.status_code == 403
        assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == before


@pytest.mark.parametrize("role", ["operations", "finance"])
def test_operations_and_finance_read_both_routes(client_for_roles: Any, test_db_session: Session, role: str) -> None:
    campaign_id, _ = _campaign(test_db_session)
    client = _on(client_for_roles(role))

    for path in ("/targets/defaults", f"/targets/campaigns/{campaign_id}"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.status_code != 501


@pytest.mark.parametrize("role", ["business", "trading"])
def test_business_and_trading_read_neither_route(client_for_roles: Any, test_db_session: Session, role: str) -> None:
    campaign_id, _ = _campaign(test_db_session)
    client = _on(client_for_roles(role))

    for path in ("/targets/defaults", f"/targets/campaigns/{campaign_id}"):
        response = client.get(path)
        assert response.status_code == 403
        assert set(response.json()) == {"code", "message"}


def test_a_request_without_a_token_is_unauthenticated_on_every_route(client: TestClient) -> None:
    for write in WRITES.values():
        assert write(client, 1).status_code == 401
    assert client.get("/targets/defaults").status_code == 401
    assert client.get("/targets/campaigns/1").status_code == 401


# ---------------------------------------------------------------- the defaults


def test_operations_changes_the_video_ctr_without_touching_the_display_one(
    client_for_roles: Any, test_db_session: Session
) -> None:
    operations = _on(client_for_roles("operations"))

    response = _default_threshold(operations)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == WRITE_FIELDS | {"format_kind", "metric", "threshold_pct"}
    assert (body["format_kind"], body["metric"], body["threshold_pct"]) == ("video", "ctr", "0.15")
    assert body["created_by_name"] == "Role Test User"
    assert _rows(test_db_session)["quality_threshold_settings"] == INITIAL_ROWS["quality_threshold_settings"] + 1
    thresholds = {(entry["format_kind"], entry["metric"]): entry for entry in operations.get("/targets/defaults").json()["thresholds"]}
    assert thresholds[("video", "ctr")]["in_force"]["value"] == "0.15"
    assert thresholds[("display", "ctr")]["in_force"]["value"] == "0.40"


def test_operations_changes_the_default_target_margin_of_a_family(client_for_roles: Any, test_db_session: Session) -> None:
    operations = _on(client_for_roles("operations"))

    response = _default_margin(operations, "dooh", "27.5")

    assert response.status_code == 201
    assert set(response.json()) == WRITE_FIELDS | {"channel_family", "target_margin_pct"}
    assert (response.json()["channel_family"], response.json()["target_margin_pct"]) == ("dooh", "27.50")
    families = {entry["channel_family"]: entry["in_force"]["value"] for entry in operations.get("/targets/defaults").json()["target_margins"]}
    assert families == {"display": "40.00", "dooh": "27.50", "ctv": "25.00"}


@pytest.mark.parametrize(
    "body",
    [
        {"channel_family": "digital", "target_margin_pct": "40.00"},
        {"channel_family": "display", "target_margin_pct": "101.00"},
        {"channel_family": "display", "target_margin_pct": "-0.01"},
        {"channel_family": "display", "target_margin_pct": "40.005"},
        {"channel_family": "display", "target_margin_pct": None},
        {"channel_family": "display", "target_margin_pct": 40},
        {"channel_family": "display", "target_margin_pct": 40.5},
        {"channel_family": "display", "target_margin_pct": "abc"},
        {"channel_family": "display"},
        {"target_margin_pct": "40.00"},
    ],
    ids=["unknown-family", "above-100", "below-0", "three-decimals", "null", "json-integer", "json-float", "text",
         "no-percentage", "no-family"],
)
def test_an_invalid_default_target_margin_is_refused_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, body: dict[str, object]
) -> None:
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    response = _post(operations, "/targets/defaults/target-margins", body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == before


@pytest.mark.parametrize(
    "body",
    [
        {"format_kind": "display", "metric": "vtr", "threshold_pct": "70.00"},
        {"format_kind": "audio", "metric": "ctr", "threshold_pct": "0.40"},
        {"format_kind": "video", "metric": "reach", "threshold_pct": "0.40"},
        {"format_kind": "video", "metric": "ctr", "threshold_pct": "100.01"},
        {"format_kind": "video", "metric": "ctr", "threshold_pct": "0.405"},
        {"format_kind": "video", "metric": "ctr", "threshold_pct": None},
        {"format_kind": "video", "metric": "ctr", "threshold_pct": 1},
        {"format_kind": "video", "metric": "ctr"},
        {"metric": "ctr", "threshold_pct": "0.40"},
        {"format_kind": "video", "threshold_pct": "0.40"},
    ],
    ids=["display-vtr", "unknown-kind", "unknown-metric", "above-100", "three-decimals", "null", "json-number",
         "no-percentage", "no-kind", "no-metric"],
)
def test_an_invalid_default_threshold_is_refused_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, body: dict[str, object]
) -> None:
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    response = _post(operations, "/targets/defaults/quality-thresholds", body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert _rows(test_db_session) == before


@pytest.mark.parametrize("pct", ["0", "0.00", "100", "100.00", "0.01", "99.99"])
def test_the_limits_of_a_percentage_are_accepted(client_for_roles: Any, test_db_session: Session, pct: str) -> None:
    operations = _on(client_for_roles("operations"))

    assert _default_margin(operations, "ctv", pct).status_code == 201
    assert _default_threshold(operations, "display", "viewability", pct).status_code == 201


# ---------------------------------------------------------------- the values of a campaign and its lines


def test_operations_sets_the_target_margin_of_a_campaign_and_every_line_without_one_takes_it(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    second = add_line_to_campaign(test_db_session, line_id, 2)
    operations = _on(client_for_roles("operations"))

    response = _margin(operations, campaign_id, "35.00")

    assert response.status_code == 201
    body = response.json()
    assert set(body) == WRITE_FIELDS | {"campaign_id", "campaign_line_id", "target_margin_pct"}
    assert (body["campaign_id"], body["campaign_line_id"], body["target_margin_pct"]) == (campaign_id, None, "35.00")
    assert body["created_by_name"] == "Role Test User"
    lines = {line["campaign_line_id"]: line for line in operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]}
    assert {lines[number]["target_margin"]["resolved"]["source"] for number in (line_id, second)} == {"campaign"}
    assert {lines[number]["target_margin"]["resolved"]["value"] for number in (line_id, second)} == {"35.00"}


def test_the_line_prevails_and_going_back_to_the_inherited_value_returns_to_the_campaign(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _margin(operations, campaign_id, "35.00")

    def resolved() -> dict[str, str]:
        (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
        value: dict[str, str] = line["target_margin"]["resolved"]
        return value

    assert _margin(operations, campaign_id, "30.00", line_id).status_code == 201
    assert resolved() == {"value": "30.00", "source": "line"}
    back = _margin(operations, campaign_id, None, line_id)
    assert back.status_code == 201
    assert back.json()["target_margin_pct"] is None
    assert resolved() == {"value": "35.00", "source": "campaign"}


def test_a_value_set_back_is_stored_as_a_row_without_a_value_and_a_campaign_back_takes_the_default(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    _margin(operations, campaign_id, "35.00")
    _margin(operations, campaign_id, None)

    rows = test_db_session.scalars(
        select(TargetMarginSettingRecord).where(TargetMarginSettingRecord.campaign_id == campaign_id)
        .order_by(TargetMarginSettingRecord.id)
    ).all()
    assert [row.target_margin_pct is None for row in rows] == [False, True]
    (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
    assert line["target_margin"]["resolved"] == {"value": "40.00", "source": "default"}


def test_operations_sets_a_line_threshold_and_it_goes_back_to_the_campaign_then_the_default(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session, channel="Deal", format_name="Video")
    operations = _on(client_for_roles("operations"))

    def viewability() -> dict[str, str] | None:
        (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
        value: dict[str, str] | None = {entry["metric"]: entry for entry in line["thresholds"]}["viewability"]["resolved"]
        return value

    response = _threshold(operations, campaign_id, "viewability", "60.00", line_id)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == WRITE_FIELDS | {"campaign_id", "campaign_line_id", "format_kind", "metric", "threshold_pct"}
    assert (body["campaign_line_id"], body["format_kind"], body["metric"], body["threshold_pct"]) == (
        line_id, None, "viewability", "60.00",
    )
    assert viewability() == {"value": "60.00", "source": "line"}
    assert _threshold(operations, campaign_id, "viewability", None, line_id).status_code == 201
    assert viewability() == {"value": "65.00", "source": "default"}
    assert _threshold(operations, campaign_id, "viewability", "62.00").status_code == 201
    assert viewability() == {"value": "62.00", "source": "campaign"}


def test_a_campaign_threshold_is_per_kind_and_the_other_kind_keeps_its_default(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session, channel="Directo", format_name="Banner")
    operations = _on(client_for_roles("operations"))

    response = _threshold(operations, campaign_id, "ctr", "0.50", kind="video")

    assert response.status_code == 201
    assert response.json()["format_kind"] == "video"
    campaign = operations.get(f"/targets/campaigns/{campaign_id}").json()
    in_force = {(entry["format_kind"], entry["metric"]): entry["in_force"] for entry in campaign["thresholds"]}
    assert in_force[("video", "ctr")]["value"] == "0.50"
    assert in_force[("display", "ctr")] is None
    (line,) = campaign["lines"]
    assert {entry["metric"]: entry["resolved"] for entry in line["thresholds"]}["ctr"] == {
        "value": "0.40", "source": "default",
    }


@pytest.mark.parametrize(
    ("channel", "format_name", "metric"),
    [("CTV", "Video", "ctr"), ("CTV", "Video", "viewability"), ("DOOH", "Banner", "ctr"), ("DOOH", "Banner", "vtr"),
     ("DOOH", "Video", "viewability"), ("Directo", "Banner", "vtr"), ("Deal", "Banner", "vtr")],
)
def test_a_metric_that_does_not_apply_to_the_line_is_refused_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, channel: str, format_name: str, metric: str
) -> None:
    campaign_id, line_id = _campaign(test_db_session, channel=channel, format_name=format_name)
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    response = _threshold(operations, campaign_id, metric, "50.00", line_id)

    assert (response.status_code, response.json()["code"]) == (422, "metric_not_evaluated")
    assert _rows(test_db_session) == before


@pytest.mark.parametrize(("channel", "format_name", "metric"), [("CTV", "Banner", "vtr"), ("Deal", "Video", "vtr"),
                                                                 ("Directo", "Banner", "ctr")])
def test_a_metric_that_applies_to_the_line_is_accepted(
    client_for_roles: Any, test_db_session: Session, channel: str, format_name: str, metric: str
) -> None:
    campaign_id, line_id = _campaign(test_db_session, channel=channel, format_name=format_name)

    assert _threshold(_on(client_for_roles("operations")), campaign_id, metric, "50.00", line_id).status_code == 201


def test_a_campaign_or_a_line_that_does_not_exist_is_not_found_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    other_campaign, other_line = _campaign(test_db_session, "Another")
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    for response in (_margin(operations, 999_999), _threshold(operations, 999_999), _measurement(operations, 999_999)):
        assert (response.status_code, response.json()["code"]) == (404, "campaign_not_found")
    for response in (
        _margin(operations, campaign_id, "30.00", other_line),
        _threshold(operations, campaign_id, "ctr", "0.50", other_line),
        _margin(operations, campaign_id, "30.00", 999_999),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "campaign_line_not_found")
    assert _rows(test_db_session) == before
    assert other_campaign != campaign_id and line_id != other_line


@pytest.mark.parametrize(
    ("write", "body"),
    [
        ("target-margins", {"campaign_line_id": None, "target_margin_pct": "100.01"}),
        ("target-margins", {"campaign_line_id": None, "target_margin_pct": "-1.00"}),
        ("target-margins", {"campaign_line_id": None, "target_margin_pct": "35.005"}),
        ("target-margins", {"campaign_line_id": None, "target_margin_pct": 35}),
        ("target-margins", {"campaign_line_id": None}),
        ("target-margins", {"campaign_line_id": "x", "target_margin_pct": "35.00"}),
        ("quality-thresholds", {"campaign_line_id": None, "metric": "ctr", "threshold_pct": "0.5"}),
        ("quality-thresholds", {"campaign_line_id": None, "format_kind": "display", "metric": "vtr", "threshold_pct": "70"}),
        ("quality-thresholds", {"campaign_line_id": None, "format_kind": "audio", "metric": "ctr", "threshold_pct": "0.5"}),
        ("quality-thresholds", {"campaign_line_id": None, "format_kind": "video", "metric": "reach", "threshold_pct": "0.5"}),
        ("quality-thresholds", {"campaign_line_id": None, "format_kind": "video", "metric": "ctr", "threshold_pct": 1}),
        ("quality-thresholds", {"campaign_line_id": None, "format_kind": "video", "metric": "ctr", "threshold_pct": "1.005"}),
        ("measurement", {"measurement": "yes"}),
        ("measurement", {"measurement": 1}),
        ("measurement", {"measurement": None}),
        ("measurement", {}),
    ],
    ids=["above-100", "below-0", "three-decimals", "json-number", "no-percentage", "line-not-a-number",
         "campaign-threshold-without-kind", "display-vtr", "unknown-kind", "unknown-metric", "threshold-json-number",
         "threshold-three-decimals", "measurement-text", "measurement-number", "measurement-null", "no-measurement"],
)
def test_an_invalid_value_of_a_campaign_is_a_validation_error_and_writes_nothing(
    client_for_roles: Any, test_db_session: Session, write: str, body: dict[str, object]
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    response = _post(operations, f"/targets/campaigns/{campaign_id}/{write}", body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert set(response.json()) == {"code", "message"}
    assert _rows(test_db_session) == before


def test_a_line_threshold_naming_a_format_kind_is_a_validation_error(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    before = _rows(test_db_session)

    response = _threshold(_on(client_for_roles("operations")), campaign_id, "ctr", "0.50", line_id, kind="video")

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert _rows(test_db_session) == before


# ---------------------------------------------------------------- the measurement flag


def test_operations_marks_a_measurement_campaign_and_unmarks_it_and_both_stay_in_the_history(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    def flag() -> dict[str, Any]:
        measurement: dict[str, Any] = operations.get(f"/targets/campaigns/{campaign_id}").json()["measurement"]
        return measurement

    assert flag() == {"in_force": False, "history": []}
    marked = _measurement(operations, campaign_id, True)
    assert marked.status_code == 201
    assert set(marked.json()) == WRITE_FIELDS | {"campaign_id", "measurement"}
    assert (marked.json()["campaign_id"], marked.json()["measurement"]) == (campaign_id, True)
    assert flag()["in_force"] is True
    assert _measurement(operations, campaign_id, False).status_code == 201

    current = flag()
    assert current["in_force"] is False
    assert [entry["measurement"] for entry in current["history"]] == [False, True]
    assert all(entry["created_by_name"] == "Role Test User" for entry in current["history"])
    assert _rows(test_db_session)["campaign_measurement_settings"] == 2


# ---------------------------------------------------------------- the history


def test_every_write_adds_a_row_with_its_author_and_the_latest_is_in_force(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))

    first, second = _margin(operations, campaign_id, "35.00"), _margin(operations, campaign_id, "32.00")

    assert second.json()["id"] > first.json()["id"]
    target = operations.get(f"/targets/campaigns/{campaign_id}").json()["target_margin"]
    assert set(target) == {"in_force", "history"}
    assert target["in_force"]["value"] == "32.00"
    assert [entry["value"] for entry in target["history"]] == ["32.00", "35.00"]
    assert set(target["history"][0]) == ROW_FIELDS
    assert target["history"][0]["created_by_name"] == "Role Test User"
    assert target["history"][0]["created_at"] >= target["history"][1]["created_at"]
    rows = test_db_session.scalars(
        select(TargetMarginSettingRecord).where(TargetMarginSettingRecord.campaign_id == campaign_id)
    ).all()
    assert all(row.created_by is not None and row.created_at is not None for row in rows)


def test_the_history_of_the_defaults_shows_the_migrations_row_without_an_author(
    client_for_roles: Any, test_db_session: Session
) -> None:
    operations = _on(client_for_roles("operations"))
    _default_margin(operations, "display", "42.00")

    defaults = operations.get("/targets/defaults").json()

    assert set(defaults) == {"target_margins", "thresholds"}
    assert [entry["channel_family"] for entry in defaults["target_margins"]] == ["display", "dooh", "ctv"]
    assert [(entry["format_kind"], entry["metric"]) for entry in defaults["thresholds"]] == [
        ("display", "ctr"), ("display", "viewability"), ("video", "ctr"), ("video", "viewability"), ("video", "vtr"),
    ]
    display = defaults["target_margins"][0]
    assert [(row["value"], row["created_by_name"]) for row in display["history"]] == [
        ("42.00", "Role Test User"), ("40.00", None),
    ]
    assert display["history"][1]["created_by"] is None
    assert display["in_force"]["value"] == "42.00"
    dooh = defaults["target_margins"][1]
    assert [(row["value"], row["created_by"]) for row in dooh["history"]] == [("25.00", None)]


def test_finance_reads_the_values_of_a_campaign_with_their_resolved_value_and_source(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session, channel="Deal", format_name="Video")
    operations = _on(client_for_roles("operations"))
    _margin(operations, campaign_id, "35.00")
    _threshold(operations, campaign_id, "vtr", "70.00", line_id)

    campaign = _on(client_for_roles("finance")).get(f"/targets/campaigns/{campaign_id}").json()

    assert set(campaign) == {"campaign_id", "target_margin", "thresholds", "measurement", "lines"}
    assert campaign["target_margin"]["in_force"]["value"] == "35.00"
    assert [(entry["format_kind"], entry["metric"]) for entry in campaign["thresholds"]] == [
        ("display", "ctr"), ("display", "viewability"), ("video", "ctr"), ("video", "viewability"), ("video", "vtr"),
    ]
    (line,) = campaign["lines"]
    assert set(line) == {"campaign_line_id", "line_number", "channel", "target_margin", "thresholds"}
    assert (line["campaign_line_id"], line["line_number"], line["channel"]) == (line_id, 1, "Deal")
    assert line["target_margin"]["resolved"] == {"value": "35.00", "source": "campaign"}
    assert line["target_margin"]["in_force"] is None and line["target_margin"]["history"] == []
    by_metric = {entry["metric"]: entry for entry in line["thresholds"]}
    assert list(by_metric) == ["ctr", "viewability", "vtr"]
    assert by_metric["vtr"]["resolved"] == {"value": "70.00", "source": "line"}
    assert by_metric["vtr"]["in_force"]["value"] == "70.00"
    assert by_metric["ctr"]["resolved"] == {"value": "0.10", "source": "default"}
    assert by_metric["ctr"]["history"] == []


@pytest.mark.parametrize(
    ("channel", "format_name", "metrics", "target"),
    [("Directo", "Banner", ["ctr", "viewability"], "40.00"), ("Directo", "Video", ["ctr", "viewability", "vtr"], "40.00"),
     ("CTV", "Banner", ["vtr"], "25.00"), ("DOOH", "Banner", [], "25.00")],
)
def test_a_campaign_with_no_values_shows_the_resolved_defaults_of_each_line_and_its_applicable_metrics(
    client_for_roles: Any, test_db_session: Session, channel: str, format_name: str, metrics: list[str], target: str
) -> None:
    campaign_id, _ = _campaign(test_db_session, channel=channel, format_name=format_name)

    campaign = _on(client_for_roles("finance")).get(f"/targets/campaigns/{campaign_id}").json()

    (line,) = campaign["lines"]
    assert [entry["metric"] for entry in line["thresholds"]] == metrics
    assert line["target_margin"]["resolved"] == {"value": target, "source": "default"}
    assert all(entry["resolved"]["source"] == "default" and entry["history"] == [] for entry in line["thresholds"])
    assert campaign["target_margin"] == {"in_force": None, "history": []}
    assert campaign["measurement"] == {"in_force": False, "history": []}


def test_a_demonstration_line_has_no_resolved_target_until_a_value_is_recorded(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    test_db_session.execute(text("INSERT INTO channels (name) VALUES ('DEMO Channel') ON CONFLICT DO NOTHING"))
    test_db_session.get(CampaignLineRecord, line_id).channel_id = test_db_session.scalars(  # type: ignore[union-attr]
        select(ChannelRecord.id).where(ChannelRecord.name == "DEMO Channel")
    ).one()
    test_db_session.flush()
    operations = _on(client_for_roles("operations"))

    (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
    assert line["target_margin"]["resolved"] is None and line["thresholds"] == []

    _margin(operations, campaign_id, "20.00")
    (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
    assert line["target_margin"]["resolved"] == {"value": "20.00", "source": "campaign"}


def test_a_campaign_that_does_not_exist_is_not_found_on_the_read(client_for_roles: Any, test_db_session: Session) -> None:
    response = _on(client_for_roles("finance")).get("/targets/campaigns/999999")

    assert (response.status_code, response.json()["code"]) == (404, "campaign_not_found")


def test_a_campaign_that_has_not_started_can_be_set_and_read(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, line_id = _campaign(test_db_session, "Next month")
    test_db_session.execute(text("UPDATE campaign_line_periods SET flight_start = '2027-03-01', flight_end = '2027-03-31'"))
    operations = _on(client_for_roles("operations"))

    assert _threshold(operations, campaign_id, "ctr", "0.55", line_id).status_code == 201
    (line,) = operations.get(f"/targets/campaigns/{campaign_id}").json()["lines"]
    assert {entry["metric"]: entry["resolved"] for entry in line["thresholds"]}["ctr"] == {
        "value": "0.55", "source": "line",
    }


def test_the_reads_write_nothing(client_for_roles: Any, test_db_session: Session) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    before = _rows(test_db_session)

    operations.get("/targets/defaults")
    operations.get(f"/targets/campaigns/{campaign_id}")

    assert _rows(test_db_session) == before


# ---------------------------------------------------------------- only added, never edited


@pytest.mark.parametrize("table", ["target_margin_settings", "quality_threshold_settings"])
def test_the_database_refuses_an_update_or_a_delete_of_a_recorded_row(
    client_for_roles: Any, test_db_session: Session, table: str
) -> None:
    operations = _on(client_for_roles("operations"))
    _default_margin(operations)
    _default_threshold(operations)

    for statement in (f"UPDATE {table} SET created_at = now()", f"DELETE FROM {table}"):
        with pytest.raises(DBAPIError, match="append-only"):
            test_db_session.execute(text(statement))
        test_db_session.rollback()


def test_the_database_refuses_an_update_or_a_delete_of_a_measurement_flag(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    _measurement(_on(client_for_roles("operations")), campaign_id)

    for statement in ("UPDATE campaign_measurement_settings SET measurement = false", "DELETE FROM campaign_measurement_settings"):
        with pytest.raises(DBAPIError, match="append-only"):
            test_db_session.execute(text(statement))
        test_db_session.rollback()


# ---------------------------------------------------------------- no month lock and no review


def _spy_locks_and_reviews(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every month lock, whichever repository takes it; a reopening of a review is seen in its events."""
    calls: list[str] = []
    for transaction in (cost_repository.SqlAlchemyCampaignCostTransaction, margin_repositories.SqlAlchemyMarginClosingTransaction):
        original = transaction.lock_month

        def spy(self: Any, year: int, month: int, _original: Any = original) -> None:
            calls.append(f"lock {year}-{month}")
            _original(self, year, month)

        monkeypatch.setattr(transaction, "lock_month", spy)
    return calls


def _events(session: Session) -> int:
    session.expire_all()
    return int(session.scalar(select(func.count()).select_from(CampaignPeriodReviewRecord)) or 0)


@pytest.mark.parametrize("write", WRITES)
def test_a_write_takes_no_month_lock_and_writes_no_review_event(
    client_for_roles: Any, test_db_session: Session, monkeypatch: pytest.MonkeyPatch, write: str
) -> None:
    campaign_id, _ = _campaign(test_db_session)
    operations = _on(client_for_roles("operations"))
    calls = _spy_locks_and_reviews(monkeypatch)

    assert WRITES[write](operations, campaign_id).status_code == 201

    assert calls == []
    assert _events(test_db_session) == 0


def test_a_reviewed_campaign_stays_reviewed_after_every_kind_of_write(
    client_for_roles: Any, test_db_session: Session
) -> None:
    campaign_id, line_id = _campaign(test_db_session)
    batch = insert_ingestion_batch(test_db_session)
    insert_delivery(test_db_session, line_id, date(2026, 8, 10), 1_000_000, batch)
    load_months_last_day(test_db_session, 2026, 8)
    reviewer = insert_user(test_db_session, "reviewer@example.com")
    review_month(test_db_session, 2026, 8, reviewer, TODAY)
    operations = _on(client_for_roles("operations"))
    events = _events(test_db_session)
    assert events == 1

    for write in WRITES.values():
        assert write(operations, campaign_id).status_code == 201

    assert _events(test_db_session) == events
