# Known limitations (c2a v0.2)

These notes describe current behavior, not a promise that every warning predicts runtime failure. Source and test links are included beside each area. The 2026-12-15 Windows + Samsung SM-S942N results below are owner-reported; the still-pending P0 checks remain pending in the [device test log](device-test-log.md).

## 1. App identity, profiles, and signing keys

A selected profile locks the package ID on this computer. The HTML sidecar carries the profile ID, package ID, display name, and allowlisted non-sensitive build options; it does **not** carry a signing key, private key, password, token, or certificate secret. Changing the HTML title and rebuilding with the same profile keeps the app identity on this computer. The owner also reported that a title-change update kept the same installed app and its data on the test phone ([profile implementation](../cli/c2a/profiles.py), [build implementation](../cli/c2a/build.py), [profile/build tests](../tests/test_p2_build.py), [sidecar tests](../tests/test_p2_profiles.py), [owner-reported P2 result](device-test-log.md)).

A sidecar is not a portable signing-key backup. On another computer, a new key cannot update an installation signed by the original key; Android reports `UPDATE_INCOMPATIBLE`. c2a does not automatically uninstall the old app. Removing it can delete its data. If the registry and sidecar are both lost and no exact local state/certificate match is available for confirmed recovery, c2a cannot recreate the original signing identity. Key backup and cross-computer continuity are outside v0.2 ([key handling](../cli/c2a/state.py), [ADB error handling](../cli/c2a/adb.py), [profile recovery](../cli/c2a/profiles.py), [install tests](../tests/test_adb.py)).

## 2. App removal and WebView localStorage

