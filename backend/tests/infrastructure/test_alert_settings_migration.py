"""The migration that adds the settings of the control desk's warnings (campaign/alert-settings).

Three append-only tables hold the target margins, the quality thresholds and the measurement flags, each row with its
author and its moment, and the migration inserts the eight initial defaults with no author. The database refuses a level
without its key or with another level's key, a percentage outside 0 to 100, a default without a value, a campaign or line
row without an author, a display VTR, and a line threshold that names a format kind.
"""

from collections.abc import Callable, Iterator
from decimal import Decimal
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

BEFORE = "e4a7c1d9b3f6"  # give every format a kind
AFTER = "a3d7f1b5c9e2"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_alert_settings_migration_test"

MARGINS = "target_margin_settings"
THRESHOLDS = "quality_threshold_settings"
MEASUREMENTS = "campaign_measurement_settings"
TABLES = (MARGINS, THRESHOLDS, MEASUREMENTS)
COLUMNS = {
    MARGINS: ("id", "level", "channel_family", "campaign_id", "campaign_line_id", "target_margin_pct", "created_by",
              "created_at"),
    THRESHOLDS: ("id", "level", "format_kind", "metric", "campaign_id", "campaign_line_id", "threshold_pct",
                 "created_by", "created_at"),
    MEASUREMENTS: ("id", "campaign_id", "measurement", "created_by", "created_at"),
}

# The eight initial defaults, as the table of `campaign/alert-settings` gives them.
EXPECTED_TARGET_MARGINS = {"display": Decimal("40.00"), "dooh": Decimal("25.00"), "ctv": Decimal("25.00")}
EXPECTED_THRESHOLDS = {
    ("display", "ctr"): Decimal("0.40"),
    ("display", "viewability"): Decimal("65.00"),
    ("video", "ctr"): Decimal("0.10"),
    ("video", "viewability"): Decimal("65.00"),
    ("video", "vtr"): Decimal("75.00"),
}


