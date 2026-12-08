# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""Utilities to access the system clipboard via terminal escape sequences.

The public API consists of the names exported in __all__; everything else,
including the submodules, is internal and may change without notice.
"""

import logging

from oscclip.clipboard import (
    Clipboard,
    ClipboardContent,
    Protocol,
    Settings,
    clear,
    copy,
    copy_many,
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
from oscclip.kitty import PasteEvent, find_paste_event
from oscclip.term import RawTerminal, Terminal, WriteOnlyTerminal

logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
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
