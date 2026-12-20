# c2a v0.5.0

## Highlights

- **Google Fonts offline bundling:** Google Fonts CSS and `.woff2` resources can be collected into the offline bundle, with a dedicated budget of up to 512 requests, 10 MiB per font resource, and 100 MiB total. Choose `strict` to require complete font bundling or `warn-fallback` to continue with a warning and fallback when a font cannot be bundled.
- **Desktop widget windows:** Desktop exports can request `transparent`, `always_on_top`, and `frameless` window modes.
- **Static ESM graph bundling:** Module scripts, import maps, static imports/re-exports, and literal dynamic imports are resolved into local assets. Relative module paths use the final response URL after redirects. Graph cycles and depth/request/byte limits are reported; computed or unresolved specifiers and security-policy violations fail closed. Duplicate React instances are detected rather than silently bundled.
- **Clearer offline-bundle failures:** E0201 now surfaces the leading unresolved URLs and reasons plus exceeded limits in CLI and web build logs. Import-map-mapped bare and prefix specifiers are no longer mistaken for local multi-file references.

## Owner-reported physical checks (separate from CI)

These are owner-reported checks against the listed baseline commits, not tests of the final v0.5.0 release installers:

- **Baseline `ebd5725`:** On Windows 11, a desktop widget export using `transparent + always_on_top + frameless` displayed without a border; drag movement, close, and relaunch passed. On Android, an APK built with Google Fonts in `strict` mode included 126 assets, and Noto Sans KR rendered on first launch in airplane mode.
- **Baseline `1fc0b09`:** The owner reported offline ESM execution in Android airplane mode and in a Windows desktop export, plus fail-closed blocking of `import.meta.resolve`.

## Remaining owner-PC / physical gates

- Android P0 G0-4 remains **BLOCKED (no connected device)**; G0-5 remains **15 PENDING items**.
- Still pending or unrun: Android delete/reinstall `localStorage` behavior; packaged Tauri-to-phone QR download/install; gesture-free `mediaAutoplay` and default-off runtime checks; QR replay rejection; unauthorized-device presentation; and cross-signing-key `UPDATE_INCOMPATIBLE` handling.
- Product-template Windows install/launch, SmartScreen/SAC, and WebView2 checks remain unrun. Linux launch checks on supported distributions and a VM without `libwebkit2gtk-4.1`, plus actual Windows DPI/window-size checks, also remain pending.
- Download-cancellation notice remains **PENDING** because the current UI has no cancel control.
- The owner-reported PASS results above do not change these pending items and do not constitute CI or release-installer verification.

## Local verification

- `uv lock --check`: passed.
- `pytest`: **608 passed, 8 skipped**.
- `ruff check .`: passed.
- `cargo fmt --check`, `cargo check --locked`, and `cargo test --locked` for `desktop/src-tauri`: passed; **5 tests**.
- The same Cargo formatting/check/test commands for `desktop-template`: passed; **15 tests** (12 library, 3 binary).
- `git diff --check`: passed.

---

## 주요 변경

- **Google Fonts 오프라인 번들링:** Google Fonts CSS와 `.woff2` 자산을 오프라인 번들에 포함합니다. 전용 예산은 요청 최대 512건, 폰트 자산당 10 MiB, 전체 100 MiB입니다. `strict`는 폰트 전체 번들링이 불가능하면 실패하고, `warn-fallback`은 경고와 대체 글꼴 사용으로 계속 진행합니다.
- **데스크톱 위젯 창:** 데스크톱 내보내기에서 `transparent`, `always_on_top`, `frameless` 창 모드를 설정할 수 있습니다.
- **정적 ESM 그래프 번들링:** module script, importmap, 정적 import/re-export, 문자열 리터럴 dynamic import를 로컬 자산으로 해석·번들링합니다. 리다이렉트가 있으면 최종 응답 URL을 기준으로 상대 경로를 풉니다. 순환 그래프와 깊이·요청·바이트 한도를 보고하며, 계산형·미해결 specifier와 보안 정책 위반은 fail-closed로 차단합니다. 중복 React 인스턴스는 조용히 번들링하지 않고 탐지합니다.
- **오프라인 번들 오류 원인 표시:** E0201 로그에 우선순위가 높은 미해결 URL·실패 사유와 초과 한도를 표시합니다. importmap에서 매핑된 bare/prefix specifier가 로컬 다중 파일 참조로 잘못 판정되지 않도록 했습니다.

## 소유자 보고 실기 (CI와 별도)

아래 결과는 기준 커밋에 대한 소유자 보고이며, 최종 v0.5.0 릴리스 설치본을 확인한 결과가 아닙니다.

- **기준 `ebd5725`:** Windows 11에서 `transparent + always_on_top + frameless` 데스크톱 위젯이 테두리 없이 표시되고 드래그 이동·닫기·재실행이 통과했습니다. Android에서는 Google Fonts를 `strict`로 번들링한 APK에 자산 126개가 포함됐으며, 비행기 모드 첫 실행에서 Noto Sans KR이 표시됐습니다.
- **기준 `1fc0b09`:** Android 비행기 모드에서 오프라인 ESM 실행, Windows 데스크톱 내보내기에서 오프라인 ESM 실행, `import.meta.resolve` fail-closed 차단을 소유자가 통과로 보고했습니다.

## 남은 소유자 PC / 실기 게이트

- Android P0 G0-4는 연결 기기가 없어 **BLOCKED**, G0-5는 **15개 항목 PENDING**입니다.
- Android 앱 삭제·재설치 후 `localStorage`, 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치, 제스처 없는 `mediaAutoplay` 및 기본값 false 런타임 확인, QR 재사용 차단, unauthorized 기기 표시, 다른 서명 키의 `UPDATE_INCOMPATIBLE` 대응은 계속 미실행 또는 PENDING입니다.
- 제품 템플릿의 Windows 설치·실행, SmartScreen/SAC, WebView2 실기는 미실행입니다. 지원 Linux 배포판과 `libwebkit2gtk-4.1`이 없는 VM에서의 실행, 실제 Windows DPI·창 크기 확인도 남아 있습니다.
- 다운로드 취소 안내는 현재 UI에 취소 조작이 없어 **PENDING**입니다.
- 위 소유자 보고 PASS는 잔여 PENDING을 바꾸지 않으며 CI 또는 릴리스 설치본 검증과 구분됩니다.

## 로컬 검증

- `uv lock --check`: 통과.
- `pytest`: **608 passed, 8 skipped**.
- `ruff check .`: 통과.
- `desktop/src-tauri`의 `cargo fmt --check`, `cargo check --locked`, `cargo test --locked`: 통과, 테스트 **5건**.
- `desktop-template`에서 같은 Cargo 형식·검사·테스트 명령: 통과, 테스트 **15건**(library 12건, binary 3건).
- `git diff --check`: 통과.