def _create_scratch(monkeypatch: pytest.MonkeyPatch, *, seeded: bool) -> Iterator[tuple[Config, Engine]]:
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
    if seeded:
        with engine.begin() as connection:
            _seed_one_campaign_with_a_line(connection)
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding one campaign with one line and one user."""
    yield from _create_scratch(monkeypatch, seeded=True)


@pytest.fixture
def empty_scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """The same revision with no row at all, as a database whose masters are loaded after the migrations."""
    yield from _create_scratch(monkeypatch, seeded=False)


def _seed_one_campaign_with_a_line(connection: Connection) -> None:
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


def _scalar(engine: Engine, statement: str) -> Any:
    with engine.connect() as connection:
        return connection.execute(text(statement)).scalar()


def _margin(engine: Engine, level: str = "'campaign'", family: str = "NULL", campaign: str = "1", line: str = "NULL",
            pct: str = "35.00", author: str = "1") -> None:
    _run(engine, f"INSERT INTO {MARGINS} (level, channel_family, campaign_id, campaign_line_id, target_margin_pct,"
                 f" created_by) VALUES ({level}, {family}, {campaign}, {line}, {pct}, {author})")


def _threshold(engine: Engine, level: str = "'campaign'", kind: str = "'video'", metric: str = "'ctr'",
               campaign: str = "1", line: str = "NULL", pct: str = "0.20", author: str = "1") -> None:
    _run(engine, f"INSERT INTO {THRESHOLDS} (level, format_kind, metric, campaign_id, campaign_line_id, threshold_pct,"
                 f" created_by) VALUES ({level}, {kind}, {metric}, {campaign}, {line}, {pct}, {author})")


def _measurement(engine: Engine, value: str = "true", campaign: int = 1, author: int = 1) -> None:
    _run(engine, f"INSERT INTO {MEASUREMENTS} (campaign_id, measurement, created_by)"
                 f" VALUES ({campaign}, {value}, {author})")


def _a_row_of(engine: Engine, table: str) -> None:
    """One valid row of the table, at the campaign level."""
    if table == MARGINS:
        _margin(engine)
    elif table == THRESHOLDS:
        _threshold(engine)
    else:
        _measurement(engine)


# ---------------------------------------------------------------- the tables


def test_the_tables_do_not_exist_before_and_have_their_columns_after(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    assert not set(TABLES) & set(inspect(engine).get_table_names())

    command.upgrade(config, AFTER)

    assert {table: tuple(_columns(engine, table)) for table in TABLES} == COLUMNS


def test_the_optional_columns_are_the_keys_the_level_leaves_out_and_the_values_that_inherit(migrated: Engine) -> None:
    optional = {
        table: {name for name, column in _columns(migrated, table).items() if column["nullable"]} for table in TABLES
    }

    assert optional == {
        MARGINS: {"channel_family", "campaign_id", "campaign_line_id", "target_margin_pct", "created_by"},
        THRESHOLDS: {"format_kind", "campaign_id", "campaign_line_id", "threshold_pct", "created_by"},
        MEASUREMENTS: set(),
    }


def test_the_types_follow_the_rest_of_the_model(migrated: Engine) -> None:
    types = {table: {name: str(column["type"]) for name, column in _columns(migrated, table).items()} for table in TABLES}

    assert types[MARGINS] == {
        "id": "BIGINT", "level": "VARCHAR(16)", "channel_family": "VARCHAR(8)", "campaign_id": "INTEGER",
        "campaign_line_id": "INTEGER", "target_margin_pct": "NUMERIC(5, 2)", "created_by": "INTEGER",
        "created_at": "TIMESTAMP",
    }
    assert types[THRESHOLDS] == {
        "id": "BIGINT", "level": "VARCHAR(16)", "format_kind": "VARCHAR(8)", "metric": "VARCHAR(16)",
        "campaign_id": "INTEGER", "campaign_line_id": "INTEGER", "threshold_pct": "NUMERIC(5, 2)",
        "created_by": "INTEGER", "created_at": "TIMESTAMP",
    }
    assert types[MEASUREMENTS] == {
        "id": "BIGINT", "campaign_id": "INTEGER", "measurement": "BOOLEAN", "created_by": "INTEGER",
        "created_at": "TIMESTAMP",
    }


def test_no_column_is_a_floating_point_number(migrated: Engine) -> None:
    for table in TABLES:
        assert not [
            name for name, column in _columns(migrated, table).items()
            if any(word in str(column["type"]).upper() for word in ("FLOAT", "REAL", "DOUBLE"))
        ]


@pytest.mark.parametrize("table", TABLES)
def test_the_creation_moment_defaults_to_now(migrated: Engine, table: str) -> None:
    _a_row_of(migrated, table)

    assert _scalar(migrated, f"SELECT created_at IS NOT NULL FROM {table}") is True


@pytest.mark.parametrize(
    ("table", "key"),
    [(MARGINS, "campaign_id"), (MARGINS, "campaign_line_id"), (THRESHOLDS, "campaign_id"),
     (THRESHOLDS, "campaign_line_id"), (MEASUREMENTS, "campaign_id")],
)
def test_an_index_serves_the_row_in_force_of_its_key(migrated: Engine, table: str, key: str) -> None:
    indexes = [index["column_names"] for index in inspect(migrated).get_indexes(table)]

    assert [key, "id"] in indexes


def test_the_foreign_keys_are_the_campaign_the_line_and_the_author(migrated: Engine) -> None:
    keys = {
        table: {(tuple(key["constrained_columns"]), key["referred_table"]) for key in inspect(migrated).get_foreign_keys(table)}
        for table in TABLES
    }

    assert keys[MARGINS] == {(("campaign_id",), "campaigns"), (("campaign_line_id",), "campaign_lines"),
                             (("created_by",), "users")}
    assert keys[THRESHOLDS] == keys[MARGINS]
    assert keys[MEASUREMENTS] == {(("campaign_id",), "campaigns"), (("created_by",), "users")}


# ---------------------------------------------------------------- the eight initial defaults


def _default_margins(engine: Engine) -> dict[str, Decimal]:
    with engine.connect() as connection:
        rows = connection.execute(text(
            f"SELECT channel_family, target_margin_pct FROM {MARGINS} WHERE level = 'default'")).all()
    return {family: pct for family, pct in rows}


def _default_thresholds(engine: Engine) -> dict[tuple[str, str], Decimal]:
    with engine.connect() as connection:
        rows = connection.execute(text(
            f"SELECT format_kind, metric, threshold_pct FROM {THRESHOLDS} WHERE level = 'default'")).all()
    return {(kind, metric): pct for kind, metric, pct in rows}


def test_a_new_database_has_the_eight_defaults_and_nothing_else(empty_scratch: tuple[Config, Engine]) -> None:
    config, engine = empty_scratch

    command.upgrade(config, AFTER)

    assert _default_margins(engine) == EXPECTED_TARGET_MARGINS
    assert _default_thresholds(engine) == EXPECTED_THRESHOLDS
    assert _scalar(engine, f"SELECT count(*) FROM {MARGINS}") == 3
    assert _scalar(engine, f"SELECT count(*) FROM {THRESHOLDS}") == 5
    assert _scalar(engine, f"SELECT count(*) FROM {MEASUREMENTS}") == 0


def test_the_eight_defaults_have_no_author(empty_scratch: tuple[Config, Engine]) -> None:
    config, engine = empty_scratch

    command.upgrade(config, AFTER)

    assert _scalar(engine, f"SELECT count(*) FROM {MARGINS} WHERE created_by IS NOT NULL") == 0
    assert _scalar(engine, f"SELECT count(*) FROM {THRESHOLDS} WHERE created_by IS NOT NULL") == 0


def test_the_defaults_do_not_depend_on_the_channel_or_the_format_catalogues(
    empty_scratch: tuple[Config, Engine],
) -> None:
    config, engine = empty_scratch
    assert _scalar(engine, "SELECT count(*) FROM channels") == 0
    assert _scalar(engine, "SELECT count(*) FROM formats") == 0

    command.upgrade(config, AFTER)

    assert len(_default_margins(engine)) == 3
    assert len(_default_thresholds(engine)) == 5


def test_a_database_with_data_gets_the_same_eight_defaults_and_keeps_its_rows(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch

    command.upgrade(config, AFTER)

    assert _default_margins(engine) == EXPECTED_TARGET_MARGINS
    assert _default_thresholds(engine) == EXPECTED_THRESHOLDS
    assert _scalar(engine, "SELECT count(*) FROM campaign_lines") == 1
    assert _scalar(engine, "SELECT count(*) FROM campaigns") == 1


def test_there_is_no_display_vtr_default(migrated: Engine) -> None:
    assert _scalar(migrated, f"SELECT count(*) FROM {THRESHOLDS} WHERE format_kind = 'display' AND metric = 'vtr'") == 0


# ---------------------------------------------------------------- what the database accepts


@pytest.mark.parametrize("pct", ["0", "0.00", "35.00", "100", "100.00"])
def test_a_target_margin_from_0_to_100_is_stored_at_the_campaign_and_line_levels(migrated: Engine, pct: str) -> None:
    _margin(migrated, pct=pct)
    _margin(migrated, level="'line'", campaign="NULL", line="1", pct=pct)


@pytest.mark.parametrize("pct", ["0", "0.40", "65.00", "100"])
def test_a_threshold_from_0_to_100_is_stored_at_the_campaign_and_line_levels(migrated: Engine, pct: str) -> None:
    _threshold(migrated, pct=pct)
    _threshold(migrated, level="'line'", kind="NULL", campaign="NULL", line="1", pct=pct)


def test_a_campaign_or_line_row_without_a_value_means_the_inherited_value(migrated: Engine) -> None:
    _margin(migrated, pct="NULL")
    _margin(migrated, level="'line'", campaign="NULL", line="1", pct="NULL")
    _threshold(migrated, pct="NULL")
    _threshold(migrated, level="'line'", kind="NULL", campaign="NULL", line="1", pct="NULL")


def test_a_default_may_be_recorded_by_a_user_or_have_no_author(migrated: Engine) -> None:
    _margin(migrated, level="'default'", family="'display'", campaign="NULL", pct="41.00", author="1")
    _margin(migrated, level="'default'", family="'dooh'", campaign="NULL", pct="26.00", author="NULL")
    _threshold(migrated, level="'default'", campaign="NULL", pct="0.15", author="1")
    _threshold(migrated, level="'default'", campaign="NULL", metric="'viewability'", pct="60.00", author="NULL")


def test_a_video_vtr_is_stored_at_the_default_and_campaign_levels(migrated: Engine) -> None:
    _threshold(migrated, level="'default'", campaign="NULL", metric="'vtr'", pct="70.00")
    _threshold(migrated, metric="'vtr'", pct="70.00")


@pytest.mark.parametrize("value", ["true", "false"])
def test_a_measurement_flag_is_stored_both_ways(migrated: Engine, value: str) -> None:
    _measurement(migrated, value=value)


@pytest.mark.parametrize("table", TABLES)
def test_a_key_may_have_many_rows(migrated: Engine, table: str) -> None:
    _a_row_of(migrated, table)
    _a_row_of(migrated, table)

    # The initial defaults are rows too, of the default level, which the campaign key does not hold.
    assert _scalar(migrated, f"SELECT count(*) FROM {table} WHERE campaign_id = 1") == 2


# ---------------------------------------------------------------- what the database refuses


@pytest.mark.parametrize("insert", [
    lambda engine: _margin(engine, level="'region'"),
    lambda engine: _threshold(engine, level="'region'"),
], ids=["margin", "threshold"])
def test_an_unknown_level_is_refused(migrated: Engine, insert: Callable[[Engine], None]) -> None:
    with pytest.raises(IntegrityError):
        insert(migrated)


@pytest.mark.parametrize(
    "arguments",
    [
        {"level": "'campaign'", "campaign": "NULL"},                       # a campaign row without its campaign
        {"level": "'campaign'", "line": "1"},                              # a campaign row with a line
        {"level": "'campaign'", "family": "'display'"},                    # a campaign row with a family
        {"level": "'line'", "campaign": "NULL", "line": "NULL"},           # a line row without its line
        {"level": "'line'", "campaign": "1", "line": "1"},                 # a line row with a campaign
        {"level": "'line'", "campaign": "NULL", "line": "1", "family": "'display'"},
        {"level": "'default'", "family": "NULL", "campaign": "NULL"},      # a default without its family
        {"level": "'default'", "family": "'display'", "campaign": "1"},    # a default with a campaign
        {"level": "'default'", "family": "'display'", "campaign": "NULL", "line": "1"},
        {"level": "'default'", "family": "'digital'", "campaign": "NULL"},  # an unknown family
    ],
    ids=["campaign-no-campaign", "campaign-with-line", "campaign-with-family", "line-no-line", "line-with-campaign",
         "line-with-family", "default-no-family", "default-with-campaign", "default-with-line", "unknown-family"],
)
def test_a_target_margin_whose_level_does_not_name_exactly_its_key_is_refused(
    migrated: Engine, arguments: dict[str, str],
) -> None:
    with pytest.raises(IntegrityError):
        _margin(migrated, **arguments)


@pytest.mark.parametrize(
    "arguments",
    [
        {"level": "'campaign'", "campaign": "NULL"},
        {"level": "'campaign'", "line": "1"},
        {"level": "'campaign'", "kind": "NULL"},                           # a campaign threshold needs its kind
        {"level": "'line'", "campaign": "NULL", "line": "NULL", "kind": "NULL"},
        {"level": "'line'", "campaign": "1", "line": "1", "kind": "NULL"},
        {"level": "'line'", "campaign": "NULL", "line": "1", "kind": "'video'"},  # a line threshold with a kind
        {"level": "'default'", "campaign": "NULL", "kind": "NULL"},         # a default needs its kind
        {"level": "'default'", "campaign": "1"},
        {"level": "'default'", "campaign": "NULL", "line": "1"},
    ],
    ids=["campaign-no-campaign", "campaign-with-line", "campaign-no-kind", "line-no-line", "line-with-campaign",
         "line-with-kind", "default-no-kind", "default-with-campaign", "default-with-line"],
)
def test_a_threshold_whose_level_does_not_name_exactly_its_key_is_refused(
    migrated: Engine, arguments: dict[str, str],
) -> None:
    with pytest.raises(IntegrityError):
        _threshold(migrated, **arguments)


@pytest.mark.parametrize("pct", ["-0.01", "100.01", "101", "-1"])
def test_a_percentage_outside_0_to_100_is_refused(migrated: Engine, pct: str) -> None:
    with pytest.raises(IntegrityError):
        _margin(migrated, pct=pct)
    with pytest.raises(IntegrityError):
        _threshold(migrated, pct=pct)


def test_a_default_without_a_value_is_refused(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _margin(migrated, level="'default'", family="'display'", campaign="NULL", pct="NULL")
    with pytest.raises(IntegrityError):
        _threshold(migrated, level="'default'", campaign="NULL", pct="NULL")


def test_a_campaign_or_line_row_without_an_author_is_refused(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _margin(migrated, author="NULL")
    with pytest.raises(IntegrityError):
        _margin(migrated, level="'line'", campaign="NULL", line="1", author="NULL")
    with pytest.raises(IntegrityError):
        _threshold(migrated, author="NULL")
    with pytest.raises(IntegrityError):
        _threshold(migrated, level="'line'", kind="NULL", campaign="NULL", line="1", author="NULL")


@pytest.mark.parametrize("level", ["'default'", "'campaign'"])
def test_a_display_vtr_is_refused(migrated: Engine, level: str) -> None:
    campaign = "NULL" if level == "'default'" else "1"

    with pytest.raises(IntegrityError):
        _threshold(migrated, level=level, kind="'display'", metric="'vtr'", campaign=campaign)


@pytest.mark.parametrize(("kind", "metric"), [("'audio'", "'ctr'"), ("'video'", "'reach'")])
def test_an_unknown_kind_or_metric_is_refused(migrated: Engine, kind: str, metric: str) -> None:
    with pytest.raises(IntegrityError):
        _threshold(migrated, kind=kind, metric=metric)


def test_a_measurement_flag_needs_its_value_and_its_author(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _measurement(migrated, value="NULL")
    with pytest.raises(IntegrityError):
        _run(migrated, f"INSERT INTO {MEASUREMENTS} (campaign_id, measurement) VALUES (1, true)")


@pytest.mark.parametrize("table", TABLES)
def test_the_campaign_the_line_and_the_author_must_exist(migrated: Engine, table: str) -> None:
    with pytest.raises(IntegrityError):
        if table == MARGINS:
            _margin(migrated, campaign="999")
        elif table == THRESHOLDS:
            _threshold(migrated, campaign="999")
        else:
            _measurement(migrated, campaign=999)
    with pytest.raises(IntegrityError):
        if table == MARGINS:
            _margin(migrated, author="999")
        elif table == THRESHOLDS:
            _threshold(migrated, author="999")
        else:
            _measurement(migrated, author=999)


def test_the_line_must_exist(migrated: Engine) -> None:
    with pytest.raises(IntegrityError):
        _margin(migrated, level="'line'", campaign="NULL", line="999")
    with pytest.raises(IntegrityError):
        _threshold(migrated, level="'line'", kind="NULL", campaign="NULL", line="999")


@pytest.mark.parametrize("statement", ["UPDATE {table} SET created_at = now()", "DELETE FROM {table}"])
@pytest.mark.parametrize("table", TABLES)
def test_the_tables_are_append_only(migrated: Engine, table: str, statement: str) -> None:
    _a_row_of(migrated, table)

    with pytest.raises(DBAPIError, match="append-only"), migrated.begin() as connection:
        connection.execute(text(statement.format(table=table)))


@pytest.mark.parametrize("table", [MARGINS, THRESHOLDS])
def test_the_initial_defaults_are_append_only_too(migrated: Engine, table: str) -> None:
    with pytest.raises(DBAPIError, match="append-only"), migrated.begin() as connection:
        connection.execute(text(f"UPDATE {table} SET created_at = now() WHERE level = 'default'"))
    with pytest.raises(DBAPIError, match="append-only"), migrated.begin() as connection:
        connection.execute(text(f"DELETE FROM {table} WHERE level = 'default'"))


# ---------------------------------------------------------------- downgrade and history


def test_downgrade_drops_the_tables_and_keeps_the_campaigns(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    for table in TABLES:
        _a_row_of(engine, table)

    command.downgrade(config, "-1")

    assert not set(TABLES) & set(inspect(engine).get_table_names())
    assert _revision(engine) == BEFORE
    assert _scalar(engine, "SELECT count(*) FROM campaigns") == 1
    assert _scalar(engine, "SELECT count(*) FROM campaign_lines") == 1


def test_upgrade_downgrade_upgrade_on_an_empty_database_ends_with_the_eight_defaults(
    empty_scratch: tuple[Config, Engine],
) -> None:
    config, engine = empty_scratch

    command.upgrade(config, AFTER)
    command.downgrade(config, "-1")
    command.upgrade(config, AFTER)

    assert _default_margins(engine) == EXPECTED_TARGET_MARGINS
    assert _default_thresholds(engine) == EXPECTED_THRESHOLDS


def test_the_migration_hangs_from_the_format_kind_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
