# c2a v0.4.5

## Highlights

- **Responsive header:** Removed the fixed-height layout that allowed the title, subtitle, and controls to overlap in narrow windows and at Windows display scaling settings.
- **Independent UI scale:** Added 50%, 75%, and 100% UI scale choices, separate from Android WebView pinch zoom. Web UI selection persists in `localStorage`; the desktop app persists it in `C2A_HOME/ui-scale` and synchronizes it with the WebView through an authenticated API.
- **Windows download completion notice:** A successful Tauri download reports its saved path. Failed and cancelled downloads both show “Download did not complete”; the Tauri download event does not expose a separate cancellation reason.
- **Legacy cleanup:** Removed the obsolete P2/P3 spike directories and spike-only tests after retaining the product regression tests and historical P3 evidence in regular project paths.
- **Version alignment:** Updated the product package and desktop manifests/lockfiles to v0.4.5.

## Owner-reported v0.4.0 install smoke

On 2026-12-19, the owner reported successfully downloading, installing, and launching the GitHub Release asset `c2a_0.4.0_x64-setup.exe` on a Windows 11 owner PC (**PASS — owner report**). The owner also reported that the header title and subtitle overlapped. This is distinct from CI and from physical testing performed in this environment.

## Owner-reported v0.4.5 web UI smoke (2026-12-20)

On the Windows 11 owner PC, the owner reported that the `Canvas HTML → Android APK` header and subtitle no longer overlap in Korean or English, the web UI scale choices of 50% / 75% / 100% survive browser refresh, and the web UI `desktop_id` warning appears in both languages (**PASS — owner report**, base commit `3fc2cdac492dc6cf6740450ed42fc7b5a7d498f9`). These results cover the web UI only; they do not verify the main desktop app after restart or its Tauri download notifications.

## Owner-reported v0.4.5 desktop installer smoke (2026-12-20)

On a Windows 11 owner PC, the owner reported that the 50% / 75% / 100% UI scale choices persisted after fully exiting and relaunching the installed app, and that the desktop-export download completion notice appeared and the saved file was verified (**PASS — owner report**). Installer: `c2a_0.4.5_x64-setup.exe`; Desktop release run: `50512923244`. Download-cancellation notification remains **PENDING** because the current UI has no cancel control. This owner-reported physical test is distinct from CI.

## Local verification

- Full `pytest`: **554 passed**.
- `ruff check .`, `git diff --check`, and `cargo fmt --check --manifest-path desktop/src-tauri/Cargo.toml`: passed.
- Desktop Tauri Rust tests: **5 passed**; desktop-template Rust tests: **12 passed**.
- UI scale persistence, narrow/high-DPI header layout, language variants, and download notices have automated regression coverage. Rust/Tauri tests cover successful download notices with a path and the shared incomplete-download notice.
- GitHub Actions results and release assets for this publication are recorded in Notion record #097. CI and automated checks do not constitute owner-PC physical verification.

## Remaining owner-PC / physical gates

- Android P0 G0-4/G0-5: **15 pending items**.
- Android app delete/reinstall `localStorage` behavior.
- Packaged Tauri-to-phone QR download/install end to end.
- Product-template Windows install/launch, SmartScreen/SAC, and WebView2.
- Linux launch in a VM without `libwebkit2gtk-4.1` and distro-specific Linux launch checks.
- Main Tauri desktop app (`desktop/`): download completion notice and saved file — **PASS, owner report**; UI scale 50% / 75% / 100% surviving full app exit and relaunch — **PASS, owner report**. Tested on Windows 11 using `c2a_0.4.5_x64-setup.exe` from run `50512923244`.
- Download-cancellation notification — **PENDING** because the current UI has no download-cancel control; there is no user-triggered cancel route to exercise.
- Actual Windows display-DPI/window-size header checks and Linux supported-distro launch — **PENDING**.
- Web UI header overlap (Korean/English), web UI scale after browser refresh (50% / 75% / 100%), and web UI `desktop_id` warning (Korean/English) — **PASS, owner report**; this does not cover desktop-app relaunch.
- Android real-device checks also include gesture-free `mediaAutoplay` and default-off runtime behavior, second QR scan/replay rejection, unauthorized-device presentation, and cross-signing-key `UPDATE_INCOMPATIBLE` handling.

