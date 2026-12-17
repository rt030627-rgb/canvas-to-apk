# c2a Desktop Tauri v2 host template

This directory is an independent product host crate. At runtime it reads `app/` beside the executable. Only `app/www/` is served through the `c2a-desktop` custom URI protocol; `app/icon.png` is exposed only at `/__icon.png`. `file://` is never used.

The manifest `app/desktop.json` must have an ID of 1–64 lowercase ASCII letters, digits, `.`, `_`, or `-`, beginning with a letter or digit. `..`, slash, backslash, colon, and Windows device names are rejected before Tauri starts. The validated ID is the only app-specific path component and is used at the OS-local app-data location `apps/<id>` for WebView storage; it is separate from executable-adjacent content.

On Windows WebView2 presents `http://c2a-desktop.localhost`; on Linux the page origin is `c2a-desktop://localhost`. URL decoding, double-encoding, platform separators, traversal, directory listing, and symlink escapes are rejected. Startup and Tauri runtime errors are shown in a native dialog when possible and always written to stderr.

## Linux prerequisite

The launcher checks for `libwebkit2gtk-4.1.so.0` before starting the binary and prints distribution-specific install guidance when unavailable. Ubuntu/Debian: `sudo apt install libwebkit2gtk-4.1-0`; Fedora: `sudo dnf install webkit2gtk4.1`.

## Checks

```sh
cargo fmt --check
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
```

## Icons

`icons/icon.ico` is the fixed Windows executable resource icon embedded when the product host is built. It is part of the immutable template binary and is not patched during export. `app/icon.png` is read at runtime and changes only the app window icon; it does not change the Windows `.exe` file icon.
