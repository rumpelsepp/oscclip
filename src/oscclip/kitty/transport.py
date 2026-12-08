# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Terminal I/O for the kitty clipboard protocol."""

from __future__ import annotations

import logging
import secrets
import time
from collections.abc import Iterator, Mapping, Sequence

from oscclip.errors import ClipboardTimeoutError
from oscclip.kitty import build, parse
from oscclip.kitty.build import Auth
from oscclip.kitty.parse import Packet, PasteEvent
from oscclip.term import Terminal

logger = logging.getLogger(__name__)


def new_request_id() -> str:
    """Return a random id which the terminal echoes in all responses to a request."""
    return secrets.token_hex(8)


def supports(tty: Terminal, *, timeout: float) -> bool:
    """Query the terminal for kitty clipboard protocol support (mode 5522)."""
    logger.debug("querying terminal for kitty clipboard protocol support")
    tty.write(build.capability_query())
    match = tty.read_until([parse.DECRPM_RE], timeout)
    if match is None:
        logger.debug("terminal did not answer the capability query")
        return False
    supported = parse.parse_decrpm(match)
    logger.debug("kitty clipboard protocol supported: %s", supported)
    return supported


def write(
    tty: Terminal,
    contents: Mapping[str, bytes],
    *,
    aliases: Mapping[str, Sequence[str]] | None = None,
    primary: bool = False,
    auth: Auth | None = None,
    timeout: float,
) -> None:
    """Write data to the system clipboard and wait for the terminal's confirmation.

    contents maps MIME types to their data; an empty mapping clears the
    clipboard.
    """
    request_id = new_request_id()
    sequences = list(
        build.write_sequences(
            contents, aliases=aliases, primary=primary, auth=auth, request_id=request_id
        )
    )
    logger.debug(
        "sending %d OSC 5522 sequences (MIME types: %s)",
        len(sequences),
        ", ".join(contents) or "none",
    )
    for sequence in sequences:
        tty.write(sequence)
    packet = next(_packets(tty, request_id, timeout, "confirm the clipboard write request"))
    logger.debug("received write response")
    parse.check_write_response(packet)


def read(
    tty: Terminal,
    mime_types: Sequence[str],
    *,
    primary: bool = False,
    auth: Auth | None = None,
    timeout: float,
) -> dict[str, bytes]:
    """Read the given MIME types from the system clipboard."""
    logger.debug("reading MIME types from the clipboard: %s", ", ".join(mime_types))
    request_id = new_request_id()
    tty.write(build.read_sequence(mime_types, primary=primary, auth=auth, request_id=request_id))
    return parse.read_packets(
        _packets(tty, request_id, timeout, "respond to the clipboard read request")
    )


def list_mime(
    tty: Terminal, *, primary: bool = False, auth: Auth | None = None, timeout: float
) -> list[str]:
    """List the MIME types available on the system clipboard."""
    logger.debug("listing the MIME types available on the clipboard")
    result = read(tty, [build.LIST_MIME], primary=primary, auth=auth, timeout=timeout)
    return result.get(build.LIST_MIME, b"").decode(errors="replace").split()


def set_paste_events(tty: Terminal, *, enable: bool) -> None:
    """Enable or disable paste events (mode 5522)."""
    logger.debug("%s paste events", "enabling" if enable else "disabling")
    tty.write(build.paste_events_sequence(enable=enable))


def wait_paste_event(tty: Terminal, *, timeout: float) -> PasteEvent | None:
    """Wait for the user to paste; returns None if no paste happens in time."""
    try:
        return parse.collect_paste_event(_packets(tty, None, timeout, "paste"))
    except ClipboardTimeoutError:
        return None


def read_paste_event(
    tty: Terminal, event: PasteEvent, mime_types: Sequence[str], *, timeout: float
) -> dict[str, bytes]:
    """Read data of a paste event, using its one-time password if any."""
    auth = None if event.password is None else Auth(build.PASTE_EVENT_NAME, event.password)
    return read(tty, mime_types, primary=event.primary, auth=auth, timeout=timeout)


def _packets(
    tty: Terminal, request_id: str | None, timeout: float, action: str
) -> Iterator[Packet]:
    """Iterate the packets which belong to a request as they arrive.

    Packets with another id answer other requests and are skipped; with
    request_id None, only packets without an id (paste events) are yielded.
    Raises ClipboardTimeoutError if no matching packet arrives in time.
    """
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        response = None if remaining <= 0 else tty.read_until([parse.PACKET_RE], remaining)
        if response is None:
            raise ClipboardTimeoutError(f"the terminal did not {action}")
        packet = parse.parse_packet(response)
        logger.debug(
            "received packet type=%s status=%s mime=%s id=%s payload=%d bytes",
            packet.type,
            packet.status,
            packet.mime,
            packet.id,
            len(packet.payload),
        )
        if packet.id != (request_id or ""):
            logger.debug("skipping packet which does not belong to the request")
            continue
        deadline = time.monotonic() + timeout
        yield packet
