# c2a v0.5.1

## Summary

This maintenance release adds no features and changes no user-visible behavior or CLI, web, or desktop API contracts. It packages the internal stabilization work and aligns the public project documentation with the v0.5.1 release.

## Maintenance included

- Split responsibilities across the offline bundling, build, analysis, and web-server internals while preserving their public interfaces.
- Removed the isolated ESM graph spike and its duplicate spike-only tests after coverage was carried into the implementation test suite.
- Updated the English and Korean README download references and GitHub issue forms for the current release.

## Physical testing status (separate from CI)

No owner-PC physical verification of the final v0.5.1 release installers is recorded. The v0.5.0 release notes describe earlier owner-reported checks against baseline commits `ebd5725` and `1fc0b09`; those checks are not tests of the v0.5.1 release binaries.

- Android P0 G0-4 remains **BLOCKED (no connected device)**, and G0-5 remains **15 PENDING items**. Android uninstall/reinstall `localStorage`, packaged Tauri QR download/install, and the other outstanding P0 checks remain unrun.
- Product-template Windows installation and launch, Windows SmartScreen/SAC, and WebView2 owner-PC checks remain **unrun**.
- Linux distribution-specific launch checks and a VM without `libwebkit2gtk-4.1` remain **unrun**. Actual Windows DPI and window-size checks also remain pending.
- The earlier owner-reported passes do not change these pending states. CI results are automated checks, not physical-device verification.
