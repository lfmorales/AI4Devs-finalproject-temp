"""The flight-level aggregate behind the daily status, against PostgreSQL: one query, delivery summed in the database."""

import dataclasses
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import event, select, text, update
from sqlalchemy.orm import Session

from app.domain.entities.campaign_status import FlightDeliveryFigures
from app.domain.value_objects.alert_settings import FormatKind
from app.domain.value_objects.volume_commitment import VolumeCommitment
from app.infrastructure.persistence.models.campaign import CampaignLinePeriodRecord, CampaignLineRecord
from app.infrastructure.persistence.repositories.sqlalchemy_campaign_status_repository import (
    SqlAlchemyCampaignStatusRepository,
)
from tests.fixtures.delivery_data import (
    CONTRACTED_IMPRESSIONS,
    add_line_to_campaign,
    insert_campaign_line,
    insert_delivery,
    insert_ingestion_batch,
    insert_user,
    replace_flights,
)

D_MINUS_1 = date(2026, 8, 10)


def _running(session, as_of: date = D_MINUS_1):
    return SqlAlchemyCampaignStatusRepository(session).list_running_flights(as_of)


def test_a_running_flight_carries_its_campaign_agency_line_and_window(rolled_back_session):
    insert_campaign_line(rolled_back_session, campaign_name="Running")

    [figures] = _running(rolled_back_session)

    assert (figures.campaign_name, figures.agency_name) == ("Running", "Running agency")
    assert figures.line_number == 1
    assert (figures.flight_start, figures.flight_end) == (date(2026, 8, 1), date(2026, 8, 31))
    assert (figures.period_year, figures.period_month) == (2026, 8)
    assert figures.contracted_impressions == CONTRACTED_IMPRESSIONS


def test_a_flight_that_ended_and_one_that_has_not_started_are_not_returned(rolled_back_session):
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [
        (date(2026, 8, 1), date(2026, 8, 9)),    # ended before D-1
        (date(2026, 8, 11), date(2026, 8, 31)),  # starts after D-1
    ])

    assert _running(rolled_back_session) == []


def test_the_boundaries_of_the_window_are_inclusive(rolled_back_session):
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [(D_MINUS_1, D_MINUS_1)])

    assert len(_running(rolled_back_session)) == 1


def test_a_campaign_that_is_not_active_is_not_returned(rolled_back_session):
    insert_campaign_line(rolled_back_session, status="paused")

    assert _running(rolled_back_session) == []


def test_a_line_with_two_flights_returns_only_the_one_containing_d_minus_1(rolled_back_session):
    line = insert_campaign_line(rolled_back_session, end_date=date(2026, 9, 30))
    replace_flights(rolled_back_session, line, [
        (date(2026, 8, 1), date(2026, 8, 31)),
        (date(2026, 9, 1), date(2026, 9, 30)),
    ])

    [figures] = _running(rolled_back_session)

    assert figures.flight_start == date(2026, 8, 1)


def test_delivered_counts_only_from_the_flight_start_to_d_minus_1(rolled_back_session):
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [(date(2026, 8, 5), date(2026, 8, 31))])
    batch = insert_ingestion_batch(rolled_back_session)
    insert_delivery(rolled_back_session, line, date(2026, 8, 4), 7_000, batch)   # before the flight
    insert_delivery(rolled_back_session, line, date(2026, 8, 5), 100, batch)
    insert_delivery(rolled_back_session, line, date(2026, 8, 10), 20, batch)
    insert_delivery(rolled_back_session, line, date(2026, 8, 11), 5_000, batch)  # after D-1

    [figures] = _running(rolled_back_session)

    assert figures.delivered_impressions == 120
    assert figures.contracted_impressions == CONTRACTED_IMPRESSIONS


def test_a_flight_with_no_delivery_has_zero_delivered_and_no_latest_date(rolled_back_session):
    insert_campaign_line(rolled_back_session)

    [figures] = _running(rolled_back_session)

    assert figures.delivered_impressions == 0
    assert figures.campaign_latest_delivery_date is None


