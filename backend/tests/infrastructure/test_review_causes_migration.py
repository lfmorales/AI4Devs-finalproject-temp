"""The migration that adds the three costs of a campaign to the causes of a reopening (desk-costs).

A fixed cost, an extra cost and a rebate exception reopen a reviewed campaign month; they are edits of the campaign, not
of a flight, so they name none. The causes that were there keep their rules. A downgrade is refused while an event holds
one of the new causes: the previous revision could not hold it.
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.conftest import BACKEND_ROOT, TEST_DATABASE_URL

BEFORE = "c7a2e4f6b8d1"  # freeze the costs and the rebate exception of a closed flight
AFTER = "d9b3f5a7c2e4"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_review_causes_migration_test"
TABLE = "campaign_period_reviews"
NEW_CAUSES = ("fixed_cost", "extra_cost", "rebate_exception")
FLIGHT_EDITS = ("adjustment", "carryover", "carryover_billable")


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding one flight of one campaign month and a user."""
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
        _seed_one_flight(connection)
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin.dispose()


def _seed_one_flight(connection: Connection) -> None:
    for table in ("holding_groups", "advertisers", "dsps", "channels", "formats", "campaign_types", "sectors", "sales_reps"):
        connection.execute(text(f"INSERT INTO {table} (name) VALUES ('fixture')"))
    connection.execute(text("INSERT INTO agencies (holding_group_id, name) VALUES (1, 'fixture')"))
    connection.execute(text(
        "INSERT INTO campaigns (name, display_name, agency_id, advertiser_id, campaign_type_id, sector_id, sales_rep_id,"
        " start_date, end_date) VALUES ('c', 'c', 1, 1, 1, 1, 1, '2026-10-01', '2026-10-31')"))
    connection.execute(text(
        "INSERT INTO campaign_lines (campaign_id, line_number, start_date, end_date, dsp_id, channel_id, format_id, scope,"
        " market_description, contracted_impressions, sale_cpm) VALUES"
        " (1, 1, '2026-10-01', '2026-10-31', 1, 1, 1, 'national', 'x', 1000000, 5.00)"))
    connection.execute(text(
        "INSERT INTO campaign_periods (campaign_id, period_year, period_month, period_start, period_end)"
        " VALUES (1, 2026, 10, '2026-10-01', '2026-10-31')"))
    connection.execute(text(
        "INSERT INTO campaign_line_periods (campaign_line_id, campaign_period_id, flight_start, flight_end,"
        " contracted_impressions) VALUES (1, 1, '2026-10-01', '2026-10-31', 1000000)"))
    connection.execute(text(
        "INSERT INTO users (email, full_name, is_active) VALUES ('migration@adops360.example.test', 'Migration', true)"))


def _revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def _reopening(engine: Engine, cause: str, flight: str = "NULL") -> None:
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO campaign_period_reviews (campaign_period_id, kind, cause, campaign_line_period_id, created_by)"
            f" VALUES (1, 'reopened', '{cause}', {flight}, 1)"))


@pytest.fixture
def migrated(scratch: tuple[Config, Engine]) -> Engine:
    config, engine = scratch
    command.upgrade(config, AFTER)
    return engine


@pytest.mark.parametrize("cause", NEW_CAUSES)
def test_the_new_causes_are_refused_before_the_migration(scratch: tuple[Config, Engine], cause: str) -> None:
    _, engine = scratch

    with pytest.raises(IntegrityError):
        _reopening(engine, cause)


@pytest.mark.parametrize("cause", NEW_CAUSES)
def test_a_cost_reopens_a_campaign_month_naming_no_flight(migrated: Engine, cause: str) -> None:
    _reopening(migrated, cause)


@pytest.mark.parametrize("cause", NEW_CAUSES)
def test_a_cost_never_names_a_flight(migrated: Engine, cause: str) -> None:
    with pytest.raises(IntegrityError):
        _reopening(migrated, cause, flight="1")


@pytest.mark.parametrize("cause", FLIGHT_EDITS)
def test_an_edit_of_a_flight_still_names_its_flight(migrated: Engine, cause: str) -> None:
    _reopening(migrated, cause, flight="1")
    with pytest.raises(IntegrityError):
        _reopening(migrated, cause)


def test_a_withdrawal_still_names_no_flight_and_an_unknown_cause_is_still_refused(migrated: Engine) -> None:
    _reopening(migrated, "withdrawn")
    with pytest.raises(IntegrityError):
        _reopening(migrated, "withdrawn", flight="1")
    with pytest.raises(IntegrityError):
        _reopening(migrated, "other")


def test_downgrade_restores_the_previous_causes(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    _reopening(engine, "adjustment", flight="1")

    command.downgrade(config, "-1")

    assert _revision(engine) == BEFORE
    with pytest.raises(IntegrityError):
        _reopening(engine, "fixed_cost")


@pytest.mark.parametrize("cause", NEW_CAUSES)
def test_downgrade_is_refused_while_an_event_holds_a_new_cause(scratch: tuple[Config, Engine], cause: str) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    _reopening(engine, cause)

    with pytest.raises(DBAPIError):
        command.downgrade(config, "-1")

    assert _revision(engine) == AFTER


def test_the_migration_hangs_from_the_costs_snapshot_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
