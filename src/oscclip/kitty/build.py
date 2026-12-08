# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Construction of OSC 5522 sequences."""

from __future__ import annotations

import base64
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from oscclip.sequences import CSI, OSC, ST

#: Data is split into chunks of at most 4096 bytes (before base64 encoding).
CHUNK_SIZE = 4096

#: Special "MIME type" to request the list of available MIME types.
LIST_MIME = "."

#: Human readable name to use with the one-time password of a paste event.
PASTE_EVENT_NAME = "Paste event"

#: The private mode number of the protocol (DECRQM, paste events).
MODE = b"5522"


@dataclass(frozen=True)
class Auth:
    """Password and human readable name which avoid repeated permission prompts.

    A password without a name is ignored by terminals, hence both are required.
    """

    name: str
    password: str


def capability_query() -> bytes:
    """Build a DECRQM query for mode 5522."""
    return CSI + b"?" + MODE + b"$p"


def paste_events_sequence(*, enable: bool) -> bytes:
    """Build the sequence which enables or disables paste events (mode 5522)."""
    return CSI + b"?" + MODE + (b"h" if enable else b"l")


def write_sequences(
    contents: Mapping[str, bytes],
    *,
    aliases: Mapping[str, Sequence[str]] | None = None,
    primary: bool = False,
    auth: Auth | None = None,
    request_id: str | None = None,
) -> Iterator[bytes]:
    """Yield all sequences of a clipboard write request.

    Each MIME type's data is base64 encoded first and then split into chunks
    of at most 4096 bytes; only the concatenation of the chunks needs to be
    valid base64.  Aliases map a MIME type to further MIME types which expose
    the same data.  An empty mapping of contents clears the clipboard.
    """
    yield _packet("write", primary=primary, auth=auth, request_id=request_id)
    for mime, data in contents.items():
        encoded = base64.b64encode(data)
        for offset in range(0, len(encoded), CHUNK_SIZE):
            chunk = encoded[offset : offset + CHUNK_SIZE]
            yield _packet("wdata", mime=mime, request_id=request_id, payload=chunk)
    for target, names in (aliases or {}).items():
        payload = base64.b64encode(" ".join(names).encode())
        yield _packet("walias", mime=target, request_id=request_id, payload=payload)
    yield _packet("wdata", request_id=request_id)


def read_sequence(
    mime_types: Sequence[str],
    *,
    primary: bool = False,
    auth: Auth | None = None,
    request_id: str | None = None,
) -> bytes:
    """Build an OSC 5522 read request."""
    payload = base64.b64encode(" ".join(mime_types).encode())
    return _packet("read", primary=primary, auth=auth, request_id=request_id, payload=payload)


def _packet(
    type_: str,
    *,
    mime: str | None = None,
    primary: bool = False,
    auth: Auth | None = None,
    request_id: str | None = None,
    payload: bytes | None = None,
) -> bytes:
    meta = [b"type=" + type_.encode()]
    if mime is not None:
        meta.append(b"mime=" + _b64(mime))
    if primary:
        meta.append(b"loc=primary")
    if request_id is not None:
        meta.append(b"id=" + request_id.encode())
    if auth is not None:
        meta += [b"pw=" + _b64(auth.password), b"name=" + _b64(auth.name)]
    sequence = OSC + b"5522;" + b":".join(meta)
    if payload is not None:
        sequence += b";" + payload
    return sequence + ST


def _b64(value: str) -> bytes:
    return base64.b64encode(value.encode())