The checks above remain **not run — pending owner-PC physical testing** where applicable. The two desktop installer results are owner-reported physical checks; outstanding Linux, SmartScreen/SAC, WebView2, Android, DPI, and other listed checks retain their prior pending or unrun status.

The `ci.yml` Windows artifact is `p2-desktop-template-windows-x64` (`c2a-desktop.exe`, `manifest.json`, `SHA256SUMS.txt`), not a `setup.exe` and not the main `desktop/` app. The `release-desktop.yml` workflow also supports `workflow_dispatch` as well as `v*` tag pushes: a manual run builds the `c2a-release-Windows` artifact including the NSIS installer, while its GitHub Release publish job is tag-only. The owner-PC guide in Notion #095 uses a local Windows source build for the main Tauri app and requires neither a tag nor a release.

---

# c2a v0.4.5

## 주요 변경

- **반응형 헤더:** 좁은 창과 Windows 디스플레이 배율에서 제목·부제·컨트롤이 겹치게 만들던 고정 높이 레이아웃을 제거했습니다.
- **별도 UI 배율:** Android WebView 핀치 줌과 독립된 UI 50%·75%·100% 선택 기능을 추가했습니다. 웹 UI는 `localStorage`, 데스크톱 앱은 `C2A_HOME/ui-scale`에 저장하고 인증된 API로 WebView와 값을 동기화합니다.
- **Windows 다운로드 완료 안내:** Tauri 다운로드 성공 시 저장 경로를 알립니다. 실패와 취소는 Tauri 이벤트에서 취소 원인을 구분할 수 없어 “다운로드가 완료되지 않음”으로 함께 표시합니다.
- **레거시 정리:** 제품 회귀 테스트와 P3 과거 증거를 일반 프로젝트 경로에 보존한 뒤 사용하지 않는 P2/P3 spike 디렉터리와 spike 전용 테스트를 제거했습니다.
- **버전 정합성:** 제품 패키지 및 데스크톱 manifest/lockfile을 v0.4.5로 맞췄습니다.

## 소유자 보고 v0.4.0 설치 스모크

2026-12-19 소유자는 Windows 11 소유자 PC에서 GitHub Release asset `c2a_0.4.0_x64-setup.exe`를 다운로드·설치·실행한 결과가 성공했다고 보고했습니다(**PASS — 소유자 보고**). 헤더 제목과 부제목이 겹치는 문제도 함께 보고했습니다. 이 결과는 CI 및 이 환경에서 수행한 실기 검사와 구분됩니다.

## 소유자 보고 v0.4.5 웹 UI 실기 (2026-12-20)

Windows 11 소유자 PC에서 `Canvas HTML → Android APK` 헤더와 부제목의 겹침이 한국어·영어 모두 해소됐고, 웹 UI 배율 50% / 75% / 100%가 브라우저 새로고침 후 유지되며, 웹 UI `desktop_id` 경고가 두 언어에서 표시됐다고 보고했습니다(**PASS — 소유자 보고**, 기준 커밋 `3fc2cdac492dc6cf6740450ed42fc7b5a7d498f9`). 이 결과는 웹 UI에 한정되며 메인 데스크톱 앱 재실행이나 Tauri 다운로드 안내를 검증한 것은 아닙니다.

## 소유자 보고 v0.4.5 데스크톱 설치본 실기 (2026-12-20)

