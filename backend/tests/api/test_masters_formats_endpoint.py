"""GET /masters/formats returns each format with its kind, to every role that reads the masters."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

EXPECTED_KINDS = {"Banner": "display", "Native": "display", "Video": "video"}


@pytest.mark.parametrize("role", ["operations", "business", "finance"])
def test_each_format_carries_its_kind(client_for_roles: Callable[..., TestClient], role: str) -> None:
    response = client_for_roles(role).get("/masters/formats")

    assert response.status_code == 200
    assert {format_["name"]: format_["kind"] for format_ in response.json()} == EXPECTED_KINDS
    assert all(set(format_) == {"id", "name", "kind"} for format_ in response.json())
