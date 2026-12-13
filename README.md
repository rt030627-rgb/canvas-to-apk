# Canvas to APK (c2a)

Convert a standalone HTML app into an Android APK with a desktop app, local web UI, or command-line tools.

## Features

- Build Android APKs from single-file HTML apps, including Canvas exports and web artifacts.
- Inspect HTML inputs and review build reports before or after creating an APK.
- Configure app names, package IDs, icons, orientation, display behavior, and other build options.
- Use the graphical desktop app, a browser-based UI served locally, or the Python CLI.

## Get started

### Desktop app

Download the latest installer from [GitHub Releases](https://github.com/rt030627-rgb/canvas-to-apk/releases).

- **Windows:** run the `.exe` installer.
- **Ubuntu/Debian:** install the `.deb` package, for example `sudo apt install ./c2a_0.1.3_amd64.deb`.
- **Other Linux distributions:** make the `.AppImage` executable and launch it:

  ```bash
  chmod +x ./c2a_0.1.3_amd64.AppImage
  ./c2a_0.1.3_amd64.AppImage
  ```

### Python CLI and local web UI

Python 3.11 or newer is required. Install the published wheel with the web extra, then prepare the Android build tools and Java 17:

```bash
python -m pip install "./c2a-0.1.3-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

Open the local URL printed by `c2a serve` in your browser. The server listens on this computer only by default; keep the tokenized URL private and stop the server with `Ctrl+C` when finished.

To build directly from the CLI instead of using the web UI:

```bash
c2a build ./my-app.html --name "My App" --out ./out
```

`c2a setup` downloads Android Build Tools 36.0.0 and Temurin JRE 17 from their official distribution sources. If you already use Android Studio, you can install the required tools with its SDK Manager; see the [Android SDK documentation](https://developer.android.com/tools).

Only package HTML you trust. HTML apps may load and execute external scripts and other remote resources.

## Build from source

The Python project requires Python 3.11 or newer. Development and web UI dependencies are installed with:

```bash
python -m pip install -e ".[dev,web]"
python -m pytest
ruff check .
python tools/verify_template.py
```

To run the web UI from a source checkout, use `c2a setup`, `c2a doctor`, and `c2a serve` as shown above.

### Build the desktop app

Desktop builds require Python 3.11+, Node.js 20+, and stable Rust. Linux builds also need the Tauri/WebKitGTK development packages listed in [desktop/README.md](desktop/README.md).

Build the installer on the target operating system:

```powershell
# Windows PowerShell: NSIS .exe installer
powershell -ExecutionPolicy Bypass -File desktop/scripts/build-windows.ps1
```

```bash
# Linux: .deb and .AppImage packages
./desktop/scripts/build-linux.sh
```

Build artifacts are written under `desktop/src-tauri/target/release/bundle/`.

## Documentation

- [한국어 문서 (Korean)](README.ko.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Desktop build notes](desktop/README.md)

## License

The c2a source code is licensed under the [MIT License](LICENSE). Bundled fonts and other third-party assets may have separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
