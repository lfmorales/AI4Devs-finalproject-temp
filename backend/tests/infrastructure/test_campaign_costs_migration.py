"""The migration that adds the three costs of a campaign (finance/campaign-costs, finance/rebate-exception).

The fixed cost of a campaign month, the extra cost per thousand of a campaign and its rebate exception. The three tables
are append-only: a row is never updated or deleted, the latest of its key is the one in force. The database refuses a
negative amount or rate, a blank concept or reason, a rate above 1, an unknown mode, a fixed rate without its rate, a
rate with another mode, the flag with the `schedule` mode and no flag with the others.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.conftest import BACKEND_ROOT, TEST_DATABASE_URL

BEFORE = "f1c6d2b84a57"  # add the frozen billing to the snapshot
AFTER = "b5e8d1c3a9f2"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_campaign_costs_migration_test"

FIXED = "campaign_fixed_costs"
EXTRA = "campaign_extra_costs"
EXCEPTIONS = "campaign_rebate_exceptions"
TABLES = (FIXED, EXTRA, EXCEPTIONS)
COLUMNS = {
    FIXED: ("id", "campaign_period_id", "amount", "concept", "created_by", "created_at"),
    EXTRA: ("id", "campaign_id", "rate_per_thousand", "concept", "created_by", "created_at"),
    EXCEPTIONS: ("id", "campaign_id", "mode", "rate", "counts_towards_counter", "reason", "created_by", "created_at"),
}
# The key whose latest row is in force, followed by the id: the index the read of the row in force walks.
KEYS = {FIXED: "campaign_period_id", EXTRA: "campaign_id", EXCEPTIONS: "campaign_id"}


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding one campaign month and one user."""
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
        _seed_one_campaign_month(connection)
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin.dispose()


def _seed_one_campaign_month(connection: Connection) -> None:
    for table in ("holding_groups", "advertisers", "dsps", "channels", "formats", "campaign_types", "sectors", "sales_reps"):
        connection.execute(text(f"INSERT INTO {table} (name) VALUES ('fixture')"))
    connection.execute(text("INSERT INTO agencies (holding_group_id, name) VALUES (1, 'fixture')"))
    connection.execute(text(
        "INSERT INTO campaigns (name, display_name, agency_id, advertiser_id, campaign_type_id, sector_id, sales_rep_id,"
        " start_date, end_date) VALUES ('c', 'c', 1, 1, 1, 1, 1, '2026-10-01', '2026-10-31')"))
    connection.execute(text(
        "INSERT INTO campaign_periods (campaign_id, period_year, period_month, period_start, period_end)"
        " VALUES (1, 2026, 10, '2026-10-01', '2026-10-31')"))
    connection.execute(text(
        "INSERT INTO users (email, full_name, is_active) VALUES ('migration@adops360.example.test', 'Migration', true)"))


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


def _run(engine: Engine, statement: str) -> None:
    with engine.begin() as connection:
        connection.execute(text(statement))


def _fixed_cost(engine: Engine, amount: str = "1000.00", concept: str = "'Producción'", period: int = 1,
                author: int = 1) -> None:
    _run(engine, f"INSERT INTO {FIXED} (campaign_period_id, amount, concept, created_by)"
                 f" VALUES ({period}, {amount}, {concept}, {author})")


def _extra_cost(engine: Engine, rate: str = "0.500000", concept: str = "'Audiencia'", campaign: int = 1,
                author: int = 1) -> None:
    _run(engine, f"INSERT INTO {EXTRA} (campaign_id, rate_per_thousand, concept, created_by)"
                 f" VALUES ({campaign}, {rate}, {concept}, {author})")


def _exception(engine: Engine, mode: str = "'fixed_rate'", rate: str = "0.050000", counts: str = "true",
               reason: str = "'Acuerdo'", campaign: int = 1, author: int = 1) -> None:
    _run(engine, f"INSERT INTO {EXCEPTIONS} (campaign_id, mode, rate, counts_towards_counter, reason, created_by)"
                 f" VALUES ({campaign}, {mode}, {rate}, {counts}, {reason}, {author})")


