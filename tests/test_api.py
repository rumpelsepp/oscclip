# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Guard tests for the public API.

The public API is exactly what the oscclip package exports in __all__.
These tests fail on any incompatible change to it; update them only on
purpose, together with a version bump.  Only top-level names are used here.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from collections.abc import Callable, Sequence

import oscclip

REQUIRED = inspect.Parameter.empty
POS = "POSITIONAL_OR_KEYWORD"
KW = "KEYWORD_ONLY"


def params(func: Callable[..., object]) -> list[tuple[str, str, object]]:
    """Return name, kind and default of all parameters of func."""
    return [(p.name, p.kind.name, p.default) for p in inspect.signature(func).parameters.values()]


def test_exports() -> None:
    assert sorted(oscclip.__all__) == [
        "Clipboard",
        "ClipboardContent",
        "ClipboardDeniedError",
        "ClipboardError",
        "ClipboardProtocolError",
        "ClipboardTimeoutError",
        "Protocol",
        "RawTerminal",
        "Settings",
        "Terminal",
        "clear",
        "copy",
        "list_mime",
        "paste",
        "paste_image",
    ]
    for name in oscclip.__all__:
        assert hasattr(oscclip, name)


def test_protocol_values() -> None:
    assert {p.name: p.value for p in oscclip.Protocol} == {
        "AUTO": "auto",
        "KITTY": "kitty",
        "OSC52": "osc52",
    }


def test_settings() -> None:
    fields = {f.name: f.default for f in dataclasses.fields(oscclip.Settings)}
    assert fields == {
        "primary": False,
        "bypass": False,
        "protocol": oscclip.Protocol.AUTO,
        "timeout": 10.0,
    }
    assert oscclip.Settings.__dataclass_params__.frozen  # type: ignore[attr-defined]


def test_clipboard_content() -> None:
    assert [f.name for f in dataclasses.fields(oscclip.ClipboardContent)] == ["mime", "data"]
    assert oscclip.ClipboardContent("text/plain", b"x") == oscclip.ClipboardContent(
        mime="text/plain", data=b"x"
    )


def test_errors() -> None:
    assert issubclass(oscclip.ClipboardError, Exception)
    for error in (
        oscclip.ClipboardDeniedError,
        oscclip.ClipboardProtocolError,
        oscclip.ClipboardTimeoutError,
    ):
        assert issubclass(error, oscclip.ClipboardError)


def test_clipboard_signatures() -> None:
    cls = oscclip.Clipboard
    assert params(cls.__init__) == [
        ("self", POS, REQUIRED),
        ("settings", POS, oscclip.Settings()),
        ("terminal", KW, None),
    ]
    assert params(cls.copy) == [
        ("self", POS, REQUIRED),
        ("data", POS, REQUIRED),
        ("mime", KW, "auto"),
    ]
    assert params(cls.paste) == [("self", POS, REQUIRED), ("mimes", KW, ("text/plain",))]
    for method in (cls.paste_image, cls.clear, cls.list_mime):
        assert params(method) == [("self", POS, REQUIRED)]


def test_function_signatures() -> None:
    term = ("term", POS, REQUIRED)
    settings = ("settings", POS, oscclip.Settings())
    assert params(oscclip.copy) == [term, ("data", POS, REQUIRED), settings, ("mime", KW, "auto")]
    assert params(oscclip.paste) == [term, settings, ("mimes", KW, ("text/plain",))]
    for func in (oscclip.paste_image, oscclip.clear, oscclip.list_mime):
        assert params(func) == [term, settings]


def test_raw_terminal_signature() -> None:
    assert params(oscclip.RawTerminal.__init__) == [
        ("self", POS, REQUIRED),
        ("path", POS, "/dev/tty"),
        ("max_buffer_size", KW, 64 * 1024 * 1024),
    ]
    for name in ("__enter__", "__exit__", "write", "read_until"):
        assert callable(getattr(oscclip.RawTerminal, name))


class CustomTerminal:
    """A user supplied terminal, matching Terminal only structurally."""

    def write(self, data: bytes) -> None:
        pass

    def read_until(
        self, patterns: Sequence[re.Pattern[bytes]], timeout: float
    ) -> re.Match[bytes] | None:
        return None


def test_custom_terminal() -> None:
    # Annotated so that mypy and ty check the structural Terminal protocol.
    terminal: oscclip.Terminal = CustomTerminal()
    oscclip.Clipboard(terminal=terminal).copy(b"Foo")
