# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Guard tests for the public API.

The public API is exactly what the oscclip package exports in __all__.
These tests fail on any incompatible change to it; update them only on
purpose, together with a version bump.  Only top-level names are used here.
"""

from __future__ import annotations

import base64
import dataclasses
import inspect
import io
import re
from collections.abc import Callable, Sequence

import pytest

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
        "PasteEvent",
        "Protocol",
        "RawTerminal",
        "Settings",
        "Terminal",
        "WriteOnlyTerminal",
        "clear",
        "copy",
        "copy_many",
        "find_paste_event",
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
        "name": None,
        "password": None,
    }
    assert oscclip.Settings.__dataclass_params__.frozen  # type: ignore[attr-defined]


def test_clipboard_content() -> None:
    assert [f.name for f in dataclasses.fields(oscclip.ClipboardContent)] == ["mime", "data"]
    assert oscclip.ClipboardContent("text/plain", b"x") == oscclip.ClipboardContent(
        mime="text/plain", data=b"x"
    )


def test_paste_event() -> None:
    fields = {f.name: f.default for f in dataclasses.fields(oscclip.PasteEvent)}
    assert fields == {"mimes": dataclasses.MISSING, "password": None, "primary": False}
    assert params(oscclip.find_paste_event) == [("data", POS, REQUIRED)]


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
        ("aliases", KW, ()),
    ]
    assert params(cls.copy_many) == [
        ("self", POS, REQUIRED),
        ("contents", POS, REQUIRED),
        ("aliases", KW, None),
    ]
    assert params(cls.paste) == [
        ("self", POS, REQUIRED),
        ("mimes", KW, ("text/plain",)),
        ("event", KW, None),
    ]
    for method in (
        cls.paste_image,
        cls.clear,
        cls.list_mime,
        cls.enable_paste_events,
        cls.disable_paste_events,
    ):
        assert params(method) == [("self", POS, REQUIRED)]
    assert params(cls.wait_paste_event) == [("self", POS, REQUIRED), ("timeout", POS, REQUIRED)]


def test_function_signatures() -> None:
    term = ("term", POS, REQUIRED)
    settings = ("settings", POS, oscclip.Settings())
    assert params(oscclip.copy) == [
        term,
        ("data", POS, REQUIRED),
        settings,
        ("mime", KW, "auto"),
        ("aliases", KW, ()),
    ]
    assert params(oscclip.copy_many) == [
        term,
        ("contents", POS, REQUIRED),
        settings,
        ("aliases", KW, None),
    ]
    assert params(oscclip.paste) == [
        term,
        settings,
        ("mimes", KW, ("text/plain",)),
        ("event", KW, None),
    ]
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


def test_write_only_terminal_signature() -> None:
    assert params(oscclip.WriteOnlyTerminal.__init__) == [
        ("self", POS, REQUIRED),
        ("stream", POS, None),
    ]


def test_write_only_terminal() -> None:
    stream = io.BytesIO()
    clipboard = oscclip.Clipboard(
        oscclip.Settings(protocol=oscclip.Protocol.OSC52),
        terminal=oscclip.WriteOnlyTerminal(stream),
    )
    clipboard.copy(b"Foo")
    assert stream.getvalue() == b"\x1b]52;c;" + base64.b64encode(b"Foo") + b"\x07"
    stream.seek(0)
    stream.truncate()
    clipboard.clear()
    assert stream.getvalue() == b"\x1b]52;c;!\x07"


def test_write_only_terminal_auto_uses_osc52() -> None:
    stream = io.BytesIO()
    oscclip.Clipboard(terminal=oscclip.WriteOnlyTerminal(stream)).copy(b"Foo")
    assert stream.getvalue() == b"\x1b]52;c;" + base64.b64encode(b"Foo") + b"\x07"


@pytest.mark.parametrize("protocol", list(oscclip.Protocol))
@pytest.mark.parametrize("operation", ["paste", "paste_image", "list_mime"])
def test_write_only_terminal_cannot_read(protocol: oscclip.Protocol, operation: str) -> None:
    clipboard = oscclip.Clipboard(
        oscclip.Settings(protocol=protocol), terminal=oscclip.WriteOnlyTerminal(io.BytesIO())
    )
    # list_mime with OSC 52 already fails before reading.
    with pytest.raises(oscclip.ClipboardError, match=r"cannot read|requires the kitty") as exc_info:
        getattr(clipboard, operation)()
    assert type(exc_info.value) is oscclip.ClipboardError


def test_write_only_terminal_kitty_copy_fails() -> None:
    clipboard = oscclip.Clipboard(
        oscclip.Settings(protocol=oscclip.Protocol.KITTY),
        terminal=oscclip.WriteOnlyTerminal(io.BytesIO()),
    )
    with pytest.raises(oscclip.ClipboardError, match="cannot read"):
        clipboard.copy(b"Foo")