def test_the_latest_delivery_date_is_the_campaigns_across_all_its_lines(rolled_back_session):
    first = insert_campaign_line(rolled_back_session)
    second = add_line_to_campaign(rolled_back_session, first, 2)
    batch = insert_ingestion_batch(rolled_back_session)
    insert_delivery(rolled_back_session, first, date(2026, 8, 8), 10, batch)
    insert_delivery(rolled_back_session, second, date(2026, 8, 10), 0, batch)

    rows = _running(rolled_back_session)

    assert [r.line_number for r in rows] == [1, 2]
    assert {r.campaign_latest_delivery_date for r in rows} == {date(2026, 8, 10)}
    assert [r.delivered_impressions for r in rows] == [10, 0]


def test_delivery_of_another_campaign_does_not_leak_into_a_row(rolled_back_session):
    insert_campaign_line(rolled_back_session, campaign_name="Mine")
    other = insert_campaign_line(rolled_back_session, campaign_name="Other")
    insert_delivery(rolled_back_session, other, date(2026, 8, 10), 999, insert_ingestion_batch(rolled_back_session))

    rows = {r.campaign_name: r for r in _running(rolled_back_session)}

    assert rows["Mine"].delivered_impressions == 0
    assert rows["Mine"].campaign_latest_delivery_date is None
    assert rows["Other"].delivered_impressions == 999


def test_the_aggregate_is_read_in_one_statement_whatever_the_number_of_rows(rolled_back_session):
    first = insert_campaign_line(rolled_back_session)
    add_line_to_campaign(rolled_back_session, first, 2)
    add_line_to_campaign(rolled_back_session, first, 3)
    insert_delivery(rolled_back_session, first, date(2026, 8, 10), 1, insert_ingestion_batch(rolled_back_session))
    statements: list[str] = []

    def record(conn, cursor, statement, *args):  # type: ignore[no-untyped-def]
        statements.append(statement)

    engine = rolled_back_session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        rows = _running(rolled_back_session)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len(rows) == 3
    assert len(statements) == 1


def test_a_dooh_flight_delivers_in_ots_and_keeps_its_real_impressions(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session, delivery_metric="ots")
    batch = insert_ingestion_batch(rolled_back_session)
    insert_delivery(rolled_back_session, line, date(2026, 8, 5), 2_400, batch, ots=Decimal("40000.2500"))
    insert_delivery(rolled_back_session, line, date(2026, 8, 10), 2_400, batch, ots=Decimal("55000.5000"))
    insert_delivery(rolled_back_session, line, date(2026, 8, 11), 9_000, batch, ots=Decimal("9000.0000"))  # after D-1

    [figures] = _running(rolled_back_session)

    assert figures.delivered == Decimal("95000.7500")
    assert str(figures.delivered) == "95000.7500"
    assert figures.delivered_impressions == 4_800
    assert figures.delivery_metric == "ots"


def test_a_ctv_flight_delivers_its_impressions_in_both_figures(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session, delivery_metric="impressions")
    batch = insert_ingestion_batch(rolled_back_session)
    insert_delivery(rolled_back_session, line, date(2026, 8, 5), 1_200, batch)
    insert_delivery(rolled_back_session, line, date(2026, 8, 10), 300, batch)

    [figures] = _running(rolled_back_session)

    assert figures.delivered == Decimal(1_500)
    assert figures.delivered_impressions == 1_500
    assert figures.delivery_metric == "impressions"


def test_ots_stored_on_an_impressions_line_is_not_counted(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session, delivery_metric="impressions")
    insert_delivery(
        rolled_back_session, line, date(2026, 8, 10), 700, insert_ingestion_batch(rolled_back_session),
        ots=Decimal("123456.0000"),
    )

    [figures] = _running(rolled_back_session)

    assert figures.delivered == Decimal(700)


