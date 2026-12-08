# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""osc-paste: read data from the system clipboard via terminal escape sequences."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from oscclip.cli import (
    EPILOG,
    add_bypass_arg,
    add_protocol_arg,
    add_timeout_arg,
    add_verbose_arg,
    add_version_arg,
    configure_logging,
    die,
    entrypoint,
    settings_from_args,
)
from oscclip.clipboard import Clipboard, ClipboardContent


def build_parser() -> argparse.ArgumentParser:
    """Build the osc-paste argument parser."""
    parser = argparse.ArgumentParser(
        prog="osc-paste",
        description="Read data from the system clipboard via terminal escape sequences.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-p", "--primary", action="store_true", help="use the primary X11 selection"
    )
    parser.add_argument("-t", "--trim", action="store_true", help="trim whitespace of the output")
    parser.add_argument(
        "-m",
        "--mime",
        action="append",
        metavar="MIME",
        help="MIME type to read; may be given multiple times, the first available one is "
        "written (default: text/plain)",
    )
    parser.add_argument(
        "--list-mime",
        action="store_true",
        help="list the MIME types available on the clipboard and exit",
    )
    parser.add_argument(
        "--image",
        action="store_true",
        help="paste an image and display it in the terminal",
    )
    add_bypass_arg(parser)
    add_protocol_arg(parser)
    add_timeout_arg(parser)
    add_verbose_arg(parser)
    add_version_arg(parser)
    return parser


def write_output(content: ClipboardContent, *, trim: bool) -> None:
    """Write clipboard data to stdout."""
    data = content.data
    if trim:
        data = data.strip()
    if content.mime == "text/plain" and not trim and not data.endswith(b"\n"):
        data += b"\n"
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def paste(args: argparse.Namespace) -> int:
    """Read data from the system clipboard."""
    clipboard = Clipboard(settings_from_args(args))
    if args.image:
        clipboard.paste_image()
        return 0
    if args.list_mime:
        for mime in clipboard.list_mime():
            print(mime)
        return 0
    content = clipboard.paste(mimes=args.mime or ["text/plain"])

    if not content.data:
        die("the clipboard is empty")
    write_output(content, trim=args.trim)
    return 0


@entrypoint
def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for osc-paste."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    return paste(args)
