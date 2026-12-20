# Canvas to APK (c2a)

Convert a standalone HTML app, project folder, or ZIP archive into an Android APK. Use the Windows/Linux desktop app, the local web UI, or the CLI.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[한국어 안내](README.ko.md)

## Preview

The local web UI shows an approximate Android-sized preview as soon as you load HTML—before starting a build.

![c2a English UI: HTML, folder and ZIP input; app profile and virtual D-pad options; ADB setup with Build & install disabled because tools are unavailable; loaded sample preview](docs/images/c2a-web-ui-en.png)

## Highlights

- **HTML to Android APK:** Build from one HTML file, a project folder, or a ZIP archive while preserving project-relative assets. Choose `--entry` when a project has multiple HTML files.
- **Offline CDN, Google Fonts, and ESM bundling:** Opt in with `--offline-bundle`. Supported CDN resources, Google Fonts CSS/`.woff2`, and supported static ESM graphs are saved as local assets. Module-relative paths use the final response URL after redirects; cycles and graph limits are reported. Set `--font-failure-policy strict` to stop if fonts cannot be bundled, or `--font-failure-policy warn-fallback` to continue with a warning and system-font fallback. Computed imports and unsupported or unsafe references fail closed.
- **Clear offline-bundle errors:** E0201 build logs show leading unresolved URLs and reasons, plus exceeded limits.
- **Desktop widgets:** Desktop exports support the `transparent`, `always_on_top`, and `frameless` window settings via `--transparent`, `--always-on-top`, and `--frameless`.
- **Phone/tablet preview and localized UI:** Preview approximate layouts and switch between English and Korean.
- **Profiles and signing:** Select an app profile before updating an existing app; c2a manages the local signing key for it.
- **Optional phone delivery and controls:** Build-and-install over USB with ADB, or create a temporary QR download share. Keep-screen-on, media autoplay, and the virtual D-pad are opt-in.

## Install and get started

All downloads below are from the official [v0.5.0 release](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.5.0). The release also includes the CLI wheel and `SHA256SUMS`.

### Desktop app

Download the installer for your system, install it, then launch **c2a** from the Start menu or your applications menu:

- **Windows x64:** [c2a_0.5.0_x64-setup.exe](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_x64-setup.exe)
- **Ubuntu/Debian:** [c2a_0.5.0_amd64.deb](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_amd64.deb) — install with `sudo apt install ./c2a_0.5.0_amd64.deb`.
- **Other compatible Linux:** [c2a_0.5.0_amd64.AppImage](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_amd64.AppImage) — run `chmod +x ./c2a_0.5.0_amd64.AppImage` and then `./c2a_0.5.0_amd64.AppImage`.

Open an HTML file, project folder, or ZIP, review the suggested app name and entry file, then choose **Build APK**. The app also offers a phone/tablet preview and a separate desktop-export workflow.

### CLI and local web UI

Python 3.11 or newer is required. Download [`c2a-0.5.0-py3-none-any.whl`](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a-0.5.0-py3-none-any.whl) from the release and install it with the web UI extra:

```bash
python -m pip install "./c2a-0.5.0-py3-none-any.whl[web]"
```

Prepare Android Build Tools 36.0.0 and Java 17, then build an APK:

```bash
c2a setup
c2a build ./my-app.html --name "My App" --out ./out
```

To launch the local web UI, run `c2a serve` and open the local URL it prints. By default, the server is reachable only from this computer; keep the tokenized URL private and stop the server with `Ctrl+C`.

### Offline resources and desktop export

For a project that needs supported CDN or Google Fonts assets offline, use `--offline-bundle`. Choose the font failure policy explicitly when you need fallback behavior:

```bash
c2a build ./my-project/ --entry pages/main.html --name "My App" --out ./out --offline-bundle --font-failure-policy warn-fallback
```

For a Windows widget export, add the desktop-only window options to `c2a desktop`:

```bash
c2a desktop ./my-project/ --platform windows --format zip --desktop-id my-project --out ./my-project.zip --transparent --always-on-top --frameless
```

Use a distinct `--desktop-id` for each app that needs separate WebView storage such as `localStorage`.

## Supported platforms and known limitations

- Android APKs target **minSdk 24**. Inputs may be a single HTML file, project folder, or ZIP; project-relative assets are preserved.
- Desktop exports target x86-64 Windows 10 1709+ with WebView2 and Windows 11, plus Ubuntu 22.04+, Debian 12+, or Fedora 37+ Linux with `libwebkit2gtk-4.1`.
- `--offline-bundle` is opt-in and fetches supported allowlisted resources only. External images and media remain remote. Computed/non-literal imports, unresolved specifiers, and security-policy violations are rejected rather than silently skipped.
- Signing keys are local to the computer; a build made with a different key cannot update an app signed with the original key. Android WebView `localStorage` behavior after uninstall/reinstall has not been verified. Avoid reusing a desktop ID when apps need separate storage.
- Product-template Windows installation/launch, SmartScreen/SAC, WebView2 physical checks, and Linux distribution launch checks remain pending. CI results are automated checks, not owner-PC physical testing; see the [v0.5.0 release notes](docs/release-notes-v0.5.0.md) for the current verification record.

For the full compatibility details, see [known limitations](docs/known-limitations.md).

Only package HTML you trust: HTML apps can execute external scripts, and client-side API keys can be extracted from the app or source.

## Build from source

Development requires Python 3.11 or newer. Desktop builds also require Node.js 20 or newer and stable Rust; Linux builds need the Tauri/WebKitGTK development packages listed in [desktop/README.md](desktop/README.md).

```bash
python -m pip install -e ".[dev,web]"
PYTHONPATH=cli:. pytest -q
ruff check .
python tools/verify_template.py
```

Build the desktop installer on its target operating system:

```powershell
# Windows PowerShell: NSIS installer
powershell -ExecutionPolicy Bypass -File desktop/scripts/build-windows.ps1
```

```bash
# Linux: .deb and .AppImage packages
./desktop/scripts/build-linux.sh
```

Build artifacts are written under `desktop/src-tauri/target/release/bundle/`.

## Documentation

- [Korean README](README.ko.md)
- [v0.5.0 release notes](docs/release-notes-v0.5.0.md)
- [Desktop build notes](desktop/README.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Android SDK documentation](https://developer.android.com/tools)

## License

The c2a source code is licensed under the [MIT License](LICENSE). Bundled fonts and other third-party assets may have separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
