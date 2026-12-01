"""The migration that gives every format a kind (masters/commercial-masters, «A format carries its kind»).

The kind, `display` or `video`, decides the quality thresholds the lines of a format take. It is mandatory and
defaults to `display`; the migration sets `video` on the formats named Vídeo or Video in any case, and `display` on
every other one, whatever the locale of the database.
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from tests.conftest import BACKEND_ROOT, TEST_DATABASE_URL

BEFORE = "d9b3f5a7c2e4"  # add the costs of a campaign to the causes of a reopening
AFTER = "e4a7c1d9b3f6"  # the migration under test; later migrations are not part of these tests
SCRATCH_DB = "adops360_format_kind_migration_test"

# The formats of production (Display, Vídeo), the ones of the development seed (Banner, Native, Video) and spellings
# of video in other cases, with and without the accent.
STORED = ("Display", "Vídeo", "VIDEO", "VÍDEO", "video", "Banner", "Native", "Video", "Videoclip")
EXPECTED = {
    "Display": "display", "Vídeo": "video", "VIDEO": "video", "VÍDEO": "video", "video": "video",
    "Banner": "display", "Native": "display", "Video": "video", "Videoclip": "display",
}


@pytest.fixture
def scratch(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    """A database migrated to the revision before the migration, holding formats stored before the kind existed."""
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
        for name in STORED:
            connection.execute(text("INSERT INTO formats (name) VALUES (:name)"), {"name": name})
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def migrated(scratch: tuple[Config, Engine]) -> Engine:
    config, engine = scratch
    command.upgrade(config, AFTER)
    return engine


def _revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def _kinds(engine: Engine) -> dict[str, str]:
    with engine.connect() as connection:
        return {name: kind for name, kind in connection.execute(text("SELECT name, kind FROM formats"))}


def test_the_column_does_not_exist_before_and_is_mandatory_with_a_short_text_type_after(
    scratch: tuple[Config, Engine],
) -> None:
    config, engine = scratch
    assert "kind" not in {column["name"] for column in inspect(engine).get_columns("formats")}

    command.upgrade(config, AFTER)

    column = {column["name"]: column for column in inspect(engine).get_columns("formats")}["kind"]
    assert column["nullable"] is False
    assert str(column["type"]) == "VARCHAR(8)"


def test_every_stored_format_is_classified_by_its_name(migrated: Engine) -> None:
    assert _kinds(migrated) == EXPECTED


def test_a_format_inserted_without_a_kind_is_display(migrated: Engine) -> None:
    with migrated.begin() as connection:
        connection.execute(text("INSERT INTO formats (name) VALUES ('Audio')"))

    assert _kinds(migrated)["Audio"] == "display"


@pytest.mark.parametrize("kind", ["display", "video"])
def test_both_kinds_are_stored(migrated: Engine, kind: str) -> None:
    with migrated.begin() as connection:
        connection.execute(text("INSERT INTO formats (name, kind) VALUES ('Nuevo', :kind)"), {"kind": kind})

    assert _kinds(migrated)["Nuevo"] == kind


@pytest.mark.parametrize("kind", ["'audio'", "'Display'", "''", "NULL"])
def test_any_other_kind_is_refused(migrated: Engine, kind: str) -> None:
    with pytest.raises(IntegrityError):
        with migrated.begin() as connection:
            connection.execute(text(f"INSERT INTO formats (name, kind) VALUES ('Nuevo', {kind})"))

    assert "Nuevo" not in _kinds(migrated)


def test_downgrade_drops_the_column_and_keeps_the_formats(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)

    command.downgrade(config, "-1")

    assert "kind" not in {column["name"] for column in inspect(engine).get_columns("formats")}
    assert _revision(engine) == BEFORE
    with engine.connect() as connection:
        assert {row[0] for row in connection.execute(text("SELECT name FROM formats"))} == set(STORED)


def test_the_migration_can_run_again_after_a_downgrade(scratch: tuple[Config, Engine]) -> None:
    config, engine = scratch
    command.upgrade(config, AFTER)
    command.downgrade(config, "-1")

    command.upgrade(config, AFTER)

    assert _kinds(engine) == EXPECTED


def test_the_migration_hangs_from_the_review_causes_migration_and_the_history_has_one_head(
    scratch: tuple[Config, Engine],
) -> None:
    config, _ = scratch
    script = ScriptDirectory.from_config(config)

    assert script.get_revision(AFTER).down_revision == BEFORE
    assert len(script.get_heads()) == 1