Windows 11 소유자 PC에서 설치한 `c2a_0.4.5_x64-setup.exe`의 UI 배율 50% / 75% / 100%가 앱 완전 종료·재실행 후에도 유지되고, 데스크톱 내보내기 다운로드 완료 안내가 표시되며 저장 파일이 확인됐다고 보고했습니다(**PASS — 소유자 보고**). Desktop release run은 `50512923244`입니다. 다운로드 취소 안내는 현재 UI에 취소 조작이 없어 **PENDING**입니다. 이 소유자 보고 실기는 CI와 구분됩니다.

## 로컬 검증

- 전체 `pytest`: **554 passed**.
- `ruff check .`, `git diff --check`, `cargo fmt --check --manifest-path desktop/src-tauri/Cargo.toml`: 통과.
- Desktop Tauri Rust tests: **5 passed**; desktop-template Rust tests: **12 passed**.
- UI 배율 저장, 좁은 창·고DPI 헤더 레이아웃, 언어별 화면, 다운로드 안내를 자동 회귀 테스트로 다룹니다. Rust/Tauri 테스트는 저장 경로가 있는 성공 안내와 실패·취소 공통 미완료 안내를 검사합니다.
- 이번 릴리스의 GitHub Actions 결과와 자산은 Notion 기록 #097에 남깁니다. CI와 자동 검사는 소유자 PC 실기 검증을 대신하지 않습니다.

## 남은 소유자 PC / 실기 게이트

- Android P0 G0-4/G0-5: **15개 항목 pending**.
- Android 앱 삭제·재설치 후 `localStorage` 동작.
- 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 전체 E2E.
- 제품 템플릿 Windows 설치·실행, SmartScreen/SAC, WebView2.
- `libwebkit2gtk-4.1`이 없는 VM에서 Linux 실행 및 배포판별 Linux 실행.
- 메인 Tauri 앱(`desktop/`) 다운로드 완료 안내 및 저장 파일: **PASS — 소유자 보고**. UI 배율 50% / 75% / 100%의 앱 완전 종료·재실행 후 유지: **PASS — 소유자 보고**. Windows 11에서 run `50512923244`의 `c2a_0.4.5_x64-setup.exe`로 확인했습니다.
- 다운로드 취소 안내: **PENDING**. 현재 앱 UI에 다운로드 취소 조작이 없어 취소를 시작해 안내를 확인할 경로가 없습니다.
- 실제 Windows DPI·창 크기별 헤더와 Linux 지원 배포판 실행: **PENDING**.
- 웹 UI 헤더 겹침 해소(한국어·영어), 웹 UI 50% / 75% / 100% 배율 새로고침 유지, `desktop_id` 경고(한국어·영어): **PASS — 2026-12-20 소유자 보고**. 이 PASS는 데스크톱 앱 재실행 검증을 포함하지 않습니다.
- Android 실기 확인에는 제스처 없는 `mediaAutoplay`와 기본값 false 동작, QR 두 번째 스캔/재사용 거부, unauthorized 기기 표시, 다른 서명 키의 `UPDATE_INCOMPATIBLE` 대응도 남아 있습니다.

해당 검사는 적용되는 항목에 대해 **미실행 — 소유자 PC 실기 대기** 상태입니다. 위 데스크톱 설치본 실기 2건은 소유자 보고 기준 PASS이며, 나머지 미실행·PENDING 항목은 그대로 유지합니다.

현재 `ci.yml`의 Windows 아티팩트는 `p2-desktop-template-windows-x64`이며 내부 파일은 `c2a-desktop.exe`, `manifest.json`, `SHA256SUMS.txt`입니다. `setup.exe`가 아니고 메인 `desktop/` 앱도 아닙니다. `release-desktop.yml`은 `v*` 태그뿐 아니라 `workflow_dispatch`도 지원하므로 수동 실행 시 `c2a-release-Windows` 인스톨러 아티팩트를 만들 수 있고, GitHub Release 게시 job만 태그에 한정됩니다. 메인 Tauri 앱 실기 가이드는 태그·릴리스가 필요 없는 Notion #095의 로컬 Windows 소스 빌드 절차를 따릅니다.
