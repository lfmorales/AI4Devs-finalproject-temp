"""Every channel that any source of masters can create, except a demonstration channel, has a channel family.

The family decides a flight's default target margin and its quality metrics, derived from the channel's name
(`channel_family`). A channel whose name is in none of the four of the catalogue would silently have no default target,
so a source that creates one makes this fail by naming it. The sources are the development seed with the margin demo,
the test fixture of master data and the example masters file, each loaded into an empty test database.
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.value_objects.alert_settings import channel_family
from app.infrastructure.persistence.models.masters import ChannelRecord
from scripts import seed_dev_data, seed_margin_demo
from scripts.load_masters import EXIT_OK, main
from tests.conftest import BACKEND_ROOT
from tests.fixtures.master_data import seed_master_data

EXAMPLE_FILE = BACKEND_ROOT.parent / "deploy" / "masters.example.json"
DEMO_PREFIX = "DEMO"
TODAY = date(2026, 10, 28)
STARTED_AT = datetime(2026, 10, 28, 8, 0)
DEV_USER_EMAIL = "dev.finance@example.org"


def _channel_names(session: Session) -> list[str]:
    return list(session.scalars(select(ChannelRecord.name).order_by(ChannelRecord.name)))


def _assert_every_channel_has_a_family(session: Session) -> None:
    """The check itself: no stored channel lacks a family, but the demonstration channels, which have none by design."""
    names = _channel_names(session)
    assert names, "the source created no channel"
    without_family = [
        name for name in names if not name.startswith(DEMO_PREFIX) and channel_family(name) is None
    ]
    assert not without_family, f"channels without a channel family: {without_family}"


def _load_example(session: Session, masters_file: Path) -> None:
    code = main([str(masters_file)], out=lambda _line: None, session_factory=lambda: session)
    assert code == EXIT_OK


def _example_with_a_channel(tmp_path: Path, name: str) -> Path:
    """A copy of the example masters file, in the test's own scratch data, with one more channel."""
    content: dict[str, Any] = json.loads(EXAMPLE_FILE.read_text(encoding="utf-8"))
    content["channels"].append({"name": name})
    copy = tmp_path / "masters.json"
    copy.write_text(json.dumps(content), encoding="utf-8")
    return copy


def test_the_development_seed_with_the_margin_demo_creates_only_channels_with_a_family(
    rolled_back_session: Session,
) -> None:
    seed_dev_data.seed(rolled_back_session, DEV_USER_EMAIL)
    seed_margin_demo.seed(rolled_back_session, TODAY, STARTED_AT)

    _assert_every_channel_has_a_family(rolled_back_session)
    assert any(name.startswith(DEMO_PREFIX) for name in _channel_names(rolled_back_session))


def test_the_master_data_fixture_creates_only_channels_with_a_family(rolled_back_session: Session) -> None:
    seed_master_data(rolled_back_session)

    _assert_every_channel_has_a_family(rolled_back_session)


def test_the_example_masters_file_creates_only_channels_with_a_family(rolled_back_session: Session) -> None:
    _load_example(rolled_back_session, EXAMPLE_FILE)

    _assert_every_channel_has_a_family(rolled_back_session)


def test_a_channel_with_no_family_is_reported_by_its_name(rolled_back_session: Session, tmp_path: Path) -> None:
    _load_example(rolled_back_session, _example_with_a_channel(tmp_path, "Programática"))

    with pytest.raises(AssertionError, match="Programática"):
        _assert_every_channel_has_a_family(rolled_back_session)


def test_a_demonstration_channel_needs_no_family(rolled_back_session: Session, tmp_path: Path) -> None:
    _load_example(rolled_back_session, _example_with_a_channel(tmp_path, "DEMO Channel"))

    _assert_every_channel_has_a_family(rolled_back_session)
