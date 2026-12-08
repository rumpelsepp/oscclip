# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

"""A fake terminal emulator for end to end tests of the command line tools.

Runs a command with a pseudo terminal as its controlling terminal and plays
the terminal side of OSC 52 and of the kitty clipboard protocol (OSC 5522).
stdin, stdout and stderr of the command are inherited, so nothing is
written to the real terminal.  This module deliberately does not use
oscclip, so that the tests treat the tools as a black box.

The clipboard lives in a state directory, which persists between runs:

  STATE/clipboard/<MIME>, STATE/primary/<MIME>
      clipboard contents; "%" and "/" in MIME types are escaped as %25, %2F
  STATE/passwords
      passwords the user allowed, one per line ("same tty session")
  STATE/log
      one line per request, for assertions
"""

from __future__ import annotations

import argparse
import base64
import binascii
import fcntl
import os
import re
import select
import subprocess
import sys
import termios
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ESC = b"\x1b"
ST = b"\x1b\\"
CHUNK_SIZE = 4096
TMUX_PREFIX = b"\x1bPtmux;"

DECRQM_RE = re.compile(rb"\x1b\[\?(\d+)\$p")
MODE_RE = re.compile(rb"\x1b\[\?(\d+)([hl])")
CSI_RE = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
OSC_RE = re.compile(rb"\x1b\]([^\x07\x1b]*)(?:\x07|\x1b\\)")
APC_RE = re.compile(rb"\x1b_.*?\x1b\\", re.DOTALL)
ID_INVALID_RE = re.compile(r"[^a-zA-Z0-9\-_+.]")


def escape_mime(mime: str) -> str:
    return mime.replace("%", "%25").replace("/", "%2F")


def unescape_mime(name: str) -> str:
    return name.replace("%2F", "/").replace("%25", "%")


def b64(data: bytes) -> bytes:
    return base64.b64encode(data)


def unb64(data: bytes | str) -> bytes:
    return base64.b64decode(data, validate=True)


@dataclass
class Write:
    """A clipboard write transaction (type=write ... type=wdata)."""

    loc: str
    meta: dict[str, str]
    data: dict[str, bytes] = field(default_factory=dict)
    aliases: dict[str, list[str]] = field(default_factory=dict)
    error: str = ""