def test_a_flight_with_no_delivery_has_zero_delivered_in_its_metric(rolled_back_session: Session) -> None:
    insert_campaign_line(rolled_back_session, delivery_metric="ots")

    [figures] = _running(rolled_back_session)

    assert figures.delivered == 0 and figures.delivered_impressions == 0
    assert figures.delivery_metric == "ots"


def test_a_dooh_row_with_impressions_and_no_ots_still_sets_the_latest_delivery_date(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session, delivery_metric="ots")
    batch = insert_ingestion_batch(rolled_back_session)
    insert_delivery(rolled_back_session, line, date(2026, 8, 8), 0, batch, ots=Decimal("500.0000"))
    insert_delivery(rolled_back_session, line, date(2026, 8, 10), 12, batch, ots=Decimal(0))

    [figures] = _running(rolled_back_session)

    assert figures.campaign_latest_delivery_date == date(2026, 8, 10)
    assert figures.delivered == Decimal("500.0000")
    assert figures.delivered_impressions == 12


def test_a_figure_carries_the_flight_and_no_carry_over_by_default(rolled_back_session: Session) -> None:
    line_id = insert_campaign_line(rolled_back_session, campaign_name="Plain")
    flight_id = rolled_back_session.execute(
        select(CampaignLinePeriodRecord.id).where(CampaignLinePeriodRecord.campaign_line_id == line_id)
    ).scalar_one()

    [figures] = _running(rolled_back_session)

    assert (figures.flight_id, figures.carryover) == (flight_id, 0)


def test_a_figure_carries_the_carry_over_of_its_flight_and_not_of_the_others(rolled_back_session: Session) -> None:
    first = insert_campaign_line(rolled_back_session, campaign_name="With carry-over")
    second = add_line_to_campaign(rolled_back_session, first, 2)
    user_id = insert_user(rolled_back_session)
    rolled_back_session.execute(
        update(CampaignLinePeriodRecord).where(CampaignLinePeriodRecord.campaign_line_id == first).values(
            carryover=100_000, carryover_reason="Recuperar", carryover_set_by=user_id, carryover_set_at=datetime(2026, 8, 5)
        )
    )

    by_line = {figures.line_number: figures for figures in _running(rolled_back_session)}

    assert (by_line[1].carryover, by_line[2].carryover) == (100_000, 0)
    assert second != first


def test_the_billable_flag_and_the_reason_are_not_read_by_the_status(rolled_back_session: Session) -> None:
    names = {field.name for field in dataclasses.fields(FlightDeliveryFigures)}

    assert not {name for name in names if "billable" in name or "reason" in name or "adjust" in name}


def test_each_figure_carries_the_commitment_of_its_line(rolled_back_session: Session) -> None:
    committed = insert_campaign_line(rolled_back_session, campaign_name="Commitments")
    target = add_line_to_campaign(rolled_back_session, committed, 2)
    rolled_back_session.execute(
        update(CampaignLineRecord).where(CampaignLineRecord.id == target).values(volume_commitment="target")
    )

    by_line = {figures.line_number: figures for figures in _running(rolled_back_session)}

    assert by_line[1].volume_commitment is VolumeCommitment.COMMITTED
    assert by_line[2].volume_commitment is VolumeCommitment.TARGET


# --- the figures of the quality checks: the four sums, the inconsistent days and what identifies the line ------------------------


def _quality_day(
    session: Session, line: int, day: date, batch: int, impressions: int = 0, clicks: int = 0,
    measurable_impressions: int = 0, viewable_impressions: int = 0, video_completions: int = 0,
) -> None:
    """A day of delivery with the counts the quality checks add up."""
    insert_delivery(
        session, line, day, impressions, batch, clicks=clicks, measurable_impressions=measurable_impressions,
        viewable_impressions=viewable_impressions, video_completions=video_completions,
    )


