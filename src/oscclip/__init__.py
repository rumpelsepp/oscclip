# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Utilities to access the system clipboard via terminal escape sequences."""

import logging

from oscclip.clipboard import (
    Clipboard,
    ClipboardContent,
    Protocol,
    Settings,
    clear,
    copy,
    list_mime,
    paste,
    paste_image,
)
from oscclip.errors import (
    ClipboardDeniedError,
    ClipboardError,
    ClipboardProtocolError,
    ClipboardTimeoutError,
)
from oscclip.term import RawTerminal, Terminal

logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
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
