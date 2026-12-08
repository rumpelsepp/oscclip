# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""High level clipboard operations with automatic protocol selection."""

from __future__ import annotations

import contextlib
import enum
import logging
import re
import uuid
from collections.abc import Generator, Mapping, Sequence
from dataclasses import dataclass, replace

from oscclip import graphics, kitty, osc52
from oscclip.errors import ClipboardError, ClipboardTimeoutError
from oscclip.kitty import Auth, PasteEvent
from oscclip.mux import in_tmux, wrap_passthrough
from oscclip.sniff import sniff_mime
from oscclip.term import RawTerminal, Terminal, WriteOnlyTerminal

logger = logging.getLogger(__name__)

#: Timeout in seconds for terminal capability queries.
DETECT_TIMEOUT = 0.5

#: Default timeout in seconds for protocol round trips.
DEFAULT_TIMEOUT = 10.0


class Protocol(enum.StrEnum):
    """The clipboard escape sequence protocol to use."""

    AUTO = "auto"
    KITTY = "kitty"
    OSC52 = "osc52"


@dataclass(frozen=True)
class Settings:
    """Settings shared by all clipboard operations.

    name and password identify the program to terminals implementing the
    kitty clipboard protocol: once the user allowed access, later requests
    with the same password are allowed without a permission prompt.  Both
    are needed; a password without a name is ignored by terminals.
    """

    primary: bool = False
    bypass: bool = False
    protocol: Protocol = Protocol.AUTO
    timeout: float = DEFAULT_TIMEOUT
    name: str | None = None
    password: str | None = None


DEFAULT_SETTINGS = Settings()


@dataclass(frozen=True)
class ClipboardContent:
    """Data read from the clipboard together with its MIME type."""

    mime: str
    data: bytes


class _Passthrough:
    """Terminal adapter which wraps writes in multiplexer passthrough sequences."""

    def __init__(self, terminal: Terminal) -> None:
        self._terminal = terminal

    def write(self, data: bytes) -> None:
        self._terminal.write(wrap_passthrough(data))

    def read_until(
        self, patterns: Sequence[re.Pattern[bytes]], timeout: float
    ) -> re.Match[bytes] | None:
        return self._terminal.read_until(patterns, timeout)


def _select(term: Terminal, settings: Settings) -> Terminal:
    return _Passthrough(term) if settings.bypass else term


def _auth(settings: Settings) -> Auth | None:
    if settings.name is None or settings.password is None:
        return None
    return Auth(name=settings.name, password=settings.password)


def _use_kitty(term: Terminal, tty: Terminal, settings: Settings) -> bool:
    if settings.protocol is Protocol.OSC52:
        return False
    # A write-only terminal cannot answer the detection query.
    if settings.protocol is Protocol.AUTO and isinstance(term, WriteOnlyTerminal):
        return False
    supported = kitty.supports(tty, timeout=DETECT_TIMEOUT)
    if not supported and settings.protocol is Protocol.KITTY:
        raise ClipboardError("the terminal does not support the kitty clipboard protocol")
    return supported


def _require_plain_text(mimes: Sequence[str]) -> None:
    if any(mime != "text/plain" for mime in mimes):
        raise ClipboardError(
            "MIME types other than text/plain require the kitty clipboard protocol"
        )


def _get_clipboard_hint() -> str:
    """Hint for tmux's get-clipboard option."""
    return " (hint: enable tmux's `get-clipboard` option, e.g. `tmux set -s get-clipboard both`)"


def copy(
    term: Terminal,
    data: bytes,
    settings: Settings = DEFAULT_SETTINGS,
    *,
    mime: str = "auto",
    aliases: Sequence[str] = (),
) -> None:
    """Copy data to the system clipboard.

    With the special MIME type "auto", the type is sniffed from the data.
    aliases are further MIME types which expose the same data (kitty
    protocol only).
    """
    if mime == "auto":
        mime = sniff_mime(data)
        logger.debug("sniffed MIME type: %s", mime)
    copy_many(term, {mime: data}, settings, aliases={mime: aliases} if aliases else None)


