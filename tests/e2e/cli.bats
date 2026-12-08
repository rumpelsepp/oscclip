#!/usr/bin/env bats
# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

# End to end tests of osc-copy and osc-paste against a fake terminal.

load helpers

# --- general ---

@test "--version and --help" {
    run -0 osc-copy --version
    [[ "$output" == "osc-copy "* ]]
    run -0 osc-paste --version
    [[ "$output" == "osc-paste "* ]]
    run -0 osc-copy --help
    [[ "$output" == *"--file MIME=PATH"* ]]
    [[ "$output" == *"OSCCLIP_PASSWORD"* ]]
    run -0 osc-paste --help
    [[ "$output" == *"OSCCLIP_PASSWORD"* ]]
}

# --- osc-copy ---

@test "copy text from an argument" {
    run -0 faketerm -- osc-copy hello
    [[ "$(get_clip text/plain)" == "hello" ]]
    [[ "$(log_count 'kitty write done clipboard text/plain')" == 1 ]]
}

@test "copy text from stdin" {
    run -0 faketerm -- osc-copy <<<"from stdin"
    [[ "$(get_clip text/plain)" == "from stdin" ]]
}

@test "copy with --trim" {
    run -0 faketerm -- osc-copy --trim "  padded  "
    [[ "$(get_clip text/plain)" == "padded" ]]
}

@test "copy replaces all MIME types on the clipboard" {
    set_clip image/png "old image"
    run -0 faketerm -- osc-copy hello
    [[ "$(clip_mimes)" == "text/plain" ]]
}

@test "copy detects the MIME type of an image" {
    printf '\x89PNG\r\n\x1a\n\0\0\0\rIHDR' >"$BATS_TEST_TMPDIR/image.png"
    run -0 faketerm -- osc-copy <"$BATS_TEST_TMPDIR/image.png"
    [[ "$(clip_mimes)" == "image/png" ]]
    cmp "$BATS_TEST_TMPDIR/image.png" "$(clip_path image/png)"
}

@test "copy with an explicit MIME type" {
    run -0 faketerm -- osc-copy -m text/html "<b>bold</b>"
    [[ "$(get_clip text/html)" == "<b>bold</b>" ]]
}

@test "copy several MIME types with --file" {
    printf '<b>bold</b>' >"$BATS_TEST_TMPDIR/page.html"
    printf 'bold' >"$BATS_TEST_TMPDIR/page.txt"
    run -0 faketerm -- osc-copy \
        -f "text/html=$BATS_TEST_TMPDIR/page.html" \
        -f "text/plain=$BATS_TEST_TMPDIR/page.txt"
    [[ "$(clip_mimes)" == $'text/html\ntext/plain' ]]
    [[ "$(get_clip text/html)" == "<b>bold</b>" ]]
    [[ "$(get_clip text/plain)" == "bold" ]]
}

@test "copy --file reads stdin for -" {
    run -0 faketerm -- osc-copy -f text/plain=- <<<"piped"
    [[ "$(get_clip text/plain)" == "piped" ]]
}

@test "copy with aliases" {
    run -0 faketerm -- osc-copy -a text/plain=UTF8_STRING -a text/plain=STRING hello
    [[ "$(clip_mimes)" == $'STRING\nUTF8_STRING\ntext/plain' ]]
    [[ "$(get_clip UTF8_STRING)" == "hello" ]]
}

@test "copy with an alias for a type which is not copied" {
    run -1 --separate-stderr faketerm -- osc-copy -a image/png=foo hello
    [[ "$stderr" == "error: alias targets are not copied: image/png" ]]
}

@test "copy --file rejects text and --mime" {
    run -2 --separate-stderr faketerm -- osc-copy -f text/plain=- hello
    [[ "$stderr" == *"text cannot be combined with --file"* ]]
    run -2 --separate-stderr faketerm -- osc-copy -f text/plain=- -m text/html
    [[ "$stderr" == *"--mime cannot be combined with --file"* ]]
    run -2 --separate-stderr faketerm -- osc-copy -f text/plain
    [[ "$stderr" == *"expected KEY=VALUE"* ]]
}

@test "copy --file with a missing file" {
    run -1 --separate-stderr faketerm -- osc-copy -f "text/plain=$BATS_TEST_TMPDIR/missing"
    [[ "$stderr" == "error: cannot read $BATS_TEST_TMPDIR/missing: No such file or directory" ]]
    [[ ! -e "$STATE/log" ]]
}

@test "copy to the primary selection" {
    run -0 faketerm -- osc-copy --primary hello
    [[ "$(get_clip text/plain primary)" == "hello" ]]
    [[ "$(clip_mimes)" == "" ]]
}

