# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from oscclip.kitty import transport
from tests.fake_tty import FakeTty
from tests.helpers import REQUEST_ID


@pytest.fixture
def make_tty() -> Callable[..., FakeTty]:
    """Factory for scripted FakeTty instances."""

    def factory(responses: bytes = b"") -> FakeTty:
        return FakeTty(responses)

    return factory


@pytest.fixture(autouse=True)
def fixed_request_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a fixed OSC 5522 request id, so that responses can be scripted."""
    monkeypatch.setattr(transport, "new_request_id", lambda: REQUEST_ID)