class FakeTerminal:
    def __init__(self, args: argparse.Namespace, respond: Callable[[bytes], None]) -> None:
        self.protocol: str = args.protocol
        self.deny: set[str] = set(args.deny)
        self.no_primary: bool = args.no_primary
        self.state = Path(args.state)
        self.respond = respond
        self.write: Write | None = None

    # --- state ---

    def log(self, line: str) -> None:
        with (self.state / "log").open("a") as f:
            f.write(line + "\n")

    def location(self, loc: str) -> Path:
        return self.state / ("primary" if loc == "primary" else "clipboard")

    def load(self, loc: str) -> dict[str, bytes]:
        directory = self.location(loc)
        if not directory.is_dir():
            return {}
        return {unescape_mime(p.name): p.read_bytes() for p in sorted(directory.iterdir())}

    def store(self, loc: str, contents: dict[str, bytes]) -> None:
        directory = self.location(loc)
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.iterdir():
            path.unlink()
        for mime, data in contents.items():
            (directory / escape_mime(mime)).write_bytes(data)

    def passwords(self) -> set[str]:
        path = self.state / "passwords"
        return set(path.read_text().split()) if path.exists() else set()

    # --- input parsing ---

    def feed(self, buf: bytes) -> bytes:
        """Handle all complete sequences in buf; return the unprocessed rest."""
        while (start := buf.find(ESC)) != -1:
            buf = buf[start:]
            end = self.handle(buf)
            if end is None:
                return buf
            buf = buf[end:]
        return b""

    def handle(self, buf: bytes) -> int | None:
        """Handle the sequence at the start of buf; None if it is incomplete."""
        if buf.startswith(TMUX_PREFIX):
            return self.handle_tmux(buf)
        for pattern, handler in (
            (DECRQM_RE, self.handle_decrqm),
            (MODE_RE, self.handle_mode),
            (OSC_RE, self.handle_osc),
            (CSI_RE, None),
            (APC_RE, None),
        ):
            if (match := pattern.match(buf)) is not None:
                if handler is not None and self.protocol != "none":
                    handler(match)
                return match.end()
        # Wait for the rest of a CSI, OSC, APC or DCS sequence; skip anything else.
        if len(buf) == 1 or buf[1:2] in (b"[", b"]", b"_", b"P"):
            return None
        return 1

    def handle_tmux(self, buf: bytes) -> int | None:
        """Unwrap a tmux passthrough sequence (ESC bytes are doubled inside)."""
        inner = bytearray()
        i = len(TMUX_PREFIX)
        while i + 1 < len(buf):
            if buf[i : i + 2] == ESC + ESC:
                inner += ESC
                i += 2
            elif buf[i : i + 2] == ST:
                self.log("tmux passthrough")
                self.feed(bytes(inner))
                return i + 2
            else:
                inner.append(buf[i])
                i += 1
        return None

    def handle_decrqm(self, match: re.Match[bytes]) -> None:
        mode = match.group(1)
        self.log(f"decrqm {mode.decode()}")
        status = b"1" if mode == b"5522" and self.protocol == "kitty" else b"0"
        self.respond(b"\x1b[?" + mode + b";" + status + b"$y")

    def handle_mode(self, match: re.Match[bytes]) -> None:
        state = "on" if match.group(2) == b"h" else "off"
        self.log(f"mode {match.group(1).decode()} {state}")

    def handle_osc(self, match: re.Match[bytes]) -> None:
        number, _, rest = match.group(1).partition(b";")
        if number == b"52":
            self.handle_osc52(rest)
        elif number == b"5522" and self.protocol == "kitty":
            self.handle_kitty(rest)

    # --- OSC 52 ---

    def handle_osc52(self, rest: bytes) -> None:
        selection, _, payload = rest.partition(b";")
        loc = "primary" if selection == b"p" else "clipboard"
        if payload == b"?":
            self.log(f"osc52 query {loc}")
            if "read" in self.deny:
                return
            data = self.load(loc).get("text/plain", b"")
            self.respond(b"\x1b]52;" + selection + b";" + b64(data) + b"\x07")
        elif payload == b"!":
            self.log(f"osc52 clear {loc}")
            self.store(loc, {})
        else:
            self.log(f"osc52 write {loc}")
            if "write" not in self.deny:
                self.store(loc, {"text/plain": unb64(payload)})

    # --- OSC 5522 ---

    def handle_kitty(self, rest: bytes) -> None:
        meta_raw, _, payload = rest.partition(b";")
        meta = dict(item.split("=", 1) for item in meta_raw.decode().split(":") if "=" in item)
        handlers = {"write": self.kitty_write, "wdata": self.kitty_wdata}
        handlers |= {"walias": self.kitty_walias, "read": self.kitty_read}
        if (handler := handlers.get(meta.get("type", ""))) is not None:
            handler(meta, payload)

    def kitty_respond(self, meta: dict[str, str], extra: str, payload: bytes = b"") -> None:
        response = f"type={meta['type']}:{extra}"
        if "id" in meta:
            response += ":id=" + ID_INVALID_RE.sub("", meta["id"])
        sequence = b"\x1b]5522;" + response.encode()
        if payload:
            sequence += b";" + payload
        self.respond(sequence + ST)

    def auth(self, meta: dict[str, str]) -> str:
        """Return the password of a request, if it comes with a name."""
        if "pw" not in meta or "name" not in meta:
            return ""
        return unb64(meta["pw"]).decode()

    def kitty_write(self, meta: dict[str, str], _payload: bytes) -> None:
        loc = meta.get("loc", "clipboard")
        self.write = Write(loc=loc, meta=meta)
        auth = " auth" if self.auth(meta) else ""
        self.log(f"kitty write {loc}{auth}")
        if loc == "primary" and self.no_primary:
            self.write.error = "ENOSYS"

    def kitty_wdata(self, meta: dict[str, str], payload: bytes) -> None:
        if (write := self.write) is None:
            return
        if "mime" in meta:
            mime = unb64(meta["mime"]).decode()
            write.data[mime] = write.data.get(mime, b"") + payload
            return
        self.write = None
        try:
            contents = {mime: unb64(data) for mime, data in write.data.items()}
        except binascii.Error:
            contents = {}
            write.error = write.error or "EINVAL"
        if "write" in self.deny:
            write.error = write.error or "EPERM"
        if write.error:
            self.log(f"kitty write error {write.error}")
            self.kitty_respond(write.meta, f"status={write.error}")
            return
        for target, names in write.aliases.items():
            for name in names:
                contents[name] = contents.get(target, b"")
        mimes = ",".join(contents) or "-"
        self.log(f"kitty write done {write.loc} {mimes}")
        self.store(write.loc, contents)
        self.kitty_respond(write.meta, "status=DONE")

    def kitty_walias(self, meta: dict[str, str], payload: bytes) -> None:
        if (write := self.write) is None:
            return
        target = unb64(meta["mime"]).decode()
        write.aliases.setdefault(target, []).extend(unb64(payload).decode().split())

    def kitty_read(self, meta: dict[str, str], payload: bytes) -> None:
        loc = meta.get("loc", "clipboard")
        mimes = unb64(payload).decode().split()
        password = self.auth(meta)
        self.log(f"kitty read {loc} {','.join(mimes)}{' auth' if password else ''}")
        if loc == "primary" and self.no_primary:
            self.kitty_respond(meta, "status=ENOSYS")
            return
        contents = self.load(loc)
        if mimes != ["."] and password not in self.passwords():
            self.log("prompt")
            if "read" in self.deny:
                self.kitty_respond(meta, "status=EPERM")
                return
            if password:
                with (self.state / "passwords").open("a") as f:
                    f.write(password + "\n")
        self.kitty_respond(meta, "status=OK")
        for mime in mimes:
            if mime == ".":
                data = " ".join(contents).encode()
            elif mime in contents:
                data = contents[mime]
            else:
                continue
            mime_meta = "status=DATA:mime=" + b64(mime.encode()).decode()
            for offset in range(0, max(len(data), 1), CHUNK_SIZE):
                self.kitty_respond(meta, mime_meta, b64(data[offset : offset + CHUNK_SIZE]))
        self.kitty_respond(meta, "status=DONE")


