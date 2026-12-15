# Third-party notices

The c2a application source and the original installation-guide SVG illustrations in `cli/c2a/web/static/guide/` are licensed under the MIT License in [`LICENSE`](LICENSE). The illustrations are project-created diagrams, not third-party screenshots. The third-party assets and toolchains below remain under their own terms and are not relicensed by the project MIT license.

## Bundled fonts

The font binaries and their complete license texts are packaged in `cli/c2a/icon/fonts/`.

| Asset | Copyright / license | Source and bundled license |
| --- | --- | --- |
| `NotoColorEmoji.ttf` | Copyright 2013 Google LLC; SIL Open Font License 1.1 (OFL) | [Noto Emoji project](https://github.com/googlefonts/noto-emoji); [`LICENSE-NotoColorEmoji.txt`](cli/c2a/icon/fonts/LICENSE-NotoColorEmoji.txt) |
| `NotoSansKR-Bold.ttf` | Copyright 2014–2021 Adobe (Reserved Font Name `Source`); SIL Open Font License 1.1 (OFL) | [Google Fonts: Noto Sans KR](https://github.com/google/fonts/tree/main/ofl/notosanskr); [`LICENSE-NotoSansKR.txt`](cli/c2a/icon/fonts/LICENSE-NotoSansKR.txt) |
| `DejaVuSans-Bold.ttf` | Bitstream Vera copyright and trademark notices; DejaVu changes are public domain; Bitstream Vera license | [DejaVu Fonts](https://dejavu-fonts.github.io/); [`LICENSE-DejaVu.txt`](cli/c2a/icon/fonts/LICENSE-DejaVu.txt) |

Keep the accompanying license files with redistributed font binaries. Font licenses are distinct from the c2a source-code license.

## Bundled Android and Kotlin dependencies

The canonical Android template is built from the versions pinned in [`shell/gradle/libs.versions.toml`](shell/gradle/libs.versions.toml), with Gradle 9.6, AGP 9.5.0, compile/target SDK 36, and min SDK 24. AndroidX and Material components are Apache License 2.0 software; their notices and license text are distributed by the corresponding AndroidX/Google Maven artifacts. The direct runtime artifacts are:

| Component | Version | License / source |
| --- | --- | --- |
| `androidx.core:core-ktx` | 1.17.0 | Apache License 2.0; [AndroidX](https://androidx.dev/) |
| `androidx.activity:activity-ktx` | 1.11.0 | Apache License 2.0; [AndroidX](https://androidx.dev/) |
| `androidx.webkit:webkit` | 1.18.0 | Apache License 2.0; [AndroidX](https://androidx.dev/) |
| `androidx.core:core-splashscreen` | 1.2.0 | Apache License 2.0; [AndroidX](https://androidx.dev/) |
| `androidx.browser:browser` | 1.9.0 | Apache License 2.0; [AndroidX](https://androidx.dev/) |
| `com.google.android.material:material` | 1.13.0 | Apache License 2.0; [Material Components for Android](https://github.com/material-components/material-components-android) |
| `junit:junit` (test only) | 4.13.2 | Eclipse Public License 1.0; [JUnit 4](https://github.com/junit-team/junit4) |

The Android runtime resolves `org.jetbrains.kotlin:kotlin-stdlib:2.2.10` (the Kotlin Gradle plugin also supplies compiler support) under the Apache License 2.0. The stdlib runtime is packaged in the template APK; see the Kotlin distribution's `license` and `license/third_party` files for the complete text. The Android SDK, Build Tools, Gradle distribution, and Kotlin compiler toolchain are build-time dependencies and are not embedded in the template APK. A concise in-APK notice is included at `assets/THIRD_PARTY_NOTICES.txt`.

## Python dependencies

Project dependency declarations are in [`pyproject.toml`](pyproject.toml). The following are the project-owned runtime and optional web dependencies named there; versions are intentionally not repeated here because this repository does not commit a Python lockfile. Each package's installed distribution or source release contains the authoritative license text.

| Package | Declared use | License / source |
| --- | --- | --- |
| Pillow (`Pillow>=10`) | Image and icon processing | HPND-style Pillow license; [Pillow license](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |
| cryptography (`cryptography>=42`) | Key and certificate operations | Apache License 2.0 or BSD 3-Clause for portions; [cryptography license](https://github.com/pyca/cryptography/blob/main/LICENSE) |
| FastAPI (`fastapi>=0.110`) | Optional web server | MIT; [FastAPI license](https://github.com/fastapi/fastapi/blob/master/LICENSE) |
| Uvicorn (`uvicorn>=0.29`) | Optional ASGI server | BSD 3-Clause; [Uvicorn license](https://github.com/encode/uvicorn/blob/master/LICENSE.md) |
| python-multipart | Optional multipart form parsing | Apache License 2.0; [python-multipart license](https://github.com/Kludex/python-multipart/blob/master/LICENSE.txt) |
| qrcode (`qrcode>=8.2`) | Optional local SVG QR generation for LAN downloads | BSD 3-Clause with upstream non-endorsement condition; [qrcode 8.2 license](https://github.com/lincolnloop/python-qrcode/blob/v8.2/LICENSE) |

The verified `qrcode` 8.2 PyPI release has no unconditional runtime dependencies; it declares `colorama` conditionally for Windows. `pillow` and `pypng` are optional extras not enabled by c2a. See the [8.2 release metadata](https://pypi.org/pypi/qrcode/8.2/json).

Development-only packages (`pytest`, `ruff`, and `httpx`) are not bundled into c2a runtime artifacts. Their licenses remain with their distributions: pytest is MIT, Ruff is MIT, and HTTPX is BSD 3-Clause.

## Tauri crates

The desktop Rust dependency graph is pinned by [`desktop/src-tauri/Cargo.lock`](desktop/src-tauri/Cargo.lock); the direct crates and locked versions are:

| Crate | Locked version | License / source |
| --- | --- | --- |
| `tauri` | 2.13.1 | MIT or Apache License 2.0; [Tauri license](https://github.com/tauri-apps/tauri/blob/dev/LICENSE_MIT) and [Apache text](https://github.com/tauri-apps/tauri/blob/dev/LICENSE_APACHE) |
| `tauri-build` | 2.8.1 | MIT or Apache License 2.0; [Tauri license directory](https://github.com/tauri-apps/tauri/tree/dev/license) |
| `tauri-plugin-shell` | 2.6.0 | MIT or Apache License 2.0; [plugin license directory](https://github.com/tauri-apps/tauri-plugin-shell/tree/dev/license) |
| `serde_json` | 1.0.157 | MIT or Apache License 2.0; [serde license directory](https://github.com/serde-rs/json/tree/master) |
| `url` | 2.5.9 | MIT or Apache License 2.0; [url license directory](https://github.com/servo/rust-url/tree/master) |

Cargo also resolves transitive crates recorded in `Cargo.lock`. Their upstream license files remain part of the crates.io source distributions; the lockfile is the authoritative record of the exact resolved names, versions, and checksums for this checkout. These notices do not relicense any dependency.

## External toolchain notices

The repository and desktop installers do not bundle the Android SDK or Java runtime. `c2a setup` downloads Android Build Tools 36.0.0 from Google's official Android repository and Eclipse Temurin JRE 17 from the Adoptium API / official Temurin 17 release assets; it verifies the archive checksums before installation.

- Android command-line tools and SDK packages: [Android Studio downloads](https://developer.android.com/studio) and [Android command-line tools](https://developer.android.com/tools). The Android SDK is subject to [Google's Android SDK License Agreement](https://developer.android.com/studio); accept the applicable terms before use. Google documents package installation and license acceptance through [SDK Manager](https://developer.android.com/studio/command-line/sdkmanager).
- c2a's Build Tools source: [Google Android repository metadata](https://dl.google.com/android/repository/repository2-1.xml). The platform-specific 36.0.0 archives are referenced by the project's `cli/c2a/toolchain.py` from Google's official `dl.google.com/android/repository/` host.
- Eclipse Temurin JRE 17: [Adoptium Temurin 17 downloads](https://adoptium.net/temurin/releases?version=17), [Adoptium installation documentation](https://adoptium.net/installation/), and the [official Adoptium FAQ](https://adoptium.net/docs/faq). Adoptium states that Temurin binaries are provided under GNU GPL version 2 with the Classpath Exception; each downloaded archive contains its applicable license materials.