def test_the_sums_of_the_quality_checks_cover_the_start_of_the_flight_and_d_minus_1(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [(date(2026, 8, 5), date(2026, 8, 31))])
    batch = insert_ingestion_batch(rolled_back_session)
    _quality_day(rolled_back_session, line, date(2026, 8, 5), batch, impressions=1_000, clicks=10,
                 measurable_impressions=800, viewable_impressions=600, video_completions=500)
    _quality_day(rolled_back_session, line, date(2026, 8, 10), batch, impressions=2_000, clicks=20,
                 measurable_impressions=1_700, viewable_impressions=1_100, video_completions=900)

    [figures] = _running(rolled_back_session)

    assert (figures.delivered_impressions, figures.clicks, figures.measurable_impressions,
            figures.viewable_impressions, figures.video_completions) == (3_000, 30, 2_500, 1_700, 1_400)


def test_the_sums_of_the_quality_checks_leave_out_today_and_the_days_before_the_flight(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [(date(2026, 8, 5), date(2026, 8, 31))])
    batch = insert_ingestion_batch(rolled_back_session)
    for day in (date(2026, 8, 4), date(2026, 8, 11), date(2026, 8, 20)):   # before the start, today, later
        _quality_day(rolled_back_session, line, day, batch, impressions=9_000, clicks=900, measurable_impressions=9_000,
                     viewable_impressions=9_000, video_completions=9_000)
    _quality_day(rolled_back_session, line, date(2026, 8, 7), batch, impressions=1, clicks=2, measurable_impressions=3,
                 viewable_impressions=2, video_completions=5)

    [figures] = _running(rolled_back_session)

    assert (figures.delivered_impressions, figures.clicks, figures.measurable_impressions,
            figures.viewable_impressions, figures.video_completions) == (1, 2, 3, 2, 5)


def test_only_the_flight_that_contains_d_minus_1_is_listed_and_its_sums_are_its_own(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session, end_date=date(2026, 10, 31))
    replace_flights(rolled_back_session, line, [
        (date(2026, 7, 1), date(2026, 7, 31)),    # ended
        (date(2026, 8, 1), date(2026, 8, 31)),    # running
        (date(2026, 9, 1), date(2026, 9, 30)),    # not started
    ])
    batch = insert_ingestion_batch(rolled_back_session)
    _quality_day(rolled_back_session, line, date(2026, 7, 20), batch, impressions=50_000, clicks=500)
    _quality_day(rolled_back_session, line, date(2026, 8, 6), batch, impressions=7_000, clicks=70)
    _quality_day(rolled_back_session, line, date(2026, 9, 3), batch, impressions=60_000, clicks=600)

    [figures] = _running(rolled_back_session)

    assert (figures.flight_start, figures.delivered_impressions, figures.clicks) == (date(2026, 8, 1), 7_000, 70)


def test_a_flight_without_delivery_has_every_sum_and_the_inconsistent_days_at_zero(rolled_back_session: Session) -> None:
    insert_campaign_line(rolled_back_session)

    [figures] = _running(rolled_back_session)

    assert (figures.clicks, figures.measurable_impressions, figures.viewable_impressions, figures.video_completions,
            figures.inconsistent_measurement_days) == (0, 0, 0, 0, 0)


def test_an_old_equativ_day_inside_the_window_is_counted_as_inconsistent(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session)
    batch = insert_ingestion_batch(rolled_back_session)
    # Stored before the measurable impressions were read: viewable impressions and no measurable ones.
    _quality_day(rolled_back_session, line, date(2026, 8, 6), batch, impressions=60_000, viewable_impressions=3_000)
    _quality_day(rolled_back_session, line, date(2026, 8, 9), batch, impressions=40_000, measurable_impressions=40_000,
                 viewable_impressions=30_000)

    [figures] = _running(rolled_back_session)

    assert figures.inconsistent_measurement_days == 1
    assert (figures.measurable_impressions, figures.viewable_impressions) == (40_000, 33_000)


