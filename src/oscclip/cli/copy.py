# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""osc-copy: copy data to the system clipboard via terminal escape sequences."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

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
    key_value,
    settings_from_args,
)
from oscclip.clipboard import Clipboard
from oscclip.sniff import sniff_mime

EXAMPLES = """\
examples:
  echo foo | osc-copy                    copy text from stdin
  osc-copy < image.png                   copy an image, the MIME type is detected
  osc-copy -f text/html=page.html -f text/plain=page.txt
                                         copy rich text with a plain text fallback
  osc-copy -a text/plain=UTF8_STRING foo also offer the text as UTF8_STRING
"""


def build_parser() -> argparse.ArgumentParser:
    """Build the osc-copy argument parser."""
    parser = argparse.ArgumentParser(
        prog="osc-copy",
        description="Copy data to the system clipboard via terminal escape sequences.",
        epilog=EXAMPLES + "\n" + EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "text",
        nargs="?",
        help="text to copy; '-' or no argument reads from stdin (default: '-')",
    )
    parser.add_argument("-c", "--clear", action="store_true", help="clear the clipboard and exit")
    parser.add_argument(
        "-p", "--primary", action="store_true", help="use the primary X11 selection"
    )
    parser.add_argument("-t", "--trim", action="store_true", help="trim whitespace of the input")
    parser.add_argument(
        "-m",
        "--mime",
        default="auto",
        help="MIME type of the data; 'auto' detects it (default: %(default)s)",
    )
    parser.add_argument(
        "-f",
        "--file",
        type=key_value,
        action="append",
        default=[],
        metavar="MIME=PATH",
        help="copy the file PATH ('-' for stdin) as MIME type; may be given multiple times "
        "to copy several MIME types at once (kitty protocol)",
    )
    parser.add_argument(
        "-a",
        "--alias",
        type=key_value,
        action="append",
        default=[],
        metavar="MIME=ALIAS",
        help="also offer the data of MIME type as ALIAS; may be given multiple times "
        "(kitty protocol)",
    )
    add_bypass_arg(parser)
    add_protocol_arg(parser)
    add_timeout_arg(parser)
    add_verbose_arg(parser)
    add_version_arg(parser)
    return parser


def read_path(path: str) -> bytes:
    """Read data from a file, or from stdin if path is '-'."""
    if path == "-":
        return sys.stdin.buffer.read()
    try:
        return Path(path).read_bytes()
    except OSError as e:
        die(f"cannot read {path}: {e.strerror}")


def read_contents(args: argparse.Namespace, parser: argparse.ArgumentParser) -> dict[str, bytes]:
    """Read the data to copy, keyed by MIME type."""
    if args.file:
        if args.text is not None:
            parser.error("text cannot be combined with --file")
        if args.mime != "auto":
            parser.error("--mime cannot be combined with --file; use --file MIME=PATH")
        contents = {mime: read_path(path) for mime, path in args.file}
    else:
        data = read_path("-") if args.text in (None, "-") else str(args.text).encode()
        mime = sniff_mime(data) if args.mime == "auto" else args.mime
        contents = {mime: data}
    if args.trim:
        contents = {mime: data.strip() for mime, data in contents.items()}
    return contents


def copy(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """Copy data to the system clipboard."""
    clipboard = Clipboard(settings_from_args(args))
    if args.clear:
        clipboard.clear()
        return 0
    aliases: defaultdict[str, list[str]] = defaultdict(list)
    for mime, alias in args.alias:
        aliases[mime].append(alias)
    clipboard.copy_many(read_contents(args, parser), aliases=aliases or None)
    return 0


@entrypoint
def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for osc-copy."""
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    return copy(args, parser)