INSERTS: dict[str, Callable[..., None]] = {FIXED: _fixed_cost, EXTRA: _extra_cost, EXCEPTIONS: _exception}


# ---------------------------------------------------------------- the tables


def test_the_tables_do_not_exist_before_and_have_their_columns_after(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    assert not set(TABLES) & set(inspect(engine).get_table_names())

    command.upgrade(config, AFTER)

    assert {table: tuple(_columns(engine, table)) for table in TABLES} == COLUMNS


def test_only_the_rate_and_the_flag_of_an_exception_are_optional(migrated: Engine) -> None:
    optional = {
        table: {name for name, column in _columns(migrated, table).items() if column["nullable"]} for table in TABLES
    }

    assert optional == {FIXED: set(), EXTRA: set(), EXCEPTIONS: {"rate", "counts_towards_counter"}}


def test_the_types_follow_the_rest_of_the_model(migrated: Engine) -> None:
    types = {table: {name: str(column["type"]) for name, column in _columns(migrated, table).items()} for table in TABLES}

    assert types[FIXED] == {
        "id": "BIGINT", "campaign_period_id": "INTEGER", "amount": "NUMERIC(18, 2)", "concept": "TEXT",
        "created_by": "INTEGER", "created_at": "TIMESTAMP",
    }
    assert types[EXTRA] == {
        "id": "BIGINT", "campaign_id": "INTEGER", "rate_per_thousand": "NUMERIC(18, 6)", "concept": "TEXT",
        "created_by": "INTEGER", "created_at": "TIMESTAMP",
    }
    assert types[EXCEPTIONS] == {
        "id": "BIGINT", "campaign_id": "INTEGER", "mode": "VARCHAR(16)", "rate": "NUMERIC(7, 6)",
        "counts_towards_counter": "BOOLEAN", "reason": "TEXT", "created_by": "INTEGER", "created_at": "TIMESTAMP",
    }


def test_no_column_is_a_floating_point_number(migrated: Engine) -> None:
    for table in TABLES:
        assert not [
            name for name, column in _columns(migrated, table).items()
            if any(word in str(column["type"]).upper() for word in ("FLOAT", "REAL", "DOUBLE"))
        ]


@pytest.mark.parametrize("table", TABLES)
def test_the_creation_moment_defaults_to_now(migrated: Engine, table: str) -> None:
    INSERTS[table](migrated)

    with migrated.connect() as connection:
        assert connection.execute(text(f"SELECT created_at IS NOT NULL FROM {table}")).scalar() is True


@pytest.mark.parametrize("table", TABLES)
def test_an_index_serves_the_row_in_force_of_its_key(migrated: Engine, table: str) -> None:
    indexes = [index["column_names"] for index in inspect(migrated).get_indexes(table)]

    assert [KEYS[table], "id"] in indexes


@pytest.mark.parametrize("table", TABLES)
def test_the_foreign_keys_are_the_key_and_the_author(migrated: Engine, table: str) -> None:
    keys = {
        (tuple(key["constrained_columns"]), key["referred_table"]) for key in inspect(migrated).get_foreign_keys(table)
    }

    referred = "campaign_periods" if table == FIXED else "campaigns"
    assert keys == {((KEYS[table],), referred), (("created_by",), "users")}


# ---------------------------------------------------------------- what the database accepts


@pytest.mark.parametrize("amount", ["0.00", "1000.00", "100.01"])
def test_a_fixed_cost_of_zero_or_above_is_stored(migrated: Engine, amount: str) -> None:
    _fixed_cost(migrated, amount=amount)


@pytest.mark.parametrize("rate", ["0", "0.5", "0.123456"])
def test_an_extra_rate_of_zero_or_above_is_stored(migrated: Engine, rate: str) -> None:
    _extra_cost(migrated, rate=rate)


@pytest.mark.parametrize(
    ("mode", "rate", "counts"),
    [("'none'", "NULL", "true"), ("'none'", "NULL", "false"), ("'fixed_rate'", "0", "true"),
     ("'fixed_rate'", "1", "false"), ("'fixed_rate'", "0.050000", "true"), ("'schedule'", "NULL", "NULL")],
)
def test_every_mode_is_stored_with_its_rate_and_flag_rule(migrated: Engine, mode: str, rate: str, counts: str) -> None:
    _exception(migrated, mode=mode, rate=rate, counts=counts)


@pytest.mark.parametrize("table", TABLES)
def test_a_key_may_have_many_rows(migrated: Engine, table: str) -> None:
    INSERTS[table](migrated)
    INSERTS[table](migrated)

    with migrated.connect() as connection:
        assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 2


# ---------------------------------------------------------------- what the database refuses


def test_a_negative_fixed_cost_is_refused(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _fixed_cost(migrated, amount="-0.01")


def test_a_negative_extra_rate_is_refused(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _extra_cost(migrated, rate="-0.000001")


@pytest.mark.parametrize("blank", ["''", "'   '"], ids=["empty", "spaces"])
@pytest.mark.parametrize("table", TABLES)
def test_a_blank_concept_or_reason_is_refused(migrated: Engine, table: str, blank: str) -> None:
    with pytest.raises(IntegrityError):
        if table == FIXED:
            _fixed_cost(migrated, concept=blank)
        elif table == EXTRA:
            _extra_cost(migrated, concept=blank)
        else:
            _exception(migrated, reason=blank)


@pytest.mark.parametrize(
    ("mode", "rate", "counts"),
    [
        ("'fixed_rate'", "-0.000001", "true"),  # a rate below 0
        ("'fixed_rate'", "1.000001", "true"),   # a rate above 1
        ("'fixed_rate'", "NULL", "true"),       # a fixed rate without its rate
        ("'none'", "0.050000", "true"),         # a rate with another mode
        ("'schedule'", "0.050000", "NULL"),
        ("'schedule'", "NULL", "true"),         # the flag with the schedule mode
        ("'none'", "NULL", "NULL"),             # no flag with the others
        ("'fixed_rate'", "0.050000", "NULL"),
        ("'other'", "NULL", "true"),            # an unknown mode
    ],
    ids=["rate-below-0", "rate-above-1", "fixed-without-rate", "none-with-rate", "schedule-with-rate",
         "schedule-with-flag", "none-without-flag", "fixed-without-flag", "unknown-mode"],
)
def test_an_inconsistent_exception_is_refused(migrated: Engine, mode: str, rate: str, counts: str) -> None:
    with pytest.raises(IntegrityError):
        _exception(migrated, mode=mode, rate=rate, counts=counts)


@pytest.mark.parametrize("table", TABLES)
def test_the_key_and_the_author_must_exist(migrated: Engine, table: str) -> None:
    key = "period" if table == FIXED else "campaign"
    with pytest.raises(IntegrityError):
        INSERTS[table](migrated, **{key: 999})
    with pytest.raises(IntegrityError):
        INSERTS[table](migrated, author=999)


@pytest.mark.parametrize("statement", ["UPDATE {table} SET created_at = now()", "DELETE FROM {table}"])
@pytest.mark.parametrize("table", TABLES)
def test_the_tables_are_append_only(migrated: Engine, table: str, statement: str) -> None:
    INSERTS[table](migrated)

    with pytest.raises(DBAPIError, match="append-only"), migrated.begin() as connection:
        connection.execute(text(statement.format(table=table)))


# ---------------------------------------------------------------- downgrade and history


def test_downgrade_drops_the_tables_and_keeps_the_campaigns(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    for insert in INSERTS.values():
        insert(engine)

    command.downgrade(config, "-1")

    assert not set(TABLES) & set(inspect(engine).get_table_names())
    assert _revision(engine) == BEFORE
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM campaign_periods")).scalar() == 1


def test_the_migration_hangs_from_the_frozen_billing_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