@test "copy to an unavailable primary selection" {
    run -1 --separate-stderr faketerm --no-primary -- osc-copy --primary hello
    [[ "$stderr" == "error: the requested clipboard type is not available on this system" ]]
}

@test "copy denied by the terminal" {
    run -1 --separate-stderr faketerm --deny write -- osc-copy hello
    [[ "$stderr" == "error: permission to access the clipboard was denied" ]]
}

@test "clear the clipboard" {
    set_clip text/plain "old"
    set_clip image/png "old image"
    run -0 faketerm -- osc-copy --clear
    [[ "$(clip_mimes)" == "" ]]
}

@test "copy falls back to OSC 52" {
    run -0 faketerm --protocol osc52 -- osc-copy hello
    [[ "$(get_clip text/plain)" == "hello" ]]
    [[ "$(log_count 'osc52 write clipboard')" == 1 ]]
}

@test "copy several MIME types via OSC 52 copies the plain text" {
    printf '<b>bold</b>' >"$BATS_TEST_TMPDIR/page.html"
    printf 'bold' >"$BATS_TEST_TMPDIR/page.txt"
    run -0 faketerm --protocol osc52 -- osc-copy \
        -f "text/html=$BATS_TEST_TMPDIR/page.html" \
        -f "text/plain=$BATS_TEST_TMPDIR/page.txt"
    [[ "$(clip_mimes)" == "text/plain" ]]
    [[ "$(get_clip text/plain)" == "bold" ]]
}

@test "copy an image via OSC 52 fails" {
    run -1 --separate-stderr faketerm --protocol osc52 -- osc-copy -m image/png data
    [[ "$stderr" == "error: MIME types other than text/plain require the kitty clipboard protocol" ]]
}

@test "copy with --protocol osc52 on a kitty terminal" {
    run -0 faketerm -- osc-copy --protocol osc52 hello
    [[ "$(log_count 'decrqm 5522')" == 0 ]]
    [[ "$(log_count 'osc52 write clipboard')" == 1 ]]
}

@test "copy with --protocol kitty on an OSC 52 terminal" {
    run -1 --separate-stderr faketerm --protocol osc52 -- osc-copy --protocol kitty hello
    [[ "$stderr" == "error: the terminal does not support the kitty clipboard protocol" ]]
}

@test "clear via OSC 52" {
    set_clip text/plain "old"
    run -0 faketerm --protocol osc52 -- osc-copy --clear
    [[ "$(log_count 'osc52 clear clipboard')" == 1 ]]
    [[ "$(clip_mimes)" == "" ]]
}

@test "copy with --bypass inside tmux" {
    TMUX=/tmp/tmux-fake,1,0 run -0 faketerm -- osc-copy --bypass hello
    [[ "$(get_clip text/plain)" == "hello" ]]
    [[ "$(log_count 'tmux passthrough')" -ge 2 ]]
}

# --- osc-paste ---

@test "paste text" {
    set_clip text/plain "hello"
    run -0 --separate-stderr faketerm -- osc-paste
    [[ "$output" == "hello" ]]
}

@test "paste appends a newline to text only" {
    set_clip text/plain "hello"
    faketerm -- osc-paste >"$BATS_TEST_TMPDIR/out"
    [[ "$(od -An -c "$BATS_TEST_TMPDIR/out" | tr -d ' ')" == 'hello\n' ]]
    faketerm -- osc-paste --trim >"$BATS_TEST_TMPDIR/out"
    [[ "$(od -An -c "$BATS_TEST_TMPDIR/out" | tr -d ' ')" == 'hello' ]]
}

@test "paste binary data" {
    printf '\x89PNG\r\n\x1a\n\0\0\xff' >"$BATS_TEST_TMPDIR/image.png"
    mkdir -p "$STATE/clipboard"
    cp "$BATS_TEST_TMPDIR/image.png" "$(clip_path image/png)"
    faketerm -- osc-paste -m image/png >"$BATS_TEST_TMPDIR/out"
    cmp "$BATS_TEST_TMPDIR/image.png" "$BATS_TEST_TMPDIR/out"
}

@test "paste the first available of several MIME types" {
    set_clip text/plain "plain"
    set_clip text/html "<b>html</b>"
    run -0 --separate-stderr faketerm -- osc-paste -m image/png -m text/html -m text/plain
    [[ "$output" == "<b>html</b>" ]]
}

@test "paste a MIME type which is not available" {
    set_clip text/plain "plain"
    run -1 --separate-stderr faketerm -- osc-paste -m image/png
    [[ "$stderr" == "error: none of the requested MIME types are available on the clipboard; the clipboard contains: text/plain" ]]
}

