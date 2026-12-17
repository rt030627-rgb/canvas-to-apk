#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

has_webkit4() {
    if command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -q 'libwebkit2gtk-4\.1\.so\.0'; then
        return 0
    fi
    for candidate in \
        /usr/lib/x86_64-linux-gnu/libwebkit2gtk-4.1.so.0 \
        /usr/lib64/libwebkit2gtk-4.1.so.0 \
        /usr/lib/libwebkit2gtk-4.1.so.0; do
        [ ! -e "$candidate" ] || return 0
    done
    return 1
}

if ! has_webkit4; then
    printf '%s\n' \
        'This c2a desktop app requires libwebkit2gtk-4.1.' \
        'Install it, then run this launcher again:' \
        '  Ubuntu / Debian: sudo apt install libwebkit2gtk-4.1-0' \
        '  Fedora:         sudo dnf install webkit2gtk4.1' \
        'The app supports Ubuntu 22.04+, Debian 12+, and Fedora 37+.' >&2
    exit 127
fi

exec "$SCRIPT_DIR/c2a-desktop" "$@"