def copy_many(
    term: Terminal,
    contents: Mapping[str, bytes],
    settings: Settings = DEFAULT_SETTINGS,
    *,
    aliases: Mapping[str, Sequence[str]] | None = None,
) -> None:
    """Copy data in several MIME types at once, e.g. rich text and plain text.

    contents maps MIME types to their data; aliases map a MIME type of
    contents to further MIME types which expose the same data.  OSC 52 only
    supports plain text: without the kitty protocol, only the text/plain
    data is copied.
    """
    if not contents:
        raise ValueError("contents must not be empty")
    if unknown := set(aliases or {}) - set(contents):
        raise ClipboardError(f"alias targets are not copied: {', '.join(sorted(unknown))}")
    tty = _select(term, settings)
    if _use_kitty(term, tty, settings):
        kitty.write(
            tty,
            contents,
            aliases=aliases,
            primary=settings.primary,
            auth=_auth(settings),
            timeout=settings.timeout,
        )
        return
    if "text/plain" not in contents:
        raise ClipboardError(
            "MIME types other than text/plain require the kitty clipboard protocol"
        )
    if dropped := sorted(set(contents) - {"text/plain"}):
        logger.debug("OSC 52 only supports text/plain; not copying %s", ", ".join(dropped))
    osc52.copy(tty, contents["text/plain"], primary=settings.primary)


def paste(
    term: Terminal,
    settings: Settings = DEFAULT_SETTINGS,
    *,
    mimes: Sequence[str] = ("text/plain",),
    event: PasteEvent | None = None,
) -> ClipboardContent:
    """Read data from the system clipboard.

    The first of the given MIME types which is available is returned.  With
    a paste event, the data of that paste is read using its one-time password.
    """
    tty = _select(term, settings)
    if event is not None:
        data = kitty.read_paste_event(tty, event, mimes, timeout=settings.timeout)
        return _first_available(data, mimes, event.mimes)
    if _use_kitty(term, tty, settings):
        auth = _auth(settings)
        data = kitty.read(tty, mimes, primary=settings.primary, auth=auth, timeout=settings.timeout)
        if any(mime in data for mime in mimes):
            return _first_available(data, mimes, [])
        available = kitty.list_mime(
            tty, primary=settings.primary, auth=auth, timeout=settings.timeout
        )
        return _first_available(data, mimes, available)
    _require_plain_text(mimes)
    try:
        response = osc52.query(tty, primary=settings.primary, timeout=settings.timeout)
    except ClipboardTimeoutError as e:
        if in_tmux():
            raise ClipboardTimeoutError(f"{e}{_get_clipboard_hint()}") from e
        raise
    return ClipboardContent(mime="text/plain", data=response.data)


def _first_available(
    data: Mapping[str, bytes], mimes: Sequence[str], available: Sequence[str]
) -> ClipboardContent:
    for mime in mimes:
        if mime in data:
            return ClipboardContent(mime=mime, data=data[mime])
    message = "none of the requested MIME types are available on the clipboard"
    if available:
        message += f"; the clipboard contains: {', '.join(available)}"
    raise ClipboardError(message)


def paste_image(term: Terminal, settings: Settings = DEFAULT_SETTINGS) -> None:
    """Paste an image from the clipboard and display it in the terminal."""
    tty = _select(term, settings)
    if not kitty.supports(tty, timeout=DETECT_TIMEOUT):
        raise ClipboardError("pasting images requires the kitty clipboard protocol")
    if not graphics.supports(tty, timeout=DETECT_TIMEOUT):
        raise ClipboardError("displaying images requires the kitty graphics protocol")
    auth = _auth(settings)
    available = kitty.list_mime(tty, primary=settings.primary, auth=auth, timeout=settings.timeout)
    mime = next((entry for entry in available if entry.startswith("image/")), None)
    if mime is None:
        raise ClipboardError("no image available on the clipboard")
    data = kitty.read(tty, [mime], primary=settings.primary, auth=auth, timeout=settings.timeout)
    image = data.get(mime, b"")
    if not image:
        raise ClipboardError("no image available on the clipboard")
    graphics.display(tty, image, mime=mime, timeout=settings.timeout)