Android removes app-specific storage files when an app is uninstalled ([Android app-specific storage documentation](https://developer.android.com/training/data-storage/app-specific)). c2a does not export, back up, or migrate an HTML app's WebView `localStorage`. The exact WebView `localStorage` uninstall/reinstall behavior has **not** been validated for this project, so treat app state as at risk and export important user data before uninstalling or clearing app data. The P0 localStorage persistence check remains `PENDING`; the owner-reported P2 test covers an in-place title-change update, not uninstall/reinstall ([device test log](device-test-log.md)).

## 3. Temporary LAN QR delivery

Phone sharing is opt-in and serves only the completed APK over a temporary plain-HTTP listener. The bearer token expires after **10 minutes** and permits **1 completed download**. Anyone on the same Wi-Fi who obtains the QR code or link may download first. A firewall may need to allow c2a on a private network; guest Wi-Fi or AP/client isolation can prevent the phone reaching the computer. QR delivery is not encrypted or a device-authentication mechanism. The owner reported a successful same-Wi-Fi QR download and install on Windows + Samsung SM-S942N on 2026-12-15, with no firewall block on that setup ([share implementation](../cli/c2a/web/share.py), [share/API tests](../tests/test_web_share.py), [browser test](../tests/test_p3_playwright.py), [owner-reported P3 result](device-test-log.md)).

## 4. ADB installation and host setup

ADB discovery and install are USB-only. Wireless ADB and logcat collection/streaming are not supported. Unauthorized devices appear as needing USB-debugging approval; offline devices cannot be selected for install. ADB availability and USB-driver behavior depend on the host operating system and device. The optional managed Platform-Tools download requires explicit license/source consent; an existing system ADB can be used without that download. The owner reported managed ADB consent/download, device selection, build, install, and launch passing on Windows + Samsung SM-S942N on 2026-12-15 ([ADB implementation](../cli/c2a/adb.py), [toolchain implementation](../cli/c2a/toolchain.py), [ADB/toolchain tests](../tests/test_adb.py), [owner-reported P5 result](device-test-log.md)).

## 5. Input files and network-dependent resources

The build input is **1 standalone HTML file**; folders and ZIP projects are not imported as a project bundle. Relative file references can be reported as `MULTI_FILE` and may require the explicit multi-file option; referenced files are not made self-contained automatically. External CDN resources remain external, so an app that depends on a CDN cannot load those resources while offline. `CDN_DEPENDENCE` recognizes a set of known CDN hosts; it is an inspection warning, not an offline cache or availability check ([build path](../cli/c2a/build.py), [inspect implementation](../cli/c2a/analyze.py), [inspect tests](../tests/test_analyze.py), [v0.3 scope](v0.2-spec.md)).

## 6. Inspect warning codes and evidence

Warnings are heuristics over the supplied HTML and scripts. Detection does not prove that a feature will fail or that a remote service is reachable. Rows below follow the order emitted by `analyze.py`. **Direct warning-code assertions are absent for 5 codes**: `CANVAS_ONLY_API`, `MEDIA_NO_SEEK`, `SERVICE_WORKER`, `BIG_DATA_URI`, and `REACT_19_API_ON_18`; their current detection is source-backed but lacks a dedicated direct warning assertion in `test_analyze.py`.

| Code | Current detection | Evidence |
|---|---|---|
| `CLEARTEXT_CDN` | Reports detected `http://` references after redaction; it does not mean every HTTP host is a CDN. | [analyze.py](../cli/c2a/analyze.py), [reference tests](../tests/test_analyze.py) |
| `MULTI_FILE` | Detects relative references in markup, CSS, and script/module loading. Without the explicit allow option, a hard relative reference can stop the build. | [analyze.py](../cli/c2a/analyze.py), [multi-file tests](../tests/test_analyze.py) |
| `CANVAS_ONLY_API` | Detects selected Google/Gemini API markers such as `window.gemini` and Google generative-language endpoints. No direct warning-code assertion is present. | [analyze.py](../cli/c2a/analyze.py), [test file with no direct assertion](../tests/test_analyze.py) |
| `CDN_DEPENDENCE` | Flags recognized external script, stylesheet, module-preload, or script/style preload resources; executable resources receive higher confidence than stylesheet-only resources. | [analyze.py](../cli/c2a/analyze.py), [CDN tests](../tests/test_analyze.py) |
| `KEYBOARD_ONLY` | Requires keyboard input signals, an interactive surface, and no detected pointer signal; explicit keyboard-only guidance raises confidence. | [analyze.py](../cli/c2a/analyze.py), [keyboard tests](../tests/test_analyze.py) |
| `API_KEY_EMBEDDED` | Detects provider-shaped embedded key values and redacts matched secrets from warning details/reports. Inspection cannot make a client-side key secret. | [analyze.py](../cli/c2a/analyze.py), [key-redaction tests](../tests/test_analyze.py) |
| `API_KEY_PLACEHOLDER` | Distinguishes recognized placeholder values from embedded provider keys; it does not validate that a placeholder will be replaced at runtime. | [analyze.py](../cli/c2a/analyze.py), [API-key tests](../tests/test_analyze.py) |
| `API_KEY_PROMPT` | Flags provider-specific code or inputs that appear to request an API key; generic parameterized coverage exists, but no separate focused test is named for this code. | [analyze.py](../cli/c2a/analyze.py), [API-key tests](../tests/test_analyze.py) |
| `WIDE_LAYOUT` | Reports detected wide CSS/Tailwind widths; `.container max-width` is reported only at **1024px or more**. At most **5** width values are listed. | [analyze.py](../cli/c2a/analyze.py), [1024px and width tests](../tests/test_analyze.py) |
| `MEDIA_NO_SEEK` | Any actual `<audio>` or `<video>` tag triggers this warning; the detector does not test seeking behavior. No direct warning-code assertion is present. | [analyze.py](../cli/c2a/analyze.py), [media tests](../tests/test_analyze.py) |
| `MEDIA_AUTOPLAY` | Requires an actual `<audio autoplay>` or `<video autoplay>` attribute; the UI suggestion is not applied automatically. | [analyze.py](../cli/c2a/analyze.py), [autoplay tests](../tests/test_analyze.py), [web suggestion test](../tests/test_p4_playwright.py) |
| `SERVICE_WORKER` | Searches script text for service-worker and selected Worker/SharedWorker markers. No direct warning-code assertion is present. | [analyze.py](../cli/c2a/analyze.py), [test file with no direct assertion](../tests/test_analyze.py) |
| `BIG_DATA_URI` | Detects a `data:` sequence followed by at least **100,000 characters**; this is a character-count heuristic, not a decoded-byte measurement. No direct warning-code assertion is present. | [analyze.py](../cli/c2a/analyze.py), [test file with no direct assertion](../tests/test_analyze.py) |
| `REACT_19_API_ON_18` | Detects selected React 19 URL/API markers, including `use()` and `useOptimistic()`. No direct warning-code assertion is present. | [analyze.py](../cli/c2a/analyze.py), [React tests without a direct assertion for this code](../tests/test_analyze.py) |

## 7. Screen and media options

`keepScreenOn` and `mediaAutoplay` are opt-in and default to `false`. Keeping the display awake can use more battery. Allowing media autoplay can start playback, including sound. The owner reported the screen staying on with `keepScreenOn` enabled and a 15-second screen timeout on 2026-12-15; that report does not test autoplay behavior ([shell implementation](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt), [P4 tests](../tests/test_p4_playwright.py), [owner-reported result](device-test-log.md)).

## 8. Settings intentionally not opened

v0.2 does not expose `overscroll`, `longPress`, `backExitMode`, or `externalLinks` controls. It also does not open cleartext exceptions, mixed content, file/universal access, WebView debugging, or expanded JavaScript-bridge exposure as build options. The P4 specification explicitly limits the opened flags to `keepScreenOn` and `mediaAutoplay` ([P4 specification](v0.2-spec.md), [build options](../cli/c2a/build.py), [WebView shell](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt)).

## 9. Verification record

The owner reported the P2 profile update, P3 same-Wi-Fi QR flow, P4 `keepScreenOn`, and P5 Windows ADB build/install/launch gates passing on 2026-12-15 with a Samsung SM-S942N. These are recorded as owner-reported results, not independently captured screenshots or logs. P0 device checks remain `PENDING` ([device test log](device-test-log.md)).