def test_the_same_old_day_before_the_flight_or_on_today_does_not_count(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session)
    replace_flights(rolled_back_session, line, [(date(2026, 8, 5), date(2026, 8, 31))])
    batch = insert_ingestion_batch(rolled_back_session)
    for day in (date(2026, 8, 4), date(2026, 8, 11), date(2026, 8, 25)):   # before the start, today, after D-1
        _quality_day(rolled_back_session, line, day, batch, impressions=60_000, viewable_impressions=3_000)

    [figures] = _running(rolled_back_session)

    assert figures.inconsistent_measurement_days == 0
    assert (figures.viewable_impressions, figures.measurable_impressions) == (0, 0)


def test_a_day_is_inconsistent_by_its_own_figures_and_not_by_the_sums(rolled_back_session: Session) -> None:
    line = insert_campaign_line(rolled_back_session)
    batch = insert_ingestion_batch(rolled_back_session)
    # The sums say viewable (4,000) is below measurable (100,000), yet two days hold more viewable than measurable.
    _quality_day(rolled_back_session, line, date(2026, 8, 3), batch, impressions=10, measurable_impressions=0, viewable_impressions=1)
    _quality_day(rolled_back_session, line, date(2026, 8, 4), batch, impressions=10, measurable_impressions=99, viewable_impressions=100)
    _quality_day(rolled_back_session, line, date(2026, 8, 5), batch, impressions=10, measurable_impressions=100, viewable_impressions=100)
    _quality_day(rolled_back_session, line, date(2026, 8, 6), batch, impressions=10, measurable_impressions=0, viewable_impressions=0)
    _quality_day(rolled_back_session, line, date(2026, 8, 7), batch, impressions=10, measurable_impressions=99_801, viewable_impressions=3_799)

    [figures] = _running(rolled_back_session)

    assert figures.inconsistent_measurement_days == 2
    assert (figures.measurable_impressions, figures.viewable_impressions) == (100_000, 4_000)


def test_the_figures_name_the_line_the_campaign_the_channel_and_the_format_kind(rolled_back_session: Session) -> None:
    first = insert_campaign_line(rolled_back_session, campaign_name="Named")
    second = add_line_to_campaign(rolled_back_session, first, 2)
    rolled_back_session.execute(text(
        "UPDATE formats SET kind = 'video' WHERE id = (SELECT format_id FROM campaign_lines WHERE id = :id)"
    ), {"id": second})
    other = insert_campaign_line(rolled_back_session, campaign_name="Elsewhere")

    rows = {(r.campaign_name, r.line_number): r for r in _running(rolled_back_session)}

    named = rows[("Named", 1)]
    assert (named.campaign_line_id, named.channel_name, named.format_kind) == (first, "Named channel", FormatKind.VIDEO)
    assert rows[("Named", 2)].campaign_line_id == second
    assert rows[("Elsewhere", 1)].campaign_line_id == other
    assert named.campaign_id == rows[("Named", 2)].campaign_id != rows[("Elsewhere", 1)].campaign_id


def test_the_sums_of_the_quality_checks_are_read_with_the_same_statement_whatever_the_days_stored(
    rolled_back_session: Session,
) -> None:
    line = insert_campaign_line(rolled_back_session)
    batch = insert_ingestion_batch(rolled_back_session)
    for day in range(1, 10):
        _quality_day(rolled_back_session, line, date(2026, 8, day), batch, impressions=100, clicks=1,
                     measurable_impressions=90, viewable_impressions=60, video_completions=40)
    statements: list[str] = []

    def record(conn, cursor, statement, *args):  # type: ignore[no-untyped-def]
        statements.append(statement)

    engine = rolled_back_session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        rows = _running(rolled_back_session)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len(rows) == 1 and len(statements) == 1
    assert "daily_deliveries" in statements[0].lower() and "group by" not in statements[0].lower()
    assert rows[0].delivered_impressions == 900
