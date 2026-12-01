"""The migration that freezes the target margin of a closed flight (desk-alerts).

`applied_rates` gains the target margin the flight was resolved, its source and whether its campaign was a measurement
campaign. A row written before this migration holds no target, no source and a measurement flag of false
(finance/rebate-accrual, «Rows frozen before this change»): nothing is backfilled, and adding nullable columns and a
column with a constant default rewrites no row, so the append-only triggers do not fire.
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

BEFORE = "a3d7f1b5c9e2"  # add the target margins, the quality thresholds and the measurement flags
AFTER = "b8e2d4f6a1c3"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_target_snapshot_migration_test"
RATES = "applied_rates"
COLUMNS = ("target_margin_pct", "target_margin_source", "measurement_campaign")


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding two ended flights of one campaign month and a
    closing header; the first flight is closed as the closing wrote it until now."""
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
    for table in ("holding_groups", "advertisers", "dsps", "campaign_types", "sectors", "sales_reps"):
        connection.execute(text(f"INSERT INTO {table} (name) VALUES ('fixture')"))
    connection.execute(text("INSERT INTO channels (name) VALUES ('fixture')"))
    connection.execute(text("INSERT INTO formats (name, kind) VALUES ('fixture', 'display')"))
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
        "INSERT INTO month_closings (period_year, period_month, closed_at, closed_by, as_of)"
        " VALUES (2026, 8, '2026-09-01 12:00', 1, '2026-08-31')"))
    connection.execute(text(_rates_sql(flight=1)))


def _rates_sql(flight: int, **target: str) -> str:
    """A rates row of a committed flight; without `target`, as the closing wrote it until now."""
    columns = "".join(f", {name}" for name in target)
    values = "".join(f", {value}" for value in target.values())
    return (
        "INSERT INTO applied_rates (campaign_line_period_id, ladder_step, agency_exception, zero_reason, effective_rate,"
        " counter_group_id, counter_channel_id, counter_year, position_before, position_after, rebate_amount,"
        f" platform_rate, closed_at, closed_by{columns}) VALUES"
        f" ({flight}, 8, false, 'no_schedule', 0, 1, 1, 2026, 0, 5000, 0, 1.00, '2026-09-01 12:00', 1{values})"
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


# ---------------------------------------------------------------- the columns


def test_the_columns_are_added_with_their_types(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    before = set(_columns(engine, RATES))

    command.upgrade(config, AFTER)

    rates = _columns(engine, RATES)
    assert set(rates) - before == set(COLUMNS)
    assert {name: str(rates[name]["type"]) for name in COLUMNS} == {
        "target_margin_pct": "NUMERIC(5, 2)", "target_margin_source": "VARCHAR(8)", "measurement_campaign": "BOOLEAN",
    }


def test_the_target_and_its_source_are_optional_and_the_measurement_flag_is_required(migrated: Engine) -> None:
    rates = _columns(migrated, RATES)

    assert {name: rates[name]["nullable"] for name in COLUMNS} == {
        "target_margin_pct": True, "target_margin_source": True, "measurement_campaign": False,
    }


def test_rows_written_before_the_migration_hold_no_target_no_source_and_no_measurement_flag(migrated: Engine) -> None:
    with migrated.connect() as connection:
        row = connection.execute(text(f"SELECT rebate_amount, platform_rate, {', '.join(COLUMNS)} FROM {RATES}")).one()

    assert tuple(row) == (Decimal("0.000000"), Decimal("1.000000"), None, None, False)


def test_a_database_with_closed_flights_is_migrated_through_its_append_only_triggers(
    scratch: tuple[Config, Engine],
) -> None:
    config, engine = scratch

    command.upgrade(config, AFTER)

    assert _revision(engine) == AFTER


def test_a_row_without_the_new_columns_still_reads_false_after_the_migration(migrated: Engine) -> None:
    _insert(migrated, _rates_sql(flight=2))

    with migrated.connect() as connection:
        flags = connection.execute(text(f"SELECT measurement_campaign FROM {RATES} ORDER BY id")).scalars().all()
    assert flags == [False, False]


# ---------------------------------------------------------------- what the database accepts and refuses


@pytest.mark.parametrize(
    "target",
    [
        {"target_margin_pct": "35.00", "target_margin_source": "'campaign'"},
        {"target_margin_pct": "40.00", "target_margin_source": "'default'", "measurement_campaign": "true"},
        {"target_margin_pct": "0.00", "target_margin_source": "'line'"},
        {"target_margin_pct": "100.00", "target_margin_source": "'line'"},
        {"measurement_campaign": "true"},  # a measurement campaign of a channel without a target
    ],
    ids=["campaign", "default-measurement", "zero", "one-hundred", "no-target-measurement"],
)
def test_a_frozen_target_is_stored(migrated: Engine, target: dict[str, str]) -> None:
    _insert(migrated, _rates_sql(flight=2, **target))

    with migrated.connect() as connection:
        assert connection.execute(text(f"SELECT count(*) FROM {RATES}")).scalar() == 2


@pytest.mark.parametrize(
    "target",
    [
        {"target_margin_pct": "35.00"},                                         # a target without its source
        {"target_margin_source": "'campaign'"},                                 # a source without its target
        {"target_margin_pct": "35.00", "target_margin_source": "'family'"},     # not a source
        {"target_margin_pct": "-0.01", "target_margin_source": "'line'"},
        {"target_margin_pct": "100.01", "target_margin_source": "'line'"},
        {"measurement_campaign": "NULL"},
    ],
    ids=["target-without-source", "source-without-target", "unknown-source", "below-zero", "above-one-hundred",
         "null-measurement-flag"],
)
def test_a_frozen_target_that_does_not_hold_together_is_refused(migrated: Engine, target: dict[str, str]) -> None:
    with pytest.raises(IntegrityError):
        _insert(migrated, _rates_sql(flight=2, **target))


def test_a_frozen_target_is_never_updated(migrated: Engine) -> None:
    _insert(migrated, _rates_sql(flight=2, target_margin_pct="35.00", target_margin_source="'campaign'"))

    with pytest.raises(Exception, match="append-only"):
        _insert(migrated, f"UPDATE {RATES} SET target_margin_pct = 30.00 WHERE campaign_line_period_id = 2")


# ---------------------------------------------------------------- downgrade and history


def test_downgrade_drops_the_columns_and_keeps_the_frozen_flights(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    _insert(engine, _rates_sql(flight=2, target_margin_pct="35.00", target_margin_source="'campaign'",
                               measurement_campaign="true"))

    command.downgrade(config, "-1")

    assert not set(COLUMNS) & set(_columns(engine, RATES))
    assert _revision(engine) == BEFORE
    with engine.connect() as connection:
        assert connection.execute(text(f"SELECT count(*) FROM {RATES}")).scalar() == 2


def test_upgrade_after_downgrade_reads_every_row_as_frozen_before_this_change(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    _insert(engine, _rates_sql(flight=2, target_margin_pct="35.00", target_margin_source="'campaign'",
                               measurement_campaign="true"))
    command.downgrade(config, "-1")

    command.upgrade(config, AFTER)

    with engine.connect() as connection:
        rows = connection.execute(text(f"SELECT {', '.join(COLUMNS)} FROM {RATES} ORDER BY id")).all()
    assert [tuple(row) for row in rows] == [(None, None, False), (None, None, False)]


def test_the_migration_hangs_from_the_settings_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