@test "paste from an empty clipboard" {
    run -1 --separate-stderr faketerm -- osc-paste
    [[ "$stderr" == "error: none of the requested MIME types are available on the clipboard" ]]
}

@test "paste large data in several chunks" {
    head -c 20000 /dev/urandom | base64 -w0 >"$BATS_TEST_TMPDIR/large"
    mkdir -p "$STATE/clipboard"
    cp "$BATS_TEST_TMPDIR/large" "$(clip_path text/plain)"
    faketerm -- osc-paste --trim >"$BATS_TEST_TMPDIR/out"
    cmp "$BATS_TEST_TMPDIR/large" "$BATS_TEST_TMPDIR/out"
}

@test "copy and paste large data" {
    head -c 100000 /dev/urandom >"$BATS_TEST_TMPDIR/large"
    run -0 faketerm -- osc-copy -m application/octet-stream <"$BATS_TEST_TMPDIR/large"
    cmp "$BATS_TEST_TMPDIR/large" "$(clip_path application/octet-stream)"
    faketerm -- osc-paste -m application/octet-stream >"$BATS_TEST_TMPDIR/out"
    cmp "$BATS_TEST_TMPDIR/large" "$BATS_TEST_TMPDIR/out"
}

@test "paste from the primary selection" {
    set_clip text/plain "selected" primary
    set_clip text/plain "clipboard"
    run -0 --separate-stderr faketerm -- osc-paste --primary
    [[ "$output" == "selected" ]]
}

@test "paste from an unavailable primary selection" {
    run -1 --separate-stderr faketerm --no-primary -- osc-paste --primary
    [[ "$stderr" == "error: the requested clipboard type is not available on this system" ]]
}

@test "paste denied by the user" {
    set_clip text/plain "secret"
    run -1 --separate-stderr faketerm --deny read -- osc-paste
    [[ "$stderr" == "error: permission to access the clipboard was denied" ]]
    [[ "$output" == "" ]]
}

@test "paste prompts every time without a password" {
    set_clip text/plain "hello"
    run -0 faketerm -- osc-paste
    run -0 faketerm -- osc-paste
    [[ "$(log_count prompt)" == 2 ]]
}

@test "paste with OSCCLIP_PASSWORD prompts only once" {
    set_clip text/plain "hello"
    export OSCCLIP_PASSWORD=session-password
    run -0 faketerm -- osc-paste
    run -0 faketerm -- osc-paste
    [[ "$(log_count prompt)" == 1 ]]
    [[ "$(log_count 'kitty read clipboard text/plain auth')" == 2 ]]
    [[ "$(cat "$STATE/passwords")" == "session-password" ]]
}

@test "copy sends OSCCLIP_PASSWORD" {
    OSCCLIP_PASSWORD=session-password run -0 faketerm -- osc-copy hello
    [[ "$(log_count 'kitty write clipboard auth')" == 1 ]]
}

@test "list the MIME types" {
    set_clip text/plain "plain"
    set_clip image/png "image"
    run -0 --separate-stderr faketerm -- osc-paste --list-mime
    [[ "$output" == $'image/png\ntext/plain' ]]
    [[ "$(log_count prompt)" == 0 ]]
}

@test "list the MIME types requires the kitty protocol" {
    run -1 --separate-stderr faketerm --protocol osc52 -- osc-paste --list-mime
    [[ "$stderr" == "error: listing MIME types requires the kitty clipboard protocol" ]]
}

@test "paste via OSC 52" {
    set_clip text/plain "hello"
    run -0 --separate-stderr faketerm --protocol osc52 -- osc-paste
    [[ "$output" == "hello" ]]
    [[ "$(log_count 'osc52 query clipboard')" == 1 ]]
}

@test "paste an image via OSC 52 fails" {
    run -1 --separate-stderr faketerm --protocol osc52 -- osc-paste -m image/png
    [[ "$stderr" == "error: MIME types other than text/plain require the kitty clipboard protocol" ]]
}

@test "paste --image requires the kitty protocol" {
    run -1 --separate-stderr faketerm --protocol osc52 -- osc-paste --image
    [[ "$stderr" == "error: pasting images requires the kitty clipboard protocol" ]]
}

@test "paste from a terminal which does not answer" {
    run -1 --separate-stderr faketerm --protocol none -- osc-paste --timeout 0.2
    [[ "$stderr" == "error: the terminal did not respond to the clipboard query" ]]
}

@test "copy to a terminal which does not answer" {
    run -0 faketerm --protocol none -- osc-copy hello
    [[ "$(clip_mimes)" == "" ]]
}
