# Canvas to APK (c2a)

Convert a standalone HTML app into an Android APK with a desktop app, local web UI, or command-line tools.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[한국어 안내](README.ko.md)

## Preview

The local web UI shows an approximate Android-sized preview as soon as you load HTML—before starting a build.

![c2a English UI with a loaded HTML app and live preview](docs/images/c2a-web-ui-en.png)

## Highlights

- **One-click HTML → APK:** select a standalone HTML file, set the app name and options, then build a signed APK.
- **Live preview before building:** review the app in a device-sized frame while you edit or load HTML.
- **English and Korean UI:** switch languages at any time; your choice is saved for the next session.
- **Signing handled for you:** c2a creates and manages the app's signing keystore automatically.
- **Choose your workflow:** use the Windows/Linux desktop app, a browser-based local UI, or the command line.

## Install and get started

### Desktop app

Download the [v0.1.6 release](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.1.6) and run the installer for your system.

- **Windows:** run the `.exe` installer.
- **Ubuntu/Debian:** install the `.deb` package, for example `sudo apt install ./c2a_0.1.6_amd64.deb`.
- **Other Linux distributions:** make the `.AppImage` executable and launch it:
  ```bash
  chmod +x ./c2a_0.1.6_amd64.AppImage
  ./c2a_0.1.6_amd64.AppImage
  ```

### Python CLI and local web UI

Python 3.11 or newer is required. Download the `c2a-0.1.6` wheel from the [v0.1.6 release](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.1.6), then install it with the web UI extra and prepare the Android build tools and Java 17:

```bash
python -m pip install "./c2a-0.1.6-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

Open the local URL printed by `c2a serve` in your browser. The server listens on this computer only by default. Keep the tokenized URL private and stop the server with `Ctrl+C` when finished.

To build directly from the CLI instead of using the web UI:

```bash
c2a build ./my-app.html --name "My App" --out ./out
```

`c2a setup` installs Android Build Tools 36.0.0 and Temurin JRE 17 from their official distribution sources. If you already use Android Studio, install the required tools with its SDK Manager; see the [Android SDK documentation](https://developer.android.com/tools). Only package HTML you trust: HTML apps may load and execute external scripts and other remote resources.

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
- [Desktop build notes](desktop/README.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Android SDK documentation](https://developer.android.com/tools)

## License

The c2a source code is licensed under the [MIT License](LICENSE). Bundled fonts and other third-party assets may have separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
