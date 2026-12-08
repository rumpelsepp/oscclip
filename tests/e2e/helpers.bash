# SPDX-FileCopyrightText: Stefan Tatschner
#
# SPDX-License-Identifier: EUPL-1.2

# Helpers for the end to end tests; see faketerm.py for the fake terminal.

bats_require_minimum_version 1.5.0

setup() {
    STATE="$BATS_TEST_TMPDIR/state"
    mkdir -p "$STATE"
    # Keep the environment of the developer out of the tests.
    unset OSCCLIP_PASSWORD TMUX STY
    export TERM=xterm-256color
}

# faketerm [FAKETERM OPTIONS] -- COMMAND...: run a command in the fake terminal.
faketerm() {
    python "$BATS_TEST_DIRNAME/faketerm.py" --state "$STATE" "$@"
}

_escape_mime() {
    local mime="${1//%/%25}"
    printf '%s' "${mime//\//%2F}"
}

# clip_path MIME [LOCATION]: path of the clipboard file of a MIME type.
clip_path() {
    printf '%s/%s/%s' "$STATE" "${2:-clipboard}" "$(_escape_mime "$1")"
}

# set_clip MIME DATA [LOCATION]: put data on the fake clipboard.
set_clip() {
    mkdir -p "$STATE/${3:-clipboard}"
    printf '%s' "$2" >"$(clip_path "$1" "${3:-}")"
}

# get_clip MIME [LOCATION]: print the fake clipboard's data of a MIME type.
get_clip() {
    cat "$(clip_path "$1" "${2:-}")"
}

# clip_mimes [LOCATION]: list the MIME types on the fake clipboard.
clip_mimes() {
    local f
    for f in "$STATE/${1:-clipboard}"/*; do
        [[ -e "$f" ]] || continue
        f="${f##*/}"
        f="${f//%2F//}"
        printf '%s\n' "${f//%25/%}"
    done | sort
}

# log_count LINE: how often a line appears in the fake terminal's log.
log_count() {
    grep -cxF "$1" "$STATE/log" || true
}
