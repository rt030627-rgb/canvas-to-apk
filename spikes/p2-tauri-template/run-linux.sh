#!/bin/sh
set -eu

APP_ROOT=${0%/*}
if [ "$APP_ROOT" = "$0" ]; then
    APP_ROOT=.
fi
EXECUTABLE="$APP_ROOT/c2a-p2-tauri-spike"

show_missing_message() {
    printf '%s\n' "c2a P2 spike cannot start: libwebkit2gtk-4.1.so.0 (WebKitGTK 4.1) was not detected." >&2
    printf '%s\n' "Install the WebKitGTK 4.1 runtime, then run this launcher again:" >&2
    printf '%s\n' "  Ubuntu/Debian: sudo apt install libwebkit2gtk-4.1-0" >&2
    printf '%s\n' "  Fedora:        sudo dnf install webkit2gtk4.1" >&2
    printf '%s\n' "See the Tauri Linux prerequisites for other distributions." >&2
}

found=0
if command -v ldconfig >/dev/null 2>&1; then
    libraries=$(ldconfig -p 2>/dev/null || true)
    case "$libraries" in
        *libwebkit2gtk-4.1.so.0*) found=1 ;;
    esac
else
    for library in /lib/*/libwebkit2gtk-4.1.so.0 /usr/lib/*/libwebkit2gtk-4.1.so.0 /usr/lib/*/*/libwebkit2gtk-4.1.so.0; do
        if [ -e "$library" ]; then
            found=1
            break
        fi
    done
fi

if [ "$found" -ne 1 ]; then
    show_missing_message
    exit 127
fi

if [ ! -x "$EXECUTABLE" ]; then
    printf 'c2a P2 spike executable is missing or not executable: %s\n' "$EXECUTABLE" >&2
    exit 126
fi
exec "$EXECUTABLE" "$@"
