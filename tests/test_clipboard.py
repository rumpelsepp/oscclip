# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Tests for the high level clipboard API."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from oscclip import clipboard, kitty
from oscclip.errors import ClipboardError, ClipboardTimeoutError
from oscclip.sequences import ST
from tests.fake_tty import FakeTty
from tests.helpers import (
    DECRPM_SUPPORTED,
    b64,
    png_bytes,
    read_data,
    read_done,
    read_ok,
    write_done,
)


def test_copy_kitty_auto(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.copy(tty, b"data")
    assert tty.written[0] == b"\x1b[?5522$p"
    assert tty.written[1] == b"\x1b]5522;type=write:id=test" + ST


def test_copy_osc52_fallback(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    clipboard.copy(tty, b"data")
    assert tty.written == [b"\x1b[?5522$p", b"\x1b]52;c;" + b64(b"data") + b"\x07"]


def test_copy_osc52_explicit(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    clipboard.copy(tty, b"data", settings)
    assert tty.written == [b"\x1b]52;c;" + b64(b"data") + b"\x07"]


def test_copy_kitty_mime(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.copy(tty, b"\x89PNG\r\n\x1a\ndata", mime="image/png")
    wdata = b"type=wdata:mime=" + b64(b"image/png") + b":id=test;"
    assert any(wdata in entry for entry in tty.written)


def test_copy_auto_sniffs_image(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.copy(tty, b"\x89PNG\r\n\x1a\ndata")
    wdata = b"type=wdata:mime=" + b64(b"image/png") + b":id=test;"
    assert any(wdata in entry for entry in tty.written)


def test_copy_auto_sniffs_text(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    clipboard.copy(tty, b"plain text")
    assert tty.written == [b"\x1b[?5522$p", b"\x1b]52;c;" + b64(b"plain text") + b"\x07"]


def test_copy_kitty_explicit_unsupported(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    settings = clipboard.Settings(protocol=clipboard.Protocol.KITTY)
    with pytest.raises(ClipboardError):
        clipboard.copy(tty, b"data", settings)


def test_copy_mime_requires_kitty(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    with pytest.raises(ClipboardError):
        clipboard.copy(tty, b"data", mime="image/png")


def test_copy_bypass_wraps_writes(
    make_tty: Callable[..., FakeTty], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TMUX", "/tmp/sock,1,0")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("STY", raising=False)
    tty = make_tty()
    clipboard.copy(tty, b"data", clipboard.Settings(bypass=True))
    assert all(entry.startswith(b"\x1bPtmux;") for entry in tty.written)


def test_paste_kitty_auto(make_tty: Callable[..., FakeTty]) -> None:
    responses = DECRPM_SUPPORTED + read_ok() + read_data("text/plain", b"hello") + read_done()
    tty = make_tty(responses)
    content = clipboard.paste(tty)
    assert content.mime == "text/plain"
    assert content.data == b"hello"


def test_paste_kitty_multiple_mimes(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        DECRPM_SUPPORTED
        + read_ok()
        + read_data("image/png", b"\x89PNG")
        + read_data("text/plain", b"hello")
        + read_done()
    )
    tty = make_tty(responses)
    content = clipboard.paste(tty, mimes=["text/plain", "image/png"])
    assert content.mime == "text/plain"
    assert content.data == b"hello"


def test_paste_kitty_mime_unavailable(make_tty: Callable[..., FakeTty]) -> None:
    responses = DECRPM_SUPPORTED + read_ok() + read_data("text/plain", b"hello") + read_done()
    tty = make_tty(responses)
    with pytest.raises(ClipboardError):
        clipboard.paste(tty, mimes=["image/png"])


def test_paste_mime_unavailable_hint(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        DECRPM_SUPPORTED
        + read_ok()
        + read_done()
        + read_ok()
        + read_data(".", b"image/png\n")
        + read_done()
    )
    tty = make_tty(responses)
    with pytest.raises(ClipboardError, match="image/png"):
        clipboard.paste(tty)


def test_paste_osc52_fallback(make_tty: Callable[..., FakeTty]) -> None:
    responses = b"\x1b]52;c;" + b64(b"hello") + b"\x07"
    tty = make_tty(responses)
    content = clipboard.paste(tty)
    assert content.mime == "text/plain"
    assert content.data == b"hello"


def test_paste_osc52_timeout(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    with pytest.raises(ClipboardTimeoutError):
        clipboard.paste(tty, clipboard.Settings(timeout=0.1))


def test_paste_osc52_timeout_tmux_hint(
    make_tty: Callable[..., FakeTty], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TMUX", "/tmp/sock,1,0")
    tty = make_tty()
    with pytest.raises(ClipboardTimeoutError, match="get-clipboard"):
        clipboard.paste(tty, clipboard.Settings(timeout=0.1))


def test_paste_mime_requires_kitty(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    with pytest.raises(ClipboardError):
        clipboard.paste(tty, mimes=["image/png"])


def test_clear_kitty(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.clear(tty)
    expected = [
        b"\x1b[?5522$p",
        b"\x1b]5522;type=write:id=test" + ST,
        b"\x1b]5522;type=wdata:id=test" + ST,
    ]
    assert tty.written == expected


def test_clear_osc52(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    clipboard.clear(tty)
    assert tty.written == [b"\x1b[?5522$p", b"\x1b]52;c;!\x07"]


def test_clear_osc52_explicit(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    clipboard.clear(tty, settings)
    assert tty.written == [b"\x1b]52;c;!\x07"]


def test_list_mime(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        DECRPM_SUPPORTED + read_ok() + read_data(".", b"text/plain image/png\n") + read_done()
    )
    tty = make_tty(responses)
    assert clipboard.list_mime(tty) == ["text/plain", "image/png"]


def test_list_mime_unsupported(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    with pytest.raises(ClipboardError):
        clipboard.list_mime(tty)


def test_list_mime_osc52_explicit(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + read_ok() + read_data(".", b"text/plain\n") + read_done())
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    with pytest.raises(ClipboardError):
        clipboard.list_mime(tty, settings)


GRAPHICS_SUPPORTED = b"\x1b_Gi=31;OK\x1b\\"


def _image_responses(image: bytes) -> bytes:
    """Responses for a full paste_image round trip (100x100 image)."""
    return (
        DECRPM_SUPPORTED
        + GRAPHICS_SUPPORTED
        + read_ok()
        + read_data(".", b"image/png\n")
        + read_done()
        + read_ok()
        + read_data("image/png", image)
        + read_done()
        + b"\x1b[6;20;10t"
        + b"\x1b[8;24;80t"
        + GRAPHICS_SUPPORTED
    )


def test_paste_image(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(_image_responses(png_bytes(100, 100)))
    clipboard.paste_image(tty)
    assert tty.written[-1] == b"\x1b[5B\r"


def test_paste_image_no_image(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        DECRPM_SUPPORTED
        + GRAPHICS_SUPPORTED
        + read_ok()
        + read_data(".", b"text/plain\n")
        + read_done()
    )
    with pytest.raises(ClipboardError):
        clipboard.paste_image(make_tty(responses))


def test_paste_image_no_graphics_support(make_tty: Callable[..., FakeTty]) -> None:
    with pytest.raises(ClipboardError):
        clipboard.paste_image(make_tty(DECRPM_SUPPORTED + b"\x1b[?62;1;2c"))


def test_paste_image_no_kitty_support(make_tty: Callable[..., FakeTty]) -> None:
    with pytest.raises(ClipboardError):
        clipboard.paste_image(make_tty())


def test_client_copy(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    clipboard.Clipboard(settings, terminal=tty).copy(b"data")
    assert tty.written == [b"\x1b]52;c;" + b64(b"data") + b"\x07"]


def test_client_list_mime(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        DECRPM_SUPPORTED + read_ok() + read_data(".", b"text/plain image/png\n") + read_done()
    )
    tty = make_tty(responses)
    assert clipboard.Clipboard(terminal=tty).list_mime() == ["text/plain", "image/png"]


def test_client_paste(make_tty: Callable[..., FakeTty]) -> None:
    responses = DECRPM_SUPPORTED + read_ok() + read_data("text/plain", b"hello") + read_done()
    content = clipboard.Clipboard(terminal=make_tty(responses)).paste()
    assert content == clipboard.ClipboardContent(mime="text/plain", data=b"hello")


# --- multiple MIME types and aliases ---


def test_copy_aliases(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.copy(tty, b"x", mime="text/plain", aliases=["UTF8_STRING"])
    alias = b"type=walias:mime=" + b64(b"text/plain") + b":id=test;" + b64(b"UTF8_STRING")
    assert any(alias in entry for entry in tty.written)


def test_copy_many_kitty(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + write_done())
    clipboard.copy_many(tty, {"text/html": b"<b>x</b>", "text/plain": b"x"})
    mimes = [b"text/html", b"text/plain"]
    for mime in mimes:
        assert any(b"type=wdata:mime=" + b64(mime) in entry for entry in tty.written)


def test_copy_many_osc52_copies_plain_text(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty()
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    clipboard.copy_many(tty, {"text/html": b"<b>x</b>", "text/plain": b"x"}, settings)
    assert tty.written == [b"\x1b]52;c;" + b64(b"x") + b"\x07"]


def test_copy_many_osc52_without_plain_text(make_tty: Callable[..., FakeTty]) -> None:
    settings = clipboard.Settings(protocol=clipboard.Protocol.OSC52)
    with pytest.raises(ClipboardError, match="require the kitty"):
        clipboard.copy_many(make_tty(), {"text/html": b"<b>x</b>"}, settings)


def test_copy_many_unknown_alias_target(make_tty: Callable[..., FakeTty]) -> None:
    with pytest.raises(ClipboardError, match="alias targets are not copied: image/png"):
        clipboard.copy_many(make_tty(), {"text/plain": b"x"}, aliases={"image/png": ["x"]})


def test_copy_many_empty(make_tty: Callable[..., FakeTty]) -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        clipboard.copy_many(make_tty(), {})


# --- passwords ---


def test_password_is_sent(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + read_ok() + read_data("text/plain", b"x") + read_done())
    settings = clipboard.Settings(name="app", password="secret")
    clipboard.paste(tty, settings)
    assert b":pw=" + b64(b"secret") + b":name=" + b64(b"app") + b";" in tty.written[1]


def test_password_without_name_is_not_sent(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(DECRPM_SUPPORTED + read_ok() + read_data("text/plain", b"x") + read_done())
    clipboard.paste(tty, clipboard.Settings(password="secret"))
    assert b"pw=" not in tty.written[1]


def test_client_generates_password(make_tty: Callable[..., FakeTty]) -> None:
    client = clipboard.Clipboard(clipboard.Settings(name="app"), terminal=make_tty())
    first = client.settings.password
    assert first is not None
    assert len(first) == 36
    other = clipboard.Clipboard(clipboard.Settings(name="app"), terminal=make_tty())
    assert other.settings.password != first


def test_client_keeps_password(make_tty: Callable[..., FakeTty]) -> None:
    settings = clipboard.Settings(name="app", password="secret")
    assert clipboard.Clipboard(settings, terminal=make_tty()).settings == settings


def test_client_without_name_has_no_password(make_tty: Callable[..., FakeTty]) -> None:
    assert clipboard.Clipboard(terminal=make_tty()).settings.password is None


# --- paste events ---


def _paste_event_packets(mimes: bytes) -> bytes:
    pw = b64(b"one-time").decode()
    return read_ok(None, extra=f":pw={pw}") + read_data(".", mimes, None) + read_done(None)


def test_client_paste_events(make_tty: Callable[..., FakeTty]) -> None:
    responses = (
        _paste_event_packets(b"text/html text/plain")
        + read_ok()
        + read_data("text/plain", b"pasted")
        + read_done()
    )
    tty = make_tty(responses)
    client = clipboard.Clipboard(terminal=tty)
    client.enable_paste_events()
    event = client.wait_paste_event(0.1)
    assert event == kitty.PasteEvent(mimes=("text/html", "text/plain"), password="one-time")
    content = client.paste(event=event)
    assert content == clipboard.ClipboardContent(mime="text/plain", data=b"pasted")
    client.disable_paste_events()
    assert tty.written[0] == b"\x1b[?5522h"
    assert b":pw=" + b64(b"one-time") + b":name=" + b64(b"Paste event") in tty.written[1]
    assert tty.written[2] == b"\x1b[?5522l"


def test_paste_event_missing_mime(make_tty: Callable[..., FakeTty]) -> None:
    tty = make_tty(read_ok() + read_done())
    event = kitty.PasteEvent(mimes=("image/png",))
    with pytest.raises(ClipboardError, match="the clipboard contains: image/png"):
        clipboard.paste(tty, event=event)


def test_client_wait_paste_event_timeout(make_tty: Callable[..., FakeTty]) -> None:
    assert clipboard.Clipboard(terminal=make_tty()).wait_paste_event(0.01) is None
