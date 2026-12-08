# oscclip

[![Packaging status](https://repology.org/badge/vertical-allrepos/oscclip.svg)](https://repology.org/project/oscclip/versions)

`oscclip` is a set of utilities which utilize the system clipboard via
terminal escape sequences.  Using these sequences, the system clipboard is
accessible via SSH as well.  Terminal multiplexers, such as `tmux` and
`screen`, are supported.

Two protocols are implemented:

* **OSC 52** — the classic clipboard escape sequence which is supported by
  many terminal emulators.  It is limited to plain text.
* **The kitty clipboard protocol (OSC 5522)** — a modern protocol developed by
  the [kitty](https://sw.kovidgoyal.net/kitty/) terminal emulator.  In addition
  to plain text, it supports arbitrary data types like images, proper error
  reporting and a permission system.

Both tools auto-detect the terminal's capabilities and prefer the kitty
clipboard protocol with fallback to OSC 52.  The behavior can be pinned with
the `--protocol` option.

## Installation

```
$ pipx install oscclip
# or: uv tool install oscclip
```

## Examples

**Setting the clipboard**

```
$ echo "Foo" | osc-copy
```

**Reading the clipboard**

```
$ osc-paste
Foo
```

**Copying arbitrary data types** (kitty protocol).  The MIME type is
detected automatically from the data:

```
$ osc-copy < screenshot.png
$ osc-copy -m image/png < screenshot.png
$ osc-paste -m image/png > screenshot.png
```

**Copying several data types at once** (kitty protocol), e.g. rich text with a
plain text fallback; terminals without the kitty protocol get the plain text:

```
$ osc-copy -f text/html=page.html -f text/plain=page.txt
```

**Offering data under further MIME types** (kitty protocol aliases)

```
$ osc-copy -a text/plain=UTF8_STRING "Foo"
```

**Listing the MIME types available on the clipboard** (kitty protocol)

```
$ osc-paste --list-mime
text/plain
image/png
```

**Displaying an image from the clipboard in the terminal** (kitty graphics protocol)

```
$ osc-paste --image
```

This requires a terminal which implements the kitty graphics protocol, e.g.
kitty, Ghostty, WezTerm or Konsole.

**Clearing the clipboard**

```
$ osc-copy --clear
```

**Bypassing terminal multiplexers** (see the tmux caveat below)

```
$ echo "Foo" | osc-copy --bypass
```

Run `osc-copy --help` / `osc-paste --help` for the full list of options.

## Library

`oscclip` can be used as a library.  `Clipboard` opens the controlling
terminal for each operation:

```python
from oscclip import Clipboard, Protocol, Settings

clipboard = Clipboard(Settings(protocol=Protocol.AUTO, primary=False))
clipboard.copy(b"Foo")
content = clipboard.paste(mimes=["text/plain"])
print(content.mime, content.data)

# several MIME types at once, plus aliases (kitty protocol)
clipboard.copy_many(
    {"text/html": b"<b>Foo</b>", "text/plain": b"Foo"},
    aliases={"text/plain": ["UTF8_STRING"]},
)
```

With `Settings(name="my app")`, `Clipboard` generates a random password and
sends it with every request: the user is asked for permission once, not on
every read (kitty protocol).  Pass `password=` to choose it yourself.

Interactive programs can react to pastes by the user (kitty protocol paste
events).  The terminal announces the available MIME types and a one-time
password instead of sending a bracketed paste:

```python
clipboard.enable_paste_events()
event = clipboard.wait_paste_event(timeout=60)
if event is not None:
    content = clipboard.paste(mimes=["text/html", "text/plain"], event=event)
clipboard.disable_paste_events()
```

Programs with their own input loop use `oscclip.find_paste_event(data)` on
the bytes read from the terminal instead of `wait_paste_event()`.

Pass `terminal=` to use your own terminal: any object implementing
`oscclip.Terminal` (`write()` and `read_until()`), e.g. an already opened
`oscclip.RawTerminal`.  Failures raise subclasses of `oscclip.ClipboardError`.

To only emit the escape sequences without any terminal handling, use
`WriteOnlyTerminal`; it cannot read responses, so the protocol detection is
skipped and OSC 52 is used:

```python
from oscclip import Clipboard, WriteOnlyTerminal

Clipboard(terminal=WriteOnlyTerminal()).copy(b"Foo")  # writes to stdout
```

This works for `copy()` and `clear()`; operations that need a response
from the terminal (`paste()`, `list_mime()`, `paste_image()` and anything
with `Protocol.KITTY`) raise `oscclip.ClipboardError`.

The public API is what `oscclip` exports in `__all__`; the submodules are
internal.  `tests/test_api.py` guards it against incompatible changes.

## Permissions

Terminals which implement the kitty clipboard protocol ask the user for
permission when the clipboard is read.  In kitty, this behavior can be
controlled with the `clipboard_control` option in `kitty.conf`.

To avoid a prompt on every `osc-paste`, set a password for the shell
session.  Once you allowed access, later requests with the same password
are allowed without a prompt:

```
$ export OSCCLIP_PASSWORD=$(uuidgen)
```

## Development

The project is managed with [uv](https://docs.astral.sh/uv/); project tasks
are defined in the [justfile](justfile).

```
$ git clone https://github.com/rumpelsepp/oscclip
$ cd oscclip
$ uv sync
$ just            # lint + typecheck + test + e2e
```

`just e2e` runs end to end tests of `osc-copy` and `osc-paste` with
[bats](https://github.com/bats-core/bats-core).  The tools run in a fake
terminal emulator ([tests/e2e/faketerm.py](tests/e2e/faketerm.py)) on a
pseudo terminal, which implements the terminal side of both protocols;
nothing is written to the real terminal.

Run `just --list` to see all tasks.

Tooling: [ruff](https://docs.astral.sh/ruff/) (lint & format),
[mypy](https://mypy-lang.org/) (`--strict`), [ty](https://docs.astral.sh/ty/)
and [pytest](https://pytest.org).

## Fuzzing

The parsers are covered by property-based tests
([hypothesis](https://hypothesis.readthedocs.io/), in
`tests/test_properties.py`) and by a coverage-guided fuzzer
([atheris](https://github.com/google/atheris), libFuzzer-based, in
`fuzz/fuzz_parsers.py` with seeds in `fuzz/corpus/`):

```
$ just fuzz         # hypothesis with the extended "fuzz" profile
$ just fuzz-native  # atheris for 60s; crashes land in fuzz/crashes/
```

## Tested Terminals

* [alacritty](https://github.com/alacritty/alacritty) (OSC 52)
* [foot](https://codeberg.org/dnkl/foot) (OSC 52)
* [ghostty](https://ghostty.org/) (OSC 52 and kitty clipboard protocol)
* [kitty](https://sw.kovidgoyal.net/kitty/) (OSC 52 and kitty clipboard protocol)
* tmux (OSC 52 mediation)

For a list of terminals that support OSC 52, see
[this table](https://github.com/ojroques/vim-oscyank#terminals-with-osc52-support).

## Caveats

### tmux

tmux mediates clipboard access between panes and the outer terminal.  The
behavior is controlled by two tmux server options:

* `set-clipboard` (default: `external`) — whether tmux sets the system
  clipboard of the outer terminal.  Only with `set -s set-clipboard on`
  does tmux accept OSC 52 clipboard writes from panes, so this is required
  for `osc-copy` to work from inside tmux.
* `get-clipboard` — how tmux answers clipboard queries from
  panes.  With `buffer` (the default), tmux answers with its
  newest paste buffer; `request` and `both` forward the query to the outer
  terminal instead (`tmux set -s get-clipboard both`).

tmux does not implement the kitty clipboard protocol (OSC 5522); `oscclip`
detects this and automatically falls back to OSC 52.

With `--bypass`, all escape sequences are wrapped in tmux' passthrough DCS
sequences and reach the outer terminal unchanged.  This requires the
`allow-passthrough` option (`tmux set -w allow-passthrough on`).
