# c2a v0.4.5 (draft; not released)

## Highlights

- **Responsive header:** Removed the fixed-height layout that allowed the title, subtitle, and controls to overlap in narrow windows and at Windows display scaling settings.
- **Independent UI scale:** Added 50%, 75%, and 100% UI scale choices, separate from Android WebView pinch zoom. Web UI selection persists in `localStorage`; the desktop app persists it in `C2A_HOME/ui-scale` and synchronizes it with the WebView through an authenticated API.
- **Windows download completion notice:** A successful Tauri download reports its saved path. Failed and cancelled downloads both show “Download did not complete”; the Tauri download event does not expose a separate cancellation reason.
- **Legacy cleanup:** Removed the obsolete P2/P3 spike directories and spike-only tests after retaining the product regression tests and historical P3 evidence in regular project paths.
- **Version alignment:** Updated the product package and desktop manifests/lockfiles to v0.4.5.

## Owner-reported v0.4.0 install smoke

On 2026-12-19, the owner reported successfully downloading, installing, and launching the GitHub Release asset `c2a_0.4.0_x64-setup.exe` on a Windows 11 owner PC (**PASS — owner report**). The owner also reported that the header title and subtitle overlapped. This is distinct from CI and from physical testing performed in this environment.

## Local verification

- Full `pytest`: **554 passed**.
- `ruff check .`, `git diff --check`, and `cargo fmt --check --manifest-path desktop/src-tauri/Cargo.toml`: passed.
- Desktop Tauri Rust tests: **5 passed**; desktop-template Rust tests: **12 passed**.
- UI scale persistence, narrow/high-DPI header layout, language variants, and download notices have automated regression coverage. Rust/Tauri tests cover successful download notices with a path and the shared incomplete-download notice.
- GitHub Actions results will be recorded separately in Notion record #094 after the push. CI and automated checks do not constitute owner-PC physical verification.

## Remaining owner-PC / physical gates

- Android P0 G0-4/G0-5: **15 pending items**.
- Android app delete/reinstall `localStorage` behavior.
- Packaged Tauri-to-phone QR download/install end to end.
- Product-template Windows install/launch, SmartScreen/SAC, and WebView2.
- Linux launch in a VM without `libwebkit2gtk-4.1` and distro-specific Linux launch checks.
- Web UI `desktop_id` warning physical check, if it remains recorded.
- Verify the v0.4.5 header and persistent UI scale on the owner PC at Windows display scaling settings, after desktop-app restart, and in both UI languages; verify the Windows Tauri download notice and saved path in the packaged app.
- Android real-device checks also include gesture-free `mediaAutoplay` and default-off runtime behavior, second QR scan/replay rejection, unauthorized-device presentation, and cross-signing-key `UPDATE_INCOMPATIBLE` handling.

These checks remain **not run — pending owner-PC physical testing** where applicable. Release publication is deferred until the owner completes the physical checks. No tag or GitHub Release is part of this draft.

---

# c2a v0.4.5 (초안, 미발행)

## 주요 변경

- **반응형 헤더:** 좁은 창과 Windows 디스플레이 배율에서 제목·부제·컨트롤이 겹치게 만들던 고정 높이 레이아웃을 제거했습니다.
- **별도 UI 배율:** Android WebView 핀치 줌과 독립된 UI 50%·75%·100% 선택 기능을 추가했습니다. 웹 UI는 `localStorage`, 데스크톱 앱은 `C2A_HOME/ui-scale`에 저장하고 인증된 API로 WebView와 값을 동기화합니다.
- **Windows 다운로드 완료 안내:** Tauri 다운로드 성공 시 저장 경로를 알립니다. 실패와 취소는 Tauri 이벤트에서 취소 원인을 구분할 수 없어 “다운로드가 완료되지 않음”으로 함께 표시합니다.
- **레거시 정리:** 제품 회귀 테스트와 P3 과거 증거를 일반 프로젝트 경로에 보존한 뒤 사용하지 않는 P2/P3 spike 디렉터리와 spike 전용 테스트를 제거했습니다.
- **버전 정합성:** 제품 패키지 및 데스크톱 manifest/lockfile을 v0.4.5로 맞췄습니다.

## 소유자 보고 v0.4.0 설치 스모크

2026-12-19 소유자는 Windows 11 소유자 PC에서 GitHub Release asset `c2a_0.4.0_x64-setup.exe`를 다운로드·설치·실행한 결과가 성공했다고 보고했습니다(**PASS — 소유자 보고**). 헤더 제목과 부제목이 겹치는 문제도 함께 보고했습니다. 이 결과는 CI 및 이 환경에서 수행한 실기 검사와 구분됩니다.

## 로컬 검증

- 전체 `pytest`: **554 passed**.
- `ruff check .`, `git diff --check`, `cargo fmt --check --manifest-path desktop/src-tauri/Cargo.toml`: 통과.
- Desktop Tauri Rust 테스트: **5 passed**; desktop-template Rust 테스트: **12 passed**.
- UI 배율 저장, 좁은 창·고DPI 헤더 레이아웃, 언어별 화면, 다운로드 안내를 자동 회귀 테스트로 다룹니다. Rust/Tauri 테스트는 저장 경로가 있는 성공 안내와 실패·취소 공통 미완료 안내를 검사합니다.
- GitHub Actions 결과는 푸시 후 Notion 기록 #094에 별도로 남깁니다. CI와 자동 검사는 소유자 PC 실기 검증을 대신하지 않습니다.

## 남은 소유자 PC / 실기 게이트

- Android P0 G0-4/G0-5: **15개 항목 pending**.
- Android 앱 삭제·재설치 후 `localStorage` 동작.
- 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 전체 E2E.
- 제품 템플릿 Windows 설치·실행, SmartScreen/SAC, WebView2.
- `libwebkit2gtk-4.1`이 없는 VM에서 Linux 실행 및 배포판별 Linux 실행.
- 기록에 남아 있는 경우 웹 UI `desktop_id` 경고 실기 확인.
- 소유자 PC의 Windows DPI 배율·두 UI 언어·데스크톱 앱 재실행 후 UI 배율 유지, 패키징 앱의 다운로드 경로 안내를 확인합니다.
- Android 실기 확인에는 제스처 없는 `mediaAutoplay`와 기본값 false 동작, QR 두 번째 스캔/재사용 거부, unauthorized 기기 표시, 다른 서명 키의 `UPDATE_INCOMPATIBLE` 대응도 남아 있습니다.

해당 검사는 적용되는 항목에 대해 **미실행 — 소유자 PC 실기 대기** 상태입니다. 릴리스 발행은 소유자가 실기 검사를 마칠 때까지 보류합니다. 이 초안에서는 태그나 GitHub Release를 만들지 않습니다.
