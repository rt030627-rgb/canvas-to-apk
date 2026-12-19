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

## Google Fonts fetched by optional offline bundling

The optional offline bundler may download Google Fonts CSS and font binaries into an exported app. Google Fonts family licenses vary and can include the SIL Open Font License 1.1 (OFL), Apache License 2.0, or Ubuntu Font Licence. Check the exact family record at [Google Fonts](https://fonts.google.com/) and include its required license text and notices when redistributing the generated app. c2a does not infer or automatically package each family's license file.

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
`uv.lock` pins runtime, `dev` and `web` extras, and the `desktop-build` tooling group with exact versions, PyPI URLs, and SHA-256 hashes. The table below inventories the complete runtime and `web` dependency closure, plus selected development tools; it does not claim to list every locked build/test tool. License and source details come from the installed distributions built from that lock and their PyPI metadata; retain each shipped distribution's bundled license/NOTICE files when redistributing. “License metadata unavailable” is an explicit ambiguity, not an assertion that the package is unlicensed.
| Distribution | Locked version | License metadata | Notice/source |
| --- | --- | --- | --- |
| `annotated-doc` | 0.0.7 | MIT | [PyPI/project](https://github.com/fastapi/annotated-doc) |
| `annotated-types` | 0.8.0 | MIT | [PyPI/project](https://github.com/annotated-types/annotated-types) |
| `anyio` | 4.16.0 | MIT | [PyPI/project](https://pypi.org/project/anyio/) |
| `certifi` | 2026.11.20 | MPL-2.0 | [PyPI/project](https://github.com/certifi/python-certifi) |
| `cffi` | 2.1.1 | MIT-0 | [PyPI/project](https://pypi.org/project/cffi/) |
| `click` | 8.5.1 | BSD-3-Clause | [PyPI/project](https://github.com/pallets/click/) |
| `colorama` | 0.4.6 | BSD-3-Clause | [PyPI/project](https://github.com/tartley/colorama) |
| `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause | [PyPI/project](https://github.com/pyca/cryptography) |
| `fastapi` | 0.168.1 | MIT | [PyPI/project](https://github.com/fastapi/fastapi) |
| `h11` | 0.16.0 | MIT | [PyPI/project](https://github.com/python-hyper/h11) |
| `httpcore` | 1.0.9 | BSD-3-Clause | [PyPI/project](https://www.encode.io/httpcore/) |
| `httpx` | 0.29.0 | BSD-3-Clause | [PyPI/project](https://github.com/encode/httpx) |
| `idna` | 3.22 | BSD-3-Clause | [PyPI/project](https://github.com/kjd/idna) |
| `iniconfig` | 2.3.1 | MIT | [PyPI/project](https://github.com/pytest-dev/iniconfig) |
| `opentelemetry-api` | 1.46.1 | Apache-2.0 | [PyPI/project](https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api) |
| `packaging` | 26.4 | Apache-2.0 OR BSD-2-Clause | [PyPI/project](https://github.com/pypa/packaging) |
| `pillow` | 13.0.0 | MIT-CMU | [PyPI/project](https://python-pillow.org) |
| `pluggy` | 1.7.0 | MIT | [PyPI/project](https://github.com/pytest-dev/pluggy) |
| `pycparser` | 3.12 | BSD-3-Clause | [PyPI/project](https://github.com/eliben/pycparser) |
| `pydantic` | 2.14.4 | MIT | [PyPI/project](https://github.com/pydantic/pydantic) |
| `pydantic_core` | 2.50.5 | MIT | [PyPI/project](https://github.com/pydantic/pydantic) |
| `Pygments` | 2.21.0 | BSD-2-Clause | [PyPI/project](https://pygments.org) |
| `pytest` | 9.2.0 | MIT | [PyPI/project](https://docs.pytest.org/en/latest/) |
| `python-multipart` | 0.0.34 | Apache-2.0 | [PyPI/project](https://github.com/Kludex/python-multipart) |
| `qrcode` | 8.3 | BSD-3-Clause | [PyPI/project](https://github.com/lincolnloop/python-qrcode) |
| `ruff` | 0.17.7 | MIT | [PyPI/project](https://docs.astral.sh/ruff) |
| `starlette` | 1.10.0 | BSD-3-Clause | [PyPI/project](https://github.com/Kludex/starlette) |
| `typing-inspection` | 0.4.5 | MIT | [PyPI/project](https://github.com/pydantic/typing-inspection) |
| `typing_extensions` | 4.16.0 | PSF-2.0 | [PyPI/project](https://github.com/python/typing_extensions) |
| `uvicorn` | 0.57.0 | BSD-3-Clause | [PyPI/project](https://uvicorn.dev/) |

Direct project requirements are `Pillow`, `cryptography`, `fastapi`, `uvicorn`, `python-multipart`, and `qrcode`; `pytest`, `ruff`, and `httpx` are dev-only. All other rows are transitive for those locked sets. The lock currently reports no unresolved Python license fields; where a project’s metadata uses a compound expression (for example `Apache-2.0 OR BSD-3-Clause`), that expression is reproduced verbatim.

## Node desktop distribution
`desktop/package-lock.json` (lockfile v3) is authoritative. `npm ci` installs the exact tarballs and verifies their integrity hashes. The rows include the direct CLI package and all platform-optional packages present in the lock; licenses and source URLs come from the lock’s npm registry metadata.
| Package | Locked version | License | Notice/source |
| --- | --- | --- | --- |
| `cli` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli/-/cli-2.13.1.tgz) |
| `cli-darwin-arm64` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-darwin-arm64/-/cli-darwin-arm64-2.13.1.tgz) |
| `cli-darwin-x64` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-darwin-x64/-/cli-darwin-x64-2.13.1.tgz) |
| `cli-linux-arm-gnueabihf` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-arm-gnueabihf/-/cli-linux-arm-gnueabihf-2.13.1.tgz) |
| `cli-linux-arm64-gnu` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-arm64-gnu/-/cli-linux-arm64-gnu-2.13.1.tgz) |
| `cli-linux-arm64-musl` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-arm64-musl/-/cli-linux-arm64-musl-2.13.1.tgz) |
| `cli-linux-riscv64-gnu` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-riscv64-gnu/-/cli-linux-riscv64-gnu-2.13.1.tgz) |
| `cli-linux-x64-gnu` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-x64-gnu/-/cli-linux-x64-gnu-2.13.1.tgz) |
| `cli-linux-x64-musl` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-linux-x64-musl/-/cli-linux-x64-musl-2.13.1.tgz) |
| `cli-win32-arm64-msvc` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-win32-arm64-msvc/-/cli-win32-arm64-msvc-2.13.1.tgz) |
| `cli-win32-ia32-msvc` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-win32-ia32-msvc/-/cli-win32-ia32-msvc-2.13.1.tgz) |
| `cli-win32-x64-msvc` | 2.13.1 | Apache-2.0 OR MIT | [npm package/tarball](https://registry.npmjs.org/@tauri-apps/cli-win32-x64-msvc/-/cli-win32-x64-msvc-2.13.1.tgz) |

## Rust desktop distribution
`desktop/src-tauri/Cargo.lock` (format v3) is authoritative and contains 400 packages, including target-specific and build-time transitive crates. License expressions and repository/source links below come from `cargo metadata --locked`; the corresponding crates.io source packages carry the license and NOTICE texts. The c2a application crate is excluded from this third-party inventory.
| Crate | Locked version | License expression | Notice/source |
| --- | --- | --- | --- |
| `adler2` | 2.0.1 | 0BSD OR MIT OR Apache-2.0 | [crate source](https://github.com/oyvindln/adler2) |
| `aho-corasick` | 1.1.5 | Unlicense OR MIT | [crate source](https://github.com/BurntSushi/aho-corasick) |
| `alloc-no-stdlib` | 3.0.0 | BSD-3-Clause | [crate source](https://github.com/dropbox/rust-alloc-no-stdlib) |
| `alloc-stdlib` | 0.3.0 | BSD-3-Clause | [crate source](https://github.com/dropbox/rust-alloc-no-stdlib) |
| `anyhow` | 1.0.105 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/anyhow) |
| `async-channel` | 2.5.0 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/async-channel) |
| `atk` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `atk-sys` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `atomic-waker` | 1.1.2 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/atomic-waker) |
| `autocfg` | 1.5.1 | Apache-2.0 OR MIT | [crate source](https://github.com/cuviper/autocfg) |
| `base64` | 0.21.7 | MIT OR Apache-2.0 | [crate source](https://github.com/marshallpierce/rust-base64) |
| `base64` | 0.23.1 | MIT OR Apache-2.0 | [crate source](https://github.com/marshallpierce/rust-base64) |
| `bit-set` | 0.11.1 | Apache-2.0 OR MIT | [crate source](https://github.com/contain-rs/bit-vec) |
| `bit-vec` | 0.10.2 | Apache-2.0 OR MIT | [crate source](https://github.com/contain-rs/bit-vec) |
| `bitflags` | 2.13.2 | MIT OR Apache-2.0 | [crate source](https://github.com/bitflags/bitflags) |
| `block-buffer` | 0.12.2 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/utils) |
| `block2` | 0.6.2 | MIT | [crate source](https://github.com/madsmtm/objc2) |
| `brotli` | 9.1.5 | BSD-3-Clause AND MIT | [crate source](https://github.com/dropbox/rust-brotli) |
| `brotli-decompressor` | 6.4.2 | BSD-3-Clause/MIT | [crate source](https://github.com/dropbox/rust-brotli-decompressor) |
| `bumpalo` | 3.20.4 | MIT OR Apache-2.0 | [crate source](https://github.com/fitzgen/bumpalo) |
| `byteorder` | 1.5.1 | Unlicense OR MIT | [crate source](https://github.com/BurntSushi/byteorder) |
| `bytes` | 1.12.2 | MIT | [crate source](https://github.com/tokio-rs/bytes) |
| `cairo-rs` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `cairo-sys-rs` | 0.22.9 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `camino` | 1.2.6 | MIT OR Apache-2.0 | [crate source](https://github.com/camino-rs/camino) |
| `cargo-platform` | 0.3.3 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/cargo) |
| `cargo_metadata` | 0.23.1 | MIT | [crate source](https://github.com/oli-obk/cargo_metadata) |
| `cargo_toml` | 1.0.1 | Apache-2.0 OR MIT | [crate source](https://gitlab.com/lib.rs/cargo_toml) |
| `cc` | 1.14.0 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/cc-rs) |
| `cesu8` | 1.1.0 | Apache-2.0/MIT | [crate source](https://github.com/emk/cesu8-rs) |
| `cfb` | 0.14.0 | MIT | [crate source](https://github.com/mdsteele/rust-cfb) |
| `cfg-expr` | 0.20.11 | MIT OR Apache-2.0 | [crate source](https://github.com/EmbarkStudios/cfg-expr) |
| `cfg-if` | 1.0.5 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/cfg-if) |
| `combine` | 4.6.10 | MIT | [crate source](https://github.com/Marwes/combine) |
| `concurrent-queue` | 2.5.0 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/concurrent-queue) |
| `const-oid` | 0.10.3 | Apache-2.0 OR MIT | [crate source](https://github.com/RustCrypto/formats) |
| `cookie` | 0.18.4 | MIT OR Apache-2.0 | [crate source](https://github.com/SergioBenitez/cookie-rs) |
| `core-foundation` | 0.10.1 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/core-foundation-rs) |
| `core-foundation-sys` | 0.8.7 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/core-foundation-rs) |
| `core-graphics` | 0.25.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/core-foundation-rs) |
| `core-graphics-types` | 0.2.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/core-foundation-rs) |
| `core_detect` | 1.0.0 | MIT/Apache-2.0 | [crate source](https://github.com/thomcc/core_detect) |
| `cpufeatures` | 0.3.2 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/utils) |
| `crc32fast` | 1.5.6 | MIT OR Apache-2.0 | [crate source](https://github.com/srijs/rust-crc32fast) |
| `crossbeam-channel` | 0.5.17 | MIT OR Apache-2.0 | [crate source](https://github.com/crossbeam-rs/crossbeam) |
| `crossbeam-utils` | 0.8.23 | MIT OR Apache-2.0 | [crate source](https://github.com/crossbeam-rs/crossbeam) |
| `crypto-common` | 0.2.2 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/traits) |
| `cssparser` | 0.38.0 | MPL-2.0 | [crate source](https://github.com/servo/rust-cssparser) |
| `cssparser-macros` | 0.7.1 | MPL-2.0 | [crate source](https://github.com/servo/rust-cssparser) |
| `ctor` | 1.0.14 | Apache-2.0 OR MIT | [crate source](https://github.com/mmastrac/linktime) |
| `darling` | 0.24.1 | MIT | [crate source](https://github.com/TedDriggs/darling) |
| `darling_core` | 0.24.1 | MIT | [crate source](https://github.com/TedDriggs/darling) |
| `darling_macro` | 0.24.1 | MIT | [crate source](https://github.com/TedDriggs/darling) |
| `dbus` | 0.9.12 | Apache-2.0/MIT | [crate source](https://github.com/diwic/dbus-rs) |
| `deranged` | 0.5.9 | MIT OR Apache-2.0 | [crate source](https://github.com/jhpratt/deranged) |
| `derive_more` | 2.1.1 | MIT | [crate source](https://github.com/JelteF/derive_more) |
| `derive_more-impl` | 2.1.1 | MIT | [crate source](https://github.com/JelteF/derive_more) |
| `digest` | 0.11.3 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/traits) |
| `dirs` | 7.0.0 | MIT OR Apache-2.0 | [crate source](https://codeberg.org/dirs/dirs-rs) |
| `dirs-sys` | 0.5.0 | MIT OR Apache-2.0 | [crate source](https://github.com/dirs-dev/dirs-sys-rs) |
| `dispatch2` | 0.3.1 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `displaydoc` | 0.2.7 | MIT OR Apache-2.0 | [crate source](https://github.com/yaahc/displaydoc) |
| `dlopen2` | 0.8.2 | MIT | [crate source](https://github.com/OpenByteDev/dlopen2) |
| `dlopen2_derive` | 0.4.3 | MIT | [crate source](https://github.com/OpenByteDev/dlopen2) |
| `dom_query` | 0.30.0 | MIT | [crate source](https://github.com/niklak/dom_query) |
| `dpi` | 0.1.2 | Apache-2.0 AND MIT | [crate source](https://github.com/rust-windowing/winit) |
| `dtoa` | 1.0.11 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/dtoa) |
| `dtoa-short` | 0.3.5 | MPL-2.0 | [crate source](https://github.com/upsuper/dtoa-short) |
| `dunce` | 1.0.5 | CC0-1.0 OR MIT-0 OR Apache-2.0 | [crate source](https://gitlab.com/kornelski/dunce) |
| `dyn-clone` | 1.0.20 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/dyn-clone) |
| `embed-resource` | 3.0.12 | MIT | [crate source](https://github.com/nabijaczleweli/rust-embed-resource) |
| `embed_plist` | 1.2.2 | MIT OR Apache-2.0 | [crate source](https://github.com/nvzqz/embed-plist-rs) |
| `encoding_rs` | 0.8.44 | (Apache-2.0 OR MIT) AND BSD-3-Clause | [crate source](https://github.com/hsivonen/encoding_rs) |
| `equivalent` | 1.0.3 | Apache-2.0 OR MIT | [crate source](https://github.com/indexmap-rs/equivalent) |
| `erased-serde` | 0.4.11 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/erased-serde) |
| `event-listener` | 5.4.2 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/event-listener) |
| `event-listener-strategy` | 0.5.4 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/event-listener-strategy) |
| `fastrand` | 2.5.0 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/fastrand) |
| `fdeflate` | 0.3.7 | MIT OR Apache-2.0 | [crate source](https://github.com/image-rs/fdeflate) |
| `field-offset` | 0.3.6 | MIT OR Apache-2.0 | [crate source](https://github.com/Diggsey/rust-field-offset) |
| `find-msvc-tools` | 0.1.18 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/cc-rs) |
| `flate2` | 1.1.11 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/flate2-rs) |
| `fnv` | 1.0.7 | Apache-2.0 / MIT | [crate source](https://github.com/servo/rust-fnv) |
| `foldhash` | 0.2.0 | Zlib | [crate source](https://github.com/orlp/foldhash) |
| `foreign-types` | 0.5.0 | MIT/Apache-2.0 | [crate source](https://github.com/sfackler/foreign-types) |
| `foreign-types-macros` | 0.2.4 | MIT/Apache-2.0 | [crate source](https://github.com/sfackler/foreign-types) |
| `foreign-types-shared` | 0.3.1 | MIT/Apache-2.0 | [crate source](https://github.com/sfackler/foreign-types) |
| `form_urlencoded` | 1.2.3 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/rust-url) |
| `futures-channel` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-core` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-executor` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-io` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-macro` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-sink` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-task` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `futures-util` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/futures-rs) |
| `gdk` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gdk-pixbuf` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `gdk-pixbuf-sys` | 0.22.9 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `gdk-sys` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gdkwayland-sys` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gdkx11` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gdkx11-sys` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `getrandom` | 0.3.4 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-random/getrandom) |
| `getrandom` | 0.4.4 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-random/getrandom) |
| `gio` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `gio-sys` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `glib` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `glib-macros` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `glib-sys` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `glob` | 0.3.4 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/glob) |
| `gobject-sys` | 0.22.9 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `gtk` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gtk-sys` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `gtk3-macros` | 0.19.0 | MIT | [crate source](https://github.com/gtk-rs/gtk3-rs) |
| `hashbrown` | 0.12.3 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/hashbrown) |
| `hashbrown` | 0.17.2 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/hashbrown) |
| `heck` | 0.5.0 | MIT OR Apache-2.0 | [crate source](https://github.com/withoutboats/heck) |
| `html5ever` | 0.40.1 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/html5ever) |
| `http` | 1.6.0 | MIT OR Apache-2.0 | [crate source](https://github.com/hyperium/http) |
| `http-body` | 1.1.0 | MIT | [crate source](https://github.com/hyperium/http-body) |
| `http-body-util` | 0.1.5 | MIT | [crate source](https://github.com/hyperium/http-body) |
| `httparse` | 1.10.1 | MIT OR Apache-2.0 | [crate source](https://github.com/seanmonstar/httparse) |
| `hybrid-array` | 0.4.16 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/hybrid-array) |
| `hyper` | 1.13.1 | MIT | [crate source](https://github.com/hyperium/hyper) |
| `hyper-util` | 0.1.22 | MIT | [crate source](https://github.com/hyperium/hyper-util) |
| `ico` | 0.6.0 | MIT | [crate source](https://github.com/mdsteele/rust-ico) |
| `icu_collections` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_locale_core` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_normalizer` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_normalizer_data` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_properties` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_properties_data` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `icu_provider` | 2.4.0 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `ident_case` | 1.0.1 | MIT/Apache-2.0 | [crate source](https://github.com/TedDriggs/ident_case) |
| `idna` | 1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/rust-url/) |
| `idna_adapter` | 1.2.2 | Apache-2.0 OR MIT | [crate source](https://github.com/hsivonen/idna_adapter) |
| `indexmap` | 1.9.3 | Apache-2.0 OR MIT | [crate source](https://github.com/bluss/indexmap) |
| `indexmap` | 2.15.0 | Apache-2.0 OR MIT | [crate source](https://github.com/indexmap-rs/indexmap) |
| `infer` | 0.22.0 | MIT | [crate source](https://github.com/bojand/infer) |
| `ipnet` | 2.12.3 | MIT OR Apache-2.0 | [crate source](https://github.com/krisprice/ipnet) |
| `is-docker` | 0.2.0 | MIT | [crate source](https://github.com/TheLarkInn/is-docker) |
| `is-wsl` | 0.4.0 | MIT | [crate source](https://github.com/TheLarkInn/is-wsl) |
| `itoa` | 1.0.19 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/itoa) |
| `javascriptcore-rs` | 2.1.0 | MIT | [crate source](https://github.com/tauri-apps/javascriptcore-rs) |
| `javascriptcore-rs-sys` | 2.1.0 | MIT | [crate source](https://github.com/tauri-apps/javascriptcore-rs) |
| `jni` | 0.21.1 | MIT/Apache-2.0 | [crate source](https://github.com/jni-rs/jni-rs) |
| `jni-sys` | 0.3.1 | MIT OR Apache-2.0 | [crate source](https://github.com/jni-rs/jni-sys) |
| `jni-sys` | 0.4.1 | MIT OR Apache-2.0 | [crate source](https://github.com/jni-rs/jni-sys) |
| `jni-sys-macros` | 0.4.1 | MIT OR Apache-2.0 | [crate source](https://github.com/jni-rs/jni-sys) |
| `js-sys` | 0.3.107 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/master/crates/js-sys) |
| `json-patch` | 5.0.0 | MIT/Apache-2.0 | [crate source](https://github.com/idubrov/json-patch) |
| `jsonptr` | 0.8.2 | MIT OR Apache-2.0 | [crate source](https://github.com/chanced/jsonptr) |
| `keyboard-types` | 0.8.3 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-windowing/keyboard-types) |
| `libappindicator` | 0.10.0 | Apache-2.0 OR MIT | [crate source](https://crates.io/crates/libappindicator/0.10.0) |
| `libappindicator-sys` | 0.10.0 | Apache-2.0 OR MIT | [crate source](https://crates.io/crates/libappindicator-sys/0.10.0) |
| `libc` | 0.2.191 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/libc) |
| `libdbus-sys` | 0.2.7 | Apache-2.0/MIT | [crate source](https://github.com/diwic/dbus-rs) |
| `libloading` | 0.9.1 | ISC | [crate source](https://github.com/nagisa/rust_libloading/) |
| `libredox` | 0.1.25 | MIT | [crate source](https://gitlab.redox-os.org/redox-os/libredox.git) |
| `link-section` | 0.19.4 | Apache-2.0 OR MIT | [crate source](https://github.com/mmastrac/linktime) |
| `litemap` | 0.8.3 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `lock_api` | 0.4.14 | MIT OR Apache-2.0 | [crate source](https://github.com/Amanieu/parking_lot) |
| `log` | 0.4.35 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/log) |
| `markup5ever` | 0.40.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/html5ever) |
| `memchr` | 2.8.4 | Unlicense OR MIT | [crate source](https://github.com/BurntSushi/memchr) |
| `memoffset` | 0.9.1 | MIT | [crate source](https://github.com/Gilnaa/memoffset) |
| `mime` | 0.3.18 | MIT OR Apache-2.0 | [crate source](https://github.com/hyperium/mime) |
| `miniz_oxide` | 0.8.9 | MIT OR Zlib OR Apache-2.0 | [crate source](https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide) |
| `miniz_oxide` | 0.9.1 | MIT OR Zlib OR Apache-2.0 | [crate source](https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide) |
| `mio` | 1.2.6 | MIT | [crate source](https://github.com/tokio-rs/mio) |
| `muda` | 0.22.2 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/muda) |
| `multiversion_no_op` | 1.0.0 | Apache-2.0 OR MIT | [crate source](https://github.com/hsivonen/multiversion_no_op) |
| `ndk` | 0.9.0 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-mobile/ndk) |
| `ndk-context` | 0.1.1 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-windowing/android-ndk-rs) |
| `ndk-sys` | 0.6.0+11769913 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-mobile/ndk) |
| `new_debug_unreachable` | 1.0.6 | MIT | [crate source](https://github.com/mbrubeck/rust-debug-unreachable) |
| `num-conv` | 0.2.2 | MIT OR Apache-2.0 | [crate source](https://github.com/jhpratt/num-conv) |
| `num_enum` | 0.7.6 | BSD-3-Clause OR MIT OR Apache-2.0 | [crate source](https://github.com/illicitonion/num_enum) |
| `num_enum_derive` | 0.7.6 | BSD-3-Clause OR MIT OR Apache-2.0 | [crate source](https://github.com/illicitonion/num_enum) |
| `objc2` | 0.6.5 | MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-app-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-cloud-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-data` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-foundation` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-graphics` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-image` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-location` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-core-text` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-encode` | 4.1.0 | MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-exception-helper` | 0.1.1 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-foundation` | 0.3.2 | MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-io-surface` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-quartz-core` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-ui-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-user-notifications` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `objc2-web-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | [crate source](https://github.com/madsmtm/objc2) |
| `once_cell` | 1.21.4 | MIT OR Apache-2.0 | [crate source](https://github.com/matklad/once_cell) |
| `open` | 5.4.5 | MIT | [crate source](https://github.com/Byron/open-rs) |
| `option-ext` | 0.2.0 | MPL-2.0 | [crate source](https://github.com/soc/option-ext.git) |
| `os_pipe` | 1.2.4 | MIT | [crate source](https://github.com/oconnor663/os_pipe.rs) |
| `pango` | 0.22.9 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `pango-sys` | 0.22.11 | MIT | [crate source](https://github.com/gtk-rs/gtk-rs-core) |
| `parking` | 2.2.1 | Apache-2.0 OR MIT | [crate source](https://github.com/smol-rs/parking) |
| `parking_lot` | 0.12.5 | MIT OR Apache-2.0 | [crate source](https://github.com/Amanieu/parking_lot) |
| `parking_lot_core` | 0.9.12 | MIT OR Apache-2.0 | [crate source](https://github.com/Amanieu/parking_lot) |
| `percent-encoding` | 2.3.2 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/rust-url/) |
| `phf` | 0.14.0 | MIT | [crate source](https://github.com/rust-phf/rust-phf) |
| `phf_codegen` | 0.14.0 | MIT | [crate source](https://github.com/rust-phf/rust-phf) |
| `phf_generator` | 0.14.0 | MIT | [crate source](https://github.com/rust-phf/rust-phf) |
| `phf_macros` | 0.14.0 | MIT | [crate source](https://github.com/rust-phf/rust-phf) |
| `phf_shared` | 0.14.0 | MIT | [crate source](https://github.com/rust-phf/rust-phf) |
| `pin-project-lite` | 0.2.19 | Apache-2.0 OR MIT | [crate source](https://github.com/taiki-e/pin-project-lite) |
| `pkg-config` | 0.3.34 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/pkg-config-rs) |
| `plist` | 1.10.5 | MIT | [crate source](https://github.com/ebarnard/rust-plist/) |
| `png` | 0.18.1 | MIT OR Apache-2.0 | [crate source](https://github.com/image-rs/image-png) |
| `potential_utf` | 0.1.6 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `powerfmt` | 0.2.1 | MIT OR Apache-2.0 | [crate source](https://github.com/jhpratt/powerfmt) |
| `precomputed-hash` | 0.1.1 | MIT | [crate source](https://github.com/emilio/precomputed-hash) |
| `proc-macro-crate` | 3.5.0 | MIT OR Apache-2.0 | [crate source](https://github.com/bkchr/proc-macro-crate) |
| `proc-macro2` | 1.0.107 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/proc-macro2) |
| `quick-xml` | 0.42.0 | MIT | [crate source](https://github.com/tafia/quick-xml) |
| `quote` | 1.0.47 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/quote) |
| `r-efi` | 5.3.0 | MIT OR Apache-2.0 OR LGPL-2.1-or-later | [crate source](https://github.com/r-efi/r-efi) |
| `r-efi` | 7.2.0 | MIT OR Apache-2.0 OR LGPL-2.1-or-later | [crate source](https://github.com/r-efi/r-efi) |
| `raw-window-handle` | 0.6.2 | MIT OR Apache-2.0 OR Zlib | [crate source](https://github.com/rust-windowing/raw-window-handle) |
| `redox_syscall` | 0.5.18 | MIT | [crate source](https://gitlab.redox-os.org/redox-os/syscall) |
| `redox_users` | 0.5.3 | MIT | [crate source](https://gitlab.redox-os.org/redox-os/users) |
| `regex` | 1.13.2 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/regex) |
| `regex-automata` | 0.4.19 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/regex) |
| `regex-syntax` | 0.8.12 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/regex) |
| `reqwest` | 0.13.5 | MIT OR Apache-2.0 | [crate source](https://github.com/seanmonstar/reqwest) |
| `rustc-hash` | 2.1.4 | Apache-2.0 OR MIT | [crate source](https://github.com/rust-lang/rustc-hash) |
| `rustc_version` | 0.4.1 | MIT OR Apache-2.0 | [crate source](https://github.com/djc/rustc-version-rs) |
| `rustversion` | 1.0.23 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/rustversion) |
| `same-file` | 1.0.6 | Unlicense/MIT | [crate source](https://github.com/BurntSushi/same-file) |
| `schemars` | 0.8.22 | MIT | [crate source](https://github.com/GREsau/schemars) |
| `schemars_derive` | 0.8.22 | MIT | [crate source](https://github.com/GREsau/schemars) |
| `scopeguard` | 1.2.0 | MIT OR Apache-2.0 | [crate source](https://github.com/bluss/scopeguard) |
| `selectors` | 0.41.0 | MPL-2.0 | [crate source](https://github.com/servo/stylo) |
| `semver` | 1.0.28 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/semver) |
| `serde` | 1.0.230 | MIT OR Apache-2.0 | [crate source](https://github.com/serde-rs/serde) |
| `serde-untagged` | 0.1.9 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/serde-untagged) |
| `serde_core` | 1.0.230 | MIT OR Apache-2.0 | [crate source](https://github.com/serde-rs/serde) |
| `serde_derive` | 1.0.230 | MIT OR Apache-2.0 | [crate source](https://github.com/serde-rs/serde) |
| `serde_derive_internals` | 0.29.1 | MIT OR Apache-2.0 | [crate source](https://github.com/serde-rs/serde) |
| `serde_json` | 1.0.157 | MIT OR Apache-2.0 | [crate source](https://github.com/serde-rs/json) |
| `serde_repr` | 0.1.21 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/serde-repr) |
| `serde_spanned` | 1.1.3 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `serde_with` | 3.25.0 | MIT OR Apache-2.0 | [crate source](https://github.com/jonasbb/serde_with/) |
| `serde_with_macros` | 3.25.0 | MIT OR Apache-2.0 | [crate source](https://github.com/jonasbb/serde_with/) |
| `serialize-to-javascript` | 0.1.2 | MIT OR Apache-2.0 | [crate source](https://github.com/chippers/serialize-to-javascript) |
| `serialize-to-javascript-impl` | 0.1.2 | MIT OR Apache-2.0 | [crate source](https://github.com/chippers/serialize-to-javascript) |
| `servo_arc` | 0.5.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/stylo) |
| `sha2` | 0.11.3 | MIT OR Apache-2.0 | [crate source](https://github.com/RustCrypto/hashes) |
| `shared_child` | 1.1.2 | MIT | [crate source](https://github.com/oconnor663/shared_child.rs) |
| `shlex` | 2.0.1 | MIT OR Apache-2.0 | [crate source](https://github.com/comex/rust-shlex) |
| `simd-adler32` | 0.3.10 | MIT | [crate source](https://github.com/mcountryman/simd-adler32) |
| `simdutf8` | 0.1.5 | MIT OR Apache-2.0 | [crate source](https://github.com/rusticstuff/simdutf8) |
| `siphasher` | 1.0.5 | MIT OR Apache-2.0 | [crate source](https://github.com/jedisct1/rust-siphash) |
| `slab` | 0.4.12 | MIT | [crate source](https://github.com/tokio-rs/slab) |
| `smallvec` | 1.16.6 | MIT OR Apache-2.0 | [crate source](https://github.com/smallvec/smallvec) |
| `socket2` | 0.6.7 | MIT OR Apache-2.0 | [crate source](https://github.com/rust-lang/socket2) |
| `soup3` | 0.9.0 | MIT | [crate source](https://gitlab.gnome.org/World/Rust/soup3-rs) |
| `soup3-sys` | 0.9.0 | MIT | [crate source](https://gitlab.gnome.org/World/Rust/soup3-rs) |
| `stable_deref_trait` | 1.2.1 | MIT OR Apache-2.0 | [crate source](https://github.com/storyyeller/stable_deref_trait) |
| `static_vcruntime` | 3.0.0 | MIT OR Apache-2.0 OR Zlib | [crate source](https://github.com/ChrisDenton/static_vcruntime) |
| `string_cache` | 0.11.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/string-cache) |
| `string_cache_codegen` | 0.11.2 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/string-cache) |
| `strsim` | 0.11.1 | MIT | [crate source](https://github.com/rapidfuzz/strsim-rs) |
| `swift-rs` | 1.0.9 | MIT OR Apache-2.0 | [crate source](https://github.com/Brendonovich/swift-rs) |
| `syn` | 2.0.119 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/syn) |
| `syn` | 3.0.10 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/syn) |
| `sync_wrapper` | 1.0.3 | Apache-2.0 | [crate source](https://github.com/Actyx/sync_wrapper) |
| `synstructure` | 0.14.0 | MIT | [crate source](https://github.com/mystor/synstructure) |
| `system-deps` | 7.0.8 | MIT OR Apache-2.0 | [crate source](https://github.com/gdesmott/system-deps) |
| `system-deps` | 9.0.1 | MIT OR Apache-2.0 | [crate source](https://github.com/gdesmott/system-deps) |
| `tao` | 0.38.0 | Apache-2.0 | [crate source](https://github.com/tauri-apps/tao) |
| `tao-macros` | 0.1.4 | MIT OR Apache-2.0 | [crate source](https://github.com/tauri-apps/tao) |
| `target-lexicon` | 0.13.5 | Apache-2.0 WITH LLVM-exception | [crate source](https://github.com/bytecodealliance/target-lexicon) |
| `tauri` | 2.13.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-build` | 2.8.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-codegen` | 2.8.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-macros` | 2.8.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-plugin` | 2.8.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-plugin-shell` | 2.6.0 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/plugins-workspace) |
| `tauri-runtime` | 2.13.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-runtime-wry` | 2.14.0 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-utils` | 2.11.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri) |
| `tauri-winres` | 0.3.7 | MIT | [crate source](https://github.com/tauri-apps/winres) |
| `tendril` | 0.5.1 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/html5ever) |
| `thiserror` | 1.0.69 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/thiserror) |
| `thiserror` | 2.0.21 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/thiserror) |
| `thiserror-impl` | 1.0.69 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/thiserror) |
| `thiserror-impl` | 2.0.21 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/thiserror) |
| `time` | 0.3.55 | MIT OR Apache-2.0 | [crate source](https://github.com/time-rs/time) |
| `time-core` | 0.1.9 | MIT OR Apache-2.0 | [crate source](https://github.com/time-rs/time) |
| `time-macros` | 0.2.32 | MIT OR Apache-2.0 | [crate source](https://github.com/time-rs/time) |
| `tinystr` | 0.8.5 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `tokio` | 1.54.2 | MIT | [crate source](https://github.com/tokio-rs/tokio) |
| `tokio-util` | 0.7.20 | MIT | [crate source](https://github.com/tokio-rs/tokio) |
| `toml` | 1.2.3+spec-1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `toml_datetime` | 1.1.3+spec-1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `toml_edit` | 0.25.21+spec-1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `toml_parser` | 1.1.7+spec-1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `toml_writer` | 1.2.0+spec-1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/toml-rs/toml) |
| `tower` | 0.5.3 | MIT | [crate source](https://github.com/tower-rs/tower) |
| `tower-http` | 0.6.11 | MIT | [crate source](https://github.com/tower-rs/tower-http) |
| `tower-layer` | 0.3.3 | MIT | [crate source](https://github.com/tower-rs/tower) |
| `tower-service` | 0.3.3 | MIT | [crate source](https://github.com/tower-rs/tower) |
| `tracing` | 0.1.44 | MIT | [crate source](https://github.com/tokio-rs/tracing) |
| `tracing-core` | 0.1.37 | MIT | [crate source](https://github.com/tokio-rs/tracing) |
| `tray-icon` | 0.27.0 | MIT OR Apache-2.0 | [crate source](https://github.com/tauri-apps/tray-icon) |
| `try-lock` | 0.2.5 | MIT | [crate source](https://github.com/seanmonstar/try-lock) |
| `typeid` | 1.0.3 | MIT OR Apache-2.0 | [crate source](https://github.com/dtolnay/typeid) |
| `typenum` | 1.20.1 | MIT OR Apache-2.0 | [crate source](https://github.com/paholg/typenum) |
| `unicode-ident` | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 | [crate source](https://github.com/dtolnay/unicode-ident) |
| `unicode-segmentation` | 1.14.0 | MIT OR Apache-2.0 | [crate source](https://github.com/unicode-rs/unicode-segmentation) |
| `url` | 2.5.9 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/rust-url) |
| `urlpattern` | 0.6.0 | MIT | [crate source](https://github.com/denoland/rust-urlpattern) |
| `utf8_iter` | 1.1.0 | Apache-2.0 OR MIT | [crate source](https://github.com/hsivonen/utf8_iter) |
| `utf_types` | 1.0.0 | Apache-2.0 OR MIT | [crate source](https://github.com/hsivonen/utf_types) |
| `uuid` | 1.29.3 | Apache-2.0 OR MIT | [crate source](https://github.com/uuid-rs/uuid) |
| `version-compare` | 0.2.1 | MIT | [crate source](https://gitlab.com/timvisee/version-compare) |
| `version_check` | 0.9.5 | MIT/Apache-2.0 | [crate source](https://github.com/SergioBenitez/version_check) |
| `vswhom` | 0.1.0 | MIT | [crate source](https://github.com/nabijaczleweli/vswhom.rs) |
| `vswhom-sys` | 0.1.3 | MIT | [crate source](https://github.com/nabijaczleweli/vswhom-sys.rs) |
| `walkdir` | 2.5.1 | Unlicense/MIT | [crate source](https://github.com/BurntSushi/walkdir) |
| `want` | 0.3.2 | MIT | [crate source](https://github.com/seanmonstar/want) |
| `wasi` | 0.11.1+wasi-snapshot-preview1 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | [crate source](https://github.com/bytecodealliance/wasi) |
| `wasip2` | 1.0.4+wasi-0.2.12 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | [crate source](https://github.com/bytecodealliance/wasi-rs) |
| `wasm-bindgen` | 0.2.130 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen) |
| `wasm-bindgen-futures` | 0.4.80 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/master/crates/futures) |
| `wasm-bindgen-macro` | 0.2.130 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/master/crates/macro) |
| `wasm-bindgen-macro-support` | 0.2.130 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/main/crates/macro-support) |
| `wasm-bindgen-shared` | 0.2.130 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/master/crates/shared) |
| `wasm-streams` | 0.5.0 | MIT OR Apache-2.0 | [crate source](https://github.com/MattiasBuelens/wasm-streams/) |
| `web-sys` | 0.3.107 | MIT OR Apache-2.0 | [crate source](https://github.com/wasm-bindgen/wasm-bindgen/tree/master/crates/web-sys) |
| `web-time` | 1.1.0 | MIT OR Apache-2.0 | [crate source](https://github.com/daxpedda/web-time) |
| `web_atoms` | 0.3.0 | MIT OR Apache-2.0 | [crate source](https://github.com/servo/html5ever) |
| `webkit2gtk` | 3.1.0 | MIT | [crate source](https://github.com/tauri-apps/webkit2gtk-rs) |
| `webkit2gtk-sys` | 3.1.0 | MIT | [crate source](https://github.com/tauri-apps/webkit2gtk-rs) |
| `webview2-com` | 0.39.1 | MIT | [crate source](https://github.com/wravery/webview2-rs) |
| `webview2-com-macros` | 0.8.1 | MIT | [crate source](https://github.com/wravery/webview2-rs) |
| `webview2-com-sys` | 0.39.1 | MIT | [crate source](https://github.com/wravery/webview2-rs) |
| `winapi` | 0.3.9 | MIT/Apache-2.0 | [crate source](https://github.com/retep998/winapi-rs) |
| `winapi-i686-pc-windows-gnu` | 0.4.0 | MIT/Apache-2.0 | [crate source](https://github.com/retep998/winapi-rs) |
| `winapi-util` | 0.1.11 | Unlicense OR MIT | [crate source](https://github.com/BurntSushi/winapi-util) |
| `winapi-x86_64-pc-windows-gnu` | 0.4.0 | MIT/Apache-2.0 | [crate source](https://github.com/retep998/winapi-rs) |
| `window-vibrancy` | 0.8.1 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/tauri-plugin-vibrancy) |
| `windows` | 0.62.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-collections` | 0.3.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-core` | 0.62.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-future` | 0.3.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-implement` | 0.60.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-interface` | 0.59.3 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-link` | 0.101.0 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-link` | 0.2.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-numerics` | 0.3.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-result` | 0.4.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-strings` | 0.5.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-sys` | 0.101.0 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-sys` | 0.45.0 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-sys` | 0.60.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-sys` | 0.61.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-targets` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-targets` | 0.53.5 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-threading` | 0.2.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows-version` | 0.1.7 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_aarch64_gnullvm` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_aarch64_gnullvm` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_aarch64_msvc` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_aarch64_msvc` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_i686_gnu` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_i686_gnu` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_i686_gnullvm` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_i686_msvc` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_i686_msvc` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_gnu` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_gnu` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_gnullvm` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_gnullvm` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_msvc` | 0.42.2 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `windows_x86_64_msvc` | 0.53.1 | MIT OR Apache-2.0 | [crate source](https://github.com/microsoft/windows-rs) |
| `winnow` | 1.0.5 | MIT | [crate source](https://github.com/winnow-rs/winnow) |
| `winreg` | 0.56.0 | MIT | [crate source](https://github.com/gentoo90/winreg-rs) |
| `wit-bindgen` | 0.57.1 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | [crate source](https://github.com/bytecodealliance/wit-bindgen) |
| `writeable` | 0.6.4 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `wry` | 0.58.2 | Apache-2.0 OR MIT | [crate source](https://github.com/tauri-apps/wry) |
| `x11` | 2.21.0 | MIT | [crate source](https://github.com/AltF02/x11-rs.git) |
| `x11-dl` | 2.21.0 | MIT | [crate source](https://github.com/AltF02/x11-rs.git) |
| `yoke` | 0.8.4 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `yoke-derive` | 0.8.4 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zerofrom` | 0.1.8 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zerofrom-derive` | 0.1.8 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zerotrie` | 0.2.5 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zerovec` | 0.11.9 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zerovec-derive` | 0.11.7 | Unicode-3.0 | [crate source](https://github.com/unicode-org/icu4x) |
| `zlib-rs` | 0.6.9 | Zlib | [crate source](https://github.com/trifectatechfoundation/zlib-rs) |
| `zmij` | 1.0.23 | MIT | [crate source](https://github.com/dtolnay/zmij) |

License ambiguity: Cargo metadata is authoritative for the expressions shown, but a crate may contain additional bundled notices or vendored code; consult its crate source before redistribution. Any row explicitly marked “License metadata unavailable” requires manual review before shipping. This file is a notice index and does not replace the full license texts shipped by the package managers.
## External toolchain notices

The repository and desktop installers do not bundle the Android SDK or Java runtime. `c2a setup` downloads Android Build Tools 36.0.0 from Google's official Android repository and Eclipse Temurin JRE 17 from the Adoptium API / official Temurin 17 release assets; it verifies the archive checksums before installation.

- Android command-line tools and SDK packages: [Android Studio downloads](https://developer.android.com/studio) and [Android command-line tools](https://developer.android.com/tools). The Android SDK is subject to [Google's Android SDK License Agreement](https://developer.android.com/studio); accept the applicable terms before use. Google documents package installation and license acceptance through [SDK Manager](https://developer.android.com/studio/command-line/sdkmanager).
- c2a's Build Tools source: [Google Android repository metadata](https://dl.google.com/android/repository/repository2-1.xml). The platform-specific 36.0.0 archives are referenced by the project's `cli/c2a/toolchain.py` from Google's official `dl.google.com/android/repository/` host.
- Eclipse Temurin JRE 17: [Adoptium Temurin 17 downloads](https://adoptium.net/temurin/releases?version=17), [Adoptium installation documentation](https://adoptium.net/installation/), and the [official Adoptium FAQ](https://adoptium.net/docs/faq). Adoptium states that Temurin binaries are provided under GNU GPL version 2 with the Classpath Exception; each downloaded archive contains its applicable license materials.
