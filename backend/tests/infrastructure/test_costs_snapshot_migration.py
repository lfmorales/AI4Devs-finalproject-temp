"""The migration that freezes the costs and the rebate exception of a closed flight (desk-costs).

`applied_rates` gains the extra rate in force and the rebate exception that priced the flight, and its ladder accepts
step 0, which goes with an exception and only with one. The snapshot gains the extra cost, the part of the fixed cost and
the fixed cost row it was split from. A row written before this migration reads an extra rate of zero, no exception,
zero costs and no row, which were the costs of its flight: adding a column with a constant default rewrites no row, so
the append-only triggers do not fire.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from tests.conftest import BACKEND_ROOT, TEST_DATABASE_URL

BEFORE = "b5e8d1c3a9f2"  # add the fixed cost, the extra cost and the rebate exception of a campaign
AFTER = "c7a2e4f6b8d1"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_costs_snapshot_migration_test"
RATES = "applied_rates"
SNAPSHOTS = "closed_flight_snapshots"
RATES_COLUMNS = ("extra_rate", "campaign_rebate_exception_id")
SNAPSHOT_COLUMNS = ("extra_cost", "fixed_cost", "campaign_fixed_cost_id")


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding two ended flights of one campaign month, a
    rebate exception, a fixed cost and a closing header; the first flight is closed as the closing wrote it until now."""
    admin = create_engine(make_url(TEST_DATABASE_URL).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{SCRATCH_DB}"'))
    url = make_url(TEST_DATABASE_URL).set(database=SCRATCH_DB)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.upgrade(config, BEFORE)
    engine = create_engine(url)
    with engine.begin() as connection:
        _seed(connection)
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin.dispose()


def _seed(connection: Connection) -> None:
    for table in ("holding_groups", "advertisers", "dsps", "channels", "formats", "campaign_types", "sectors", "sales_reps"):
        connection.execute(text(f"INSERT INTO {table} (name) VALUES ('fixture')"))
    connection.execute(text("INSERT INTO agencies (holding_group_id, name) VALUES (1, 'fixture')"))
    connection.execute(text(
        "INSERT INTO campaigns (name, display_name, agency_id, advertiser_id, campaign_type_id, sector_id, sales_rep_id,"
        " start_date, end_date) VALUES ('c', 'c', 1, 1, 1, 1, 1, '2026-08-01', '2026-08-31')"))
    for number in (1, 2):
        connection.execute(text(
            "INSERT INTO campaign_lines (campaign_id, line_number, start_date, end_date, dsp_id, channel_id, format_id,"
            " scope, market_description, contracted_impressions, sale_cpm) VALUES"
            f" (1, {number}, '2026-08-01', '2026-08-31', 1, 1, 1, 'national', 'x', 1000000, 5.00)"))
    connection.execute(text(
        "INSERT INTO campaign_periods (campaign_id, period_year, period_month, period_start, period_end)"
        " VALUES (1, 2026, 8, '2026-08-01', '2026-08-31')"))
    for line in (1, 2):
        connection.execute(text(
            "INSERT INTO campaign_line_periods (campaign_line_id, campaign_period_id, flight_start, flight_end,"
            f" contracted_impressions) VALUES ({line}, 1, '2026-08-01', '2026-08-31', 1000000)"))
    connection.execute(text(
        "INSERT INTO users (email, full_name, is_active) VALUES ('migration@adops360.example.test', 'Migration', true)"))
    connection.execute(text(
        "INSERT INTO campaign_rebate_exceptions (campaign_id, mode, rate, counts_towards_counter, reason, created_by)"
        " VALUES (1, 'fixed_rate', 0.05, true, 'Acuerdo', 1)"))
    connection.execute(text(
        "INSERT INTO campaign_fixed_costs (campaign_period_id, amount, concept, created_by)"
        " VALUES (1, 500.00, 'Producción', 1)"))
    connection.execute(text(
        "INSERT INTO month_closings (period_year, period_month, closed_at, closed_by, as_of)"
        " VALUES (2026, 8, '2026-09-01 12:00', 1, '2026-08-31')"))
    connection.execute(text(_rates_sql(flight=1, step="8", exception=None)))
    connection.execute(text(_snapshot_sql(applied_rate=1, costs=None)))


def _rates_sql(flight: int, step: str, exception: str | None, extra_rate: str | None = None) -> str:
    """A rates row of a committed flight; without `exception` and `extra_rate`, as the closing wrote it until now."""
    columns, values = "", ""
    if exception is not None:
        columns, values = columns + ", campaign_rebate_exception_id", values + f", {exception}"
    if extra_rate is not None:
        columns, values = columns + ", extra_rate", values + f", {extra_rate}"
    zero_reason = "'no_schedule'" if step == "8" else "NULL"
    return (
        "INSERT INTO applied_rates (campaign_line_period_id, ladder_step, agency_exception, zero_reason, effective_rate,"
        " counter_group_id, counter_channel_id, counter_year, position_before, position_after, rebate_amount,"
        f" platform_rate, closed_at, closed_by{columns}) VALUES"
        f" ({flight}, {step}, false, {zero_reason}, 0, 1, 1, 2026, 0, 5000, 0, 1.00, '2026-09-01 12:00', 1{values})"
    )


def _snapshot_sql(applied_rate: int, costs: tuple[str, str, str] | None) -> str:
    """A snapshot of a committed flight; without `costs` (extra, fixed, fixed row), as the closing wrote it until now."""
    columns = "" if costs is None else ", extra_cost, fixed_cost, campaign_fixed_cost_id"
    values = "" if costs is None else ", " + ", ".join(costs)
    return (
        "INSERT INTO closed_flight_snapshots (applied_rate_id, month_closing_id, revenue, contracted_revenue,"
        " media_cost, rebate, platform_cost, margin, gross_revenue, delivered_impressions, delivered, window_media_cost,"
        " window_reported_revenue, window_buyer_spend, window_data_cost, gross_differs_from_buyer_spend,"
        " data_cost_reported, delivery_metric, sale_cpm, contracted_impressions, volume_commitment, billing_basis,"
        f" billable, carryover, carryover_billable, billing_adjustment_id{columns}) VALUES"
        f" ({applied_rate}, 1, 3500.00, 5000.00, 1200.00, 875.00, 700.00, 725.00, NULL, 700000, 700000.0000,"
        f" 1200.000000, 0, 0, 0, false, false, 'impressions', 5.00, 1000000, 'committed', 'minimum', 700000, 0, false,"
        f" NULL{values})"
    )


def _insert(engine: Engine, *statements: str) -> None:
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def _columns(engine: Engine, table: str) -> dict[str, Any]:
    return {column["name"]: column for column in inspect(engine).get_columns(table)}


def _revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


@pytest.fixture
def migrated(scratch: tuple[Config, Engine]) -> Engine:
    config, engine = scratch
    command.upgrade(config, AFTER)
    return engine


def _second_flight(engine: Engine, step: str = "0", exception: str | None = "1", extra_rate: str = "0.500000",
                   costs: tuple[str, str, str] = ("350.00", "500.00", "1")) -> None:
    """The second flight closed by this change's closing: an exempted flight with both costs."""
    _insert(engine, _rates_sql(flight=2, step=step, exception=exception, extra_rate=extra_rate),
            _snapshot_sql(applied_rate=2, costs=costs))


# ---------------------------------------------------------------- the columns


def test_the_columns_are_added_with_their_types(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    before = {table: set(_columns(engine, table)) for table in (RATES, SNAPSHOTS)}

    command.upgrade(config, AFTER)

    rates, snapshots = _columns(engine, RATES), _columns(engine, SNAPSHOTS)
    assert set(rates) - before[RATES] == set(RATES_COLUMNS)
    assert set(snapshots) - before[SNAPSHOTS] == set(SNAPSHOT_COLUMNS)
    assert {name: str(rates[name]["type"]) for name in RATES_COLUMNS} == {
        "extra_rate": "NUMERIC(18, 6)", "campaign_rebate_exception_id": "BIGINT",
    }
    assert {name: str(snapshots[name]["type"]) for name in SNAPSHOT_COLUMNS} == {
        "extra_cost": "NUMERIC(18, 2)", "fixed_cost": "NUMERIC(18, 2)", "campaign_fixed_cost_id": "BIGINT",
    }


def test_the_amounts_are_required_and_the_rows_they_name_are_optional(migrated: Engine) -> None:
    rates, snapshots = _columns(migrated, RATES), _columns(migrated, SNAPSHOTS)

    assert {name: rates[name]["nullable"] for name in RATES_COLUMNS} == {
        "extra_rate": False, "campaign_rebate_exception_id": True,
    }
    assert {name: snapshots[name]["nullable"] for name in SNAPSHOT_COLUMNS} == {
        "extra_cost": False, "fixed_cost": False, "campaign_fixed_cost_id": True,
    }


def test_the_rows_they_name_are_the_exception_and_the_fixed_cost(migrated: Engine) -> None:
    def referred(table: str) -> set[tuple[tuple[str, ...], str]]:
        return {(tuple(key["constrained_columns"]), key["referred_table"]) for key in inspect(migrated).get_foreign_keys(table)}

    assert (("campaign_rebate_exception_id",), "campaign_rebate_exceptions") in referred(RATES)
    assert (("campaign_fixed_cost_id",), "campaign_fixed_costs") in referred(SNAPSHOTS)


def test_rows_written_before_the_migration_read_zero_costs_and_no_exception(migrated: Engine) -> None:
    with migrated.connect() as connection:
        rates = connection.execute(text(f"SELECT ladder_step, {', '.join(RATES_COLUMNS)} FROM {RATES}")).one()
        snapshot = connection.execute(text(f"SELECT margin, {', '.join(SNAPSHOT_COLUMNS)} FROM {SNAPSHOTS}")).one()

    assert tuple(rates) == (8, Decimal("0.000000"), None)
    assert tuple(snapshot) == (Decimal("725.00"), Decimal("0.00"), Decimal("0.00"), None)


def test_a_database_with_closed_flights_is_migrated_through_its_append_only_triggers(
    scratch: tuple[Config, Engine],
) -> None:
    config, engine = scratch

    command.upgrade(config, AFTER)

    assert _revision(engine) == AFTER


# ---------------------------------------------------------------- what the database accepts and refuses


def test_an_exempted_flight_with_both_costs_is_stored_at_step_zero(migrated: Engine) -> None:
    _second_flight(migrated)

    with migrated.connect() as connection:
        row = connection.execute(text(
            f"SELECT r.ladder_step, r.extra_rate, r.campaign_rebate_exception_id, s.extra_cost, s.fixed_cost,"
            f" s.campaign_fixed_cost_id FROM {RATES} r JOIN {SNAPSHOTS} s ON s.applied_rate_id = r.id"
            " WHERE r.campaign_line_period_id = 2")).one()
    assert tuple(row) == (0, Decimal("0.500000"), 1, Decimal("350.00"), Decimal("500.00"), 1)


@pytest.mark.parametrize("step", ["1", "4", "6"])
def test_a_flight_priced_by_the_ladder_is_still_stored(migrated: Engine, step: str) -> None:
    _second_flight(migrated, step=step, exception=None)


def test_a_part_of_zero_of_a_fixed_cost_row_is_stored_with_its_row(migrated: Engine) -> None:
    _second_flight(migrated, costs=("0.00", "0.00", "1"))


@pytest.mark.parametrize(
    "values",
    [
        {"step": "0", "exception": None},          # step 0 without its exception
        {"step": "4", "exception": "1"},           # an exception at a step of the ladder
        {"step": "7", "exception": None},          # step 7 is deferred
        {"exception": "999"},                      # an exception that does not exist
        {"extra_rate": "-0.000001"},
        {"costs": ("-0.01", "500.00", "1")},
        {"costs": ("350.00", "-0.01", "1")},
        {"costs": ("350.00", "500.00", "NULL")},   # a part of a fixed cost names its row
        {"costs": ("350.00", "500.00", "999")},    # a fixed cost row that does not exist
    ],
    ids=["step-zero-without-exception", "exception-at-step-four", "step-seven", "unknown-exception",
         "negative-extra-rate", "negative-extra-cost", "negative-fixed-cost", "fixed-cost-without-row",
         "unknown-fixed-cost-row"],
)
def test_a_frozen_flight_whose_costs_or_exception_do_not_hold_together_is_refused(
    migrated: Engine, values: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        _second_flight(migrated, **values)


# ---------------------------------------------------------------- downgrade and history


def test_downgrade_drops_the_columns_and_keeps_the_frozen_flights(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)

    command.downgrade(config, "-1")

    assert not set(RATES_COLUMNS) & set(_columns(engine, RATES))
    assert not set(SNAPSHOT_COLUMNS) & set(_columns(engine, SNAPSHOTS))
    assert _revision(engine) == BEFORE
    with engine.connect() as connection:
        assert connection.execute(text(f"SELECT count(*) FROM {SNAPSHOTS}")).scalar() == 1
    with pytest.raises(IntegrityError):  # the ladder refuses step 0 again
        _insert(engine, _rates_sql(flight=2, step="0", exception=None))


def test_the_migration_hangs_from_the_costs_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