def clear(term: Terminal, settings: Settings = DEFAULT_SETTINGS) -> None:
    """Clear the system clipboard."""
    tty = _select(term, settings)
    if _use_kitty(term, tty, settings):
        # The kitty protocol has no dedicated clear operation; writing no
        # data clears the clipboard.
        kitty.write(
            tty, {}, primary=settings.primary, auth=_auth(settings), timeout=settings.timeout
        )
    else:
        osc52.clear(tty, primary=settings.primary)


def list_mime(term: Terminal, settings: Settings = DEFAULT_SETTINGS) -> list[str]:
    """List the MIME types available on the system clipboard."""
    tty = _select(term, settings)
    if settings.protocol is Protocol.OSC52 or not kitty.supports(tty, timeout=DETECT_TIMEOUT):
        raise ClipboardError("listing MIME types requires the kitty clipboard protocol")
    return kitty.list_mime(
        tty, primary=settings.primary, auth=_auth(settings), timeout=settings.timeout
    )


class Clipboard:
    """Clipboard access via terminal escape sequences.

    Each operation opens the controlling terminal in raw mode for its
    duration, unless a terminal is passed explicitly.  If settings carry a
    name but no password, a random password is generated for this instance,
    so the user is asked for permission only once.
    """

    def __init__(
        self, settings: Settings = DEFAULT_SETTINGS, *, terminal: Terminal | None = None
    ) -> None:
        if settings.name is not None and settings.password is None:
            settings = replace(settings, password=str(uuid.uuid4()))
        self.settings = settings
        self._terminal = terminal

    @contextlib.contextmanager
    def _open(self) -> Generator[Terminal]:
        if self._terminal is not None:
            yield self._terminal
            return
        with RawTerminal() as term:
            yield term

    def copy(self, data: bytes, *, mime: str = "auto", aliases: Sequence[str] = ()) -> None:
        """Copy data to the system clipboard; see copy()."""
        with self._open() as term:
            copy(term, data, self.settings, mime=mime, aliases=aliases)

    def copy_many(
        self,
        contents: Mapping[str, bytes],
        *,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> None:
        """Copy data in several MIME types at once; see copy_many()."""
        with self._open() as term:
            copy_many(term, contents, self.settings, aliases=aliases)

    def paste(
        self, *, mimes: Sequence[str] = ("text/plain",), event: PasteEvent | None = None
    ) -> ClipboardContent:
        """Read data from the system clipboard; see paste()."""
        with self._open() as term:
            return paste(term, self.settings, mimes=mimes, event=event)

    def paste_image(self) -> None:
        """Paste an image and display it in the terminal; see paste_image()."""
        with self._open() as term:
            paste_image(term, self.settings)

    def clear(self) -> None:
        """Clear the system clipboard."""
        with self._open() as term:
            clear(term, self.settings)

    def list_mime(self) -> list[str]:
        """List the MIME types available on the system clipboard."""
        with self._open() as term:
            return list_mime(term, self.settings)

    def enable_paste_events(self) -> None:
        """Ask the terminal to announce pastes by the user (kitty protocol).

        While enabled, the terminal sends paste events instead of bracketed
        pastes; see wait_paste_event() and find_paste_event().
        """
        with self._open() as term:
            kitty.set_paste_events(_select(term, self.settings), enable=True)

    def disable_paste_events(self) -> None:
        """Stop the terminal from announcing pastes."""
        with self._open() as term:
            kitty.set_paste_events(_select(term, self.settings), enable=False)

    def wait_paste_event(self, timeout: float) -> PasteEvent | None:
        """Wait for the user to paste; None if no paste happens within timeout.

        Pass the event to paste() to read the pasted data.
        """
        with self._open() as term:
            return kitty.wait_paste_event(_select(term, self.settings), timeout=timeout)
