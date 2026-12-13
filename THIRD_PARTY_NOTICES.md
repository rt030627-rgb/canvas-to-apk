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

## External toolchain notices

The repository and desktop installers do not bundle the Android SDK or Java runtime. `c2a setup` downloads Android Build Tools 36.0.0 from Google's official Android repository and Eclipse Temurin JRE 17 from the Adoptium API / official Temurin 17 release assets; it verifies the archive checksums before installation.

- Android command-line tools and SDK packages: [Android Studio downloads](https://developer.android.com/studio) and [Android command-line tools](https://developer.android.com/tools). The Android SDK is subject to [Google's Android SDK License Agreement](https://developer.android.com/studio); accept the applicable terms before use. Google documents package installation and license acceptance through [SDK Manager](https://developer.android.com/studio/command-line/sdkmanager).
- c2a's Build Tools source: [Google Android repository metadata](https://dl.google.com/android/repository/repository2-1.xml). The platform-specific 36.0.0 archives are referenced by the project's `cli/c2a/toolchain.py` from Google's official `dl.google.com/android/repository/` host.
- Eclipse Temurin JRE 17: [Adoptium Temurin 17 downloads](https://adoptium.net/temurin/releases?version=17), [Adoptium installation documentation](https://adoptium.net/installation/), and the [official Adoptium FAQ](https://adoptium.net/docs/faq). Adoptium states that Temurin binaries are provided under GNU GPL version 2 with the Classpath Exception; each downloaded archive contains its applicable license materials.