def spawn(command: Sequence[str], slave_name: str) -> subprocess.Popen[bytes]:
    """Run command in a new session with the pseudo terminal as controlling terminal."""

    def set_controlling_terminal() -> None:
        fd = os.open(slave_name, os.O_RDWR)
        fcntl.ioctl(fd, termios.TIOCSCTTY, 0)
        os.close(fd)

    # preexec_fn is unsafe with threads; faketerm is single threaded.
    return subprocess.Popen(
        command,
        start_new_session=True,
        preexec_fn=set_controlling_terminal,  # noqa: PLW1509
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--state", required=True, help="state directory")
    parser.add_argument("--protocol", choices=["kitty", "osc52", "none"], default="kitty")
    parser.add_argument("--deny", choices=["read", "write"], action="append", default=[])
    parser.add_argument("--no-primary", action="store_true", help="no primary selection")
    parser.add_argument("command", nargs="+", help="command to run, after --")
    args = parser.parse_args(argv)
    Path(args.state).mkdir(parents=True, exist_ok=True)

    master, slave = os.openpty()

    def respond(data: bytes) -> None:
        os.write(master, data)

    terminal = FakeTerminal(args, respond)
    proc = spawn(args.command, os.ttyname(slave))
    buf = b""
    while True:
        ready, _, _ = select.select([master], [], [], 0.01)
        if ready:
            buf = terminal.feed(buf + os.read(master, 65536))
        elif proc.poll() is not None:
            break
    os.close(slave)
    os.close(master)
    return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode


if __name__ == "__main__":
    sys.exit(main())
