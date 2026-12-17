# Canvas to APK (c2a)

Convert standalone HTML apps, project folders, or ZIP archives into Android APKs with a desktop app, local web UI, or command-line tools.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[한국어 안내](README.ko.md)

## Preview

The local web UI shows an approximate Android-sized preview as soon as you load HTML—before starting a build.

![c2a English UI: HTML, folder and ZIP input; app profile and virtual D-pad options; ADB setup with Build & install disabled because tools are unavailable; loaded sample preview](docs/images/c2a-web-ui-en.png)

## Highlights

- **HTML or complete project → APK:** build from one HTML file, a project folder, or a ZIP archive while preserving project-relative assets. Choose the entry HTML when a project contains multiple HTML files.
- **Phone and tablet preview:** review an approximate Android layout in phone and tablet-sized frames while you edit or load HTML.
- **English and Korean UI:** switch languages at any time; your choice is saved for the next session.
- **Signing handled for you:** c2a creates and manages the app's signing keystore automatically.
- **Optional virtual D-pad:** enable an on-screen control overlay for keyboard-only apps; inspection may suggest it, but it is never enabled automatically.
- **Choose your workflow:** use the Windows/Linux desktop app, a browser-based local UI, or the command line.
- **Standalone desktop export:** prepare a separate Windows or Linux app from the Web UI or CLI, with folder/ZIP output for Windows and `tar.gz` for Linux.
- **Profile-based app identity:** explicitly choose a saved profile before rebuilding an existing app; HTML metadata can prefill the app name, and inspect warnings are shown before the build.
- **Send or install on a phone:** after building, create a temporary QR download share or select a USB-connected Android device for ADB build-and-install.
- **Three opt-in shell controls:** advanced options can keep the screen awake, allow media autoplay, or show the virtual D-pad; all are off by default.

## Install and get started

### v0.4.0 preparation (not released)

The source tree includes phone/tablet preview presets, Windows/Linux desktop export, and opt-in `--offline-bundle` support for supported CDN resources. These changes are not published yet; the download links below intentionally point to the latest published release, v0.3.0.

### Desktop app

Download the [v0.3.0 release](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.3.0) and run the installer for your system.

- **Windows:** run the `.exe` installer.
- **Ubuntu/Debian:** install the `.deb` package, for example `sudo apt install ./c2a_0.3.0_amd64.deb`.
- **Other Linux distributions:** make the `.AppImage` executable and launch it:
  ```bash
  chmod +x ./c2a_0.3.0_amd64.AppImage
  ./c2a_0.3.0_amd64.AppImage
  ```

### Python CLI and local web UI

Python 3.11 or newer is required. Download the `c2a-0.3.0` wheel from the [v0.3.0 release](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.3.0), then install it with the web UI extra and prepare the Android build tools and Java 17:

```bash
python -m pip install "./c2a-0.3.0-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

Open the local URL printed by `c2a serve` in your browser. The server listens on this computer only by default. Keep the tokenized URL private and stop the server with `Ctrl+C` when finished.

### Web UI workflow

Load one standalone HTML file, choose a project folder, or upload a ZIP containing the HTML and its local assets. Project-relative paths are retained. If there are several HTML files, select the entry HTML in the UI; a single root `index.html` may be suggested automatically. Review the suggested app name and inspection warnings, then explicitly choose a profile before updating an existing app. In **Advanced options**, you can enable **Virtual D-pad** for keyboard-only apps; inspection may suggest it, but the setting remains opt-in. Build the APK and either download it or choose **Send to phone**. QR delivery requires the phone and computer to share a reachable Wi-Fi network. For USB installation, enable USB debugging, approve the phone prompt, refresh the device list, select the device, and use **Build & install**. The UI also includes approximate phone/tablet preview presets and a separate **Desktop export** workflow for Windows/Linux apps. The **Guide** button summarizes the APK steps. See [known limitations](docs/known-limitations.md) for network, signing-key, ADB, inspect, and desktop-runtime boundaries.

The advanced options **Keep screen on**, **Allow media autoplay**, and **Virtual D-pad** are opt-in. Keeping the screen on can use more battery; autoplay may start media with sound. Inspection can suggest autoplay support or a virtual D-pad, but does not enable either automatically.

### Standalone desktop export

The v0.4.0 source can export a Windows folder/ZIP or Linux `tar.gz` app through the Web UI or `c2a desktop`. The required desktop ID selects the app's WebView storage namespace: different apps using the same ID may share storage such as `localStorage`, so use a distinct ID for each app that needs separate data. `--offline-bundle` is opt-in and fetches supported CDN resources; external images and media are not bundled. `app/icon.png` changes the running window icon, not the embedded icon in the prebuilt Windows `.exe`.

```bash
c2a desktop ./my-project/ --entry pages/main.html --platform linux --format tar.gz --desktop-id my-project --out ./my-project.tar.gz --offline-bundle
```

To build directly from the CLI, pass an HTML file, project folder, or ZIP archive. Use `--entry` to choose a project-relative HTML entry when needed:

```bash
c2a build ./my-app.html --name "My App" --out ./out
c2a build ./my-project/ --entry pages/main.html --name "My App" --out ./out
c2a build ./my-project.zip --entry pages/main.html --name "My App" --out ./out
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
- [Known limitations (English)](docs/known-limitations.md)
- [알려진 한계 (한국어)](docs/known-limitations.ko.md)
- [v0.4.0 release notes draft](docs/release-notes-v0.4.0.md)
- [Desktop build notes](desktop/README.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Android SDK documentation](https://developer.android.com/tools)

## License

The c2a source code is licensed under the [MIT License](LICENSE). Bundled fonts and other third-party assets may have separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
