# c2a P0 실기 테스트 기록

**상태:** 테스트 APK 준비 완료 · 실기 미실행 · G0-4 `BLOCKED (연결 기기 없음)` · G0-5 `PENDING`

**실행 정보**

- 기기 모델: ____________________
- Android 버전: ____________________
- Android System WebView 버전: ____________________
- 테스트 날짜/담당: ____________________
- 설치 순서: `c2a-p0-diag.apk` → `c2a-p0-immersive-lock.apk`
- 두 APK는 같은 `applicationId`와 개발 테스트 서명을 사용하므로 한 기기에는 한 번에 하나씩 설치된다. 두 번째 APK를 설치하면 첫 번째 앱이 교체된다.
- 결과는 실제 기기에서 확인한 뒤에만 `PASS` 또는 `FAIL`로 바꾸고, 증적 경로·링크를 남긴다. 아직 수행하지 않은 항목은 `PENDING`으로 둔다.

| # | 대상 APK | 확인 항목 | 결과 | 증적(파일/링크) | 메모 |
|---:|---|---|---|---|---|
| 1 | `c2a-p0-diag.apk` | 설치·실행 후 화면의 `location.origin`이 `https://appassets.androidplatform.net`이고 `isSecureContext`가 `true`인지 확인 | PENDING |  |  |
| 2 | `c2a-p0-diag.apk` | `safe=pad`: 노치/상태 표시줄 아래에서 페이지 상단 콘텐츠가 가려지지 않는지 확인 | PENDING |  |  |
| 3 | `c2a-p0-diag.apk` | localStorage 값을 저장하고 앱 강제 종료 후 재실행해 같은 값이 남는지 확인 | PENDING |  |  |
| 4 | `c2a-p0-diag.apk` | `canvas.getImageData()` 실행 결과가 픽셀 값으로 표시되고 예외가 없는지 확인 | PENDING |  |  |
| 5 | `c2a-p0-diag.apk` | `alert` 버튼이 네이티브 다이얼로그를 표시하는지 확인 | PENDING |  |  |
| 6 | `c2a-p0-diag.apk` | `confirm`의 확인/취소 결과가 각각 화면에 표시되는지 확인 | PENDING |  |  |
| 7 | `c2a-p0-diag.apk` | `prompt` 입력값과 취소 결과가 화면에 표시되는지 확인 | PENDING |  |  |
| 8 | `c2a-p0-diag.apk` | `blob:` 파일 저장 버튼으로 파일이 `Downloads/c2a/`에 생성되고 열리는지 확인 | PENDING |  |  |
| 9 | `c2a-p0-diag.apk` | `<input type="file">`를 눌러 파일 선택기가 열리고 선택한 파일명이 표시되는지 확인 | PENDING |  |  |
| 10 | `c2a-p0-diag.apk` | 외부 HTTPS 링크가 앱 WebView 안에 갇히지 않고 Custom Tab/외부 브라우저로 열리는지 확인 | PENDING |  |  |
| 11 | `c2a-p0-diag.apk` | 없는 asset 경로 `fetch`가 `404`를 반환하고 오류 본문이 비어 있는지 확인 | PENDING |  |  |
| 12 | `c2a-p0-diag.apk` | `zoom=free`: 입력칸에 포커스했을 때 키보드가 입력을 가리지 않고, 화면이 이중 축소되지 않으며 핀치 줌이 되는지 확인 | PENDING |  |  |
| 13 | `c2a-p0-immersive-lock.apk` | `safe=immersive`: 화면의 `--c2a-inset-top` 및 `--c2a-inset-bottom` 값이 기기의 시스템 바 인셋에 맞게 주입되는지 확인 | PENDING |  |  |
| 14 | `c2a-p0-immersive-lock.apk` | 입력칸에 포커스/해제할 때 `--c2a-inset-ime` 값과 콘텐츠 이동이 키보드 표시 상태에 맞게 변하는지 확인 | PENDING |  |  |
| 15 | `c2a-p0-immersive-lock.apk` | `zoom=lock` 핀치 확대가 차단되고, 시스템 다크 모드에서도 `dark=off` 페이지가 반전되지 않으며 `#1E3A8A` 배경과 흰 상태바 아이콘의 대비가 확인되는지 점검 | PENDING |  |  |

## 미완료·다음 조치

- 연결된 Android 기기가 없어 G0-4와 위 G0-5 실기 항목은 실행하지 않았다. 모든 결과를 `PENDING`으로 유지한다.
- 실제 설치·터치 테스트 후 항목별 결과와 logcat/화면 증적을 기록한다.

## P2-4 보완 실기 결과 — 02·07 (2026-12-13, 소유자 보고)

- 출처: 소유자가 직접 보고한 실기 결과. 아래 항목은 외부 로그·화면 캡처를 대조한 결과가 아니라 소유자 보고로 기록한다.
- 실기 통과: `02_APK`와 `07_APK` 동시 설치.
- 가계부 상호작용 통과: `<dialog>` 열린 상태에서 뒤로가기, CSV 복사, 지출 추가, 종료 토스트 표시.
- 이 기록은 위에 있는 P0 항목의 `PENDING` 상태를 변경하지 않으며, 보고된 항목 외의 실기 동작이나 기기·OS/WebView 세부 정보는 주장하지 않는다.
- G2-1 R6 LAN 실접속: **OPEN — 사용자 로컬 실측 대기** (현재 VM 환경에서는 LAN 실기 접속을 확인하지 않음).
- G2-3 최신 One UI 화면 증거: **OPEN** (이번 실기 보고는 One UI 화면 증거를 포함하지 않음).

## P2–P5 실기 게이트 — Windows + Samsung SM-S942N (2026-12-15, 소유자 보고)

- 출처: 소유자가 보고한 실기 결과. 아래 항목은 별도 로그나 화면 캡처를 대조한 결과가 아니라 소유자 보고에 근거한다.
- P5 ADB: 관리형 ADB 라이선스 동의 및 다운로드, 기기 목록 표시, 기기 선택, 빌드·설치·실행까지 통과. Windows ADB에 `usb:` 필드가 없어 목록에서 누락되던 문제는 #066 수정 후 재게이트에서 통과했다.
- P2 프로필 잠금: 프로필 선택 후 제목을 변경해 덮어 설치했고, 같은 앱으로 업데이트되며 데이터가 유지되는 것을 확인했다.
- P3 LAN QR: 같은 Wi-Fi에서 QR 스캔, APK 다운로드, 설치까지 통과했으며 Windows 방화벽 차단은 발생하지 않았다.
- P4 셸 플래그: `keepScreenOn`을 켠 빌드가 화면 꺼짐 15초 설정에서도 화면을 유지했다.
- 위 네 게이트는 소유자 보고 기준 **PASS**다. 이 기록은 위의 P0 G0-4/G0-5 `PENDING` 항목을 변경하지 않는다.

## v0.3.0 안정화 실기 상태

2026-12-15 Windows + Samsung SM-S942N 결과는 소유자 보고 기준으로 P2 프로필 제목 변경 업데이트·데이터 유지, P3 같은 Wi-Fi QR 다운로드·설치, P4 `keepScreenOn`(화면 꺼짐 15초), P5 관리형 ADB 동의·다운로드·기기 선택·빌드·설치·실행이 통과했다. 별도 로그나 화면 캡처는 제공되지 않았다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| P2 프로필 업데이트 및 데이터 유지 | PASS — 소유자 보고 | 2026-12-15, Windows + Samsung SM-S942N |
| P3 같은 Wi-Fi QR 다운로드·설치 | PASS — 소유자 보고 | 2026-12-15, Windows + Samsung SM-S942N |
| P4 `keepScreenOn` | PASS — 소유자 보고 | 화면 꺼짐 15초 설정에서 유지 |
| P5 관리형 ADB·기기 선택·빌드·설치·실행 | PASS — 소유자 보고 | 2026-12-15, Windows + Samsung SM-S942N |
| Windows 릴리스 인스톨러 설치·실행·삭제 스모크 | 미실행 | 실기 확인 필요 |
| WebView `localStorage` 삭제·재설치 동작 | 미실행 | P0 지속성 항목도 `PENDING` |
| 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 E2E | 미실행 | 별도 실기 E2E 필요 |

이 요약은 앞선 P2–P5 소유자 보고를 정리하며, P0 G0-4/G0-5 실기 상태를 변경하지 않는다. P0 항목은 계속 `PENDING`이고, G0-4는 연결 기기가 없어 `BLOCKED`다.

## v0.3.0 보완 실기 게이트 — 2026-12-16 (소유자 보고)

환경은 Windows + Samsung SM-S942N이다. 아래 결과는 소유자 보고이며 별도 로그나 화면 캡처를 대조한 결과가 아니다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| ZIP/폴더 프로젝트 진입 제안·빌드·QR 설치 및 휴대폰 CSS/JS/SVG 리소스 동작 | PASS — 소유자 보고 | 2026-12-16, Windows + Samsung SM-S942N |
| Android 가상 D패드 실기 터치(이동·Space 동작·키 고착 없음) | PASS — 소유자 보고 | 2026-12-16, Windows + Samsung SM-S942N |
| 새 앱 및 `[APK 만들기]` 완료 직후 `[빌드 및 설치]` 정상 동작 | PASS — 소유자 보고 | 2026-12-16, Windows + Samsung SM-S942N |

이 보완 결과는 위 표의 미실행 세 항목(Windows 릴리스 인스톨러 설치·실행·삭제 스모크, WebView `localStorage` 삭제·재설치, 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 E2E)과 P0 G0-4/G0-5 상태를 변경하지 않는다.

## P2 Windows 11 제품 실기 재게이트 — 2026-12-17 (소유자 보고)

- 환경: Windows 11 소유자 PC, 커밋 `ef2cec9b191a3650be8ed5f3f5c4b42ddec3762a`; `c2a-desktop.exe` SHA-256 `c9a62e6a4ba3e180aac3e3e58522d3f09eb732842d14c3dc82a6c9d453bb8bd8`.
- 픽스처: `fixtures/05-localstorage-csv.html`, `--desktop-id test-app-a`.
- 아래 결과는 소유자 보고이며 별도 로그나 화면 캡처를 대조하거나 이 환경에서 재실행한 결과가 아니다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| 앱 정상 실행 및 창 제목 `Test App A` 표시 | PASS — 소유자 보고 | `WebView2Loader.dll` 오류 해소 확인 |
| 할 일 추가 후 Export CSV 다운로드 | PASS — 소유자 보고 | 다운로드 성공 |
| 창 닫고 재실행 후 `localStorage` 유지 | PASS — 소유자 보고 | 재실행 후 값 유지 |
| `app/desktop.json`의 `id`를 `"../bad"`로 변경한 경우 Windows 오류 대화상자 표시 | PASS — 소유자 보고 | 무음 종료 해소 확인 |
| `test-app-b` 저장소 격리 | 미실행 | 후속 실기 확인 필요 |
| 같은 앱 이중 실행 | 미실행 | 후속 실기 확인 필요 |
| ZIP/MOTW SmartScreen | 미실행 | 후속 실기 확인 필요 |
| Linux `libwebkit2gtk-4.1` 미설치 환경 | 미실행 | 후속 실기 확인 필요 |

이 재게이트 결과는 위에 기록된 Android P0 및 기타 실기 항목의 상태를 변경하지 않는다. 미실행 네 항목은 계속 미실행으로 둔다.

## Gate 4 실기 통과 — 2026-12-18 (소유자 보고)

- 환경: Windows 11 소유자 PC + Samsung SM-S942N, 기준 커밋 `e5bd576529759eab6d492dca98de60b8e9362eb4`.
- 실행 명령: `uv run c2a build .\fixtures\tailwind-play-cdn.html --offline-bundle --fresh-package --out p3-tailwind.apk` (fixture는 `fixtures/tailwind-play-cdn.html`로 보존).
- 결과: APK 빌드 및 설치 성공. 앱을 열지 않고 비행기 모드로 전환한 뒤 첫 실행에서 Tailwind 스타일이 정상 적용된 것을 소유자 스크린샷으로 확인했다.
- 상태: **PASS — 소유자 보고 실기 결과**. CI 자동 검증과 구분해 기록하며, 보고된 범위 밖의 동작은 주장하지 않는다.

## v0.4.0 Windows 11 소유자 설치 스모크 — 2026-12-18 (소유자 보고)

- 환경: Windows 11 소유자 PC, 기준 커밋 `075c23b3d4cc167c5a6349495e5feebd6092d0a9`(`075c23b`), 템플릿 `c2a-desktop.exe` SHA-256 `4b6d5127c7d4f3aee8ece1887682727e4e00a6df155ca64bd6151dcb71049a96`.
- 아래 결과는 소유자 보고 실기 결과이며 CI 자동 검증과 구분해 기록한다. 별도 로그나 화면 캡처를 대조하거나 이 환경에서 재실행한 결과가 아니며, 보고된 범위 밖의 동작은 주장하지 않는다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| ZIP 내보내기·압축 해제 후 실행 | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| 창 제목 `Test App A` 표시 | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| 할 일 추가 + CSV 다운로드 | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| `localStorage` 유지 | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| `test-app-b` 격리 (`0 tasks`) | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| 이중 실행 | PASS — 소유자 보고 | 2026-12-18, Windows 11 |
| ZIP/MOTW SmartScreen | 해당 없음 (미실행) | 로컬 생성 ZIP이라 해당 없음 |
| Linux 배포판 실기 | 미실행 | 소유자 PC 미실행 |

이 결과는 위에 기록된 Android P0 G0-4/G0-5 및 기타 미실행 실기 항목의 상태를 변경하지 않는다.

## v0.4.0 GitHub Release asset Windows 11 설치 스모크 — 2026-12-19 (소유자 보고)

- 환경: Windows 11 소유자 PC. 소유자가 GitHub Release asset `c2a_0.4.0_x64-setup.exe`를 다운로드하고 설치한 뒤 실행했다.
- 결과: 다운로드·설치·실행 성공 — **PASS — 소유자 보고**.
- 발견 사항: 헤더 제목과 부제목이 겹치는 문제가 있었다.
- 이 결과는 별도 로그나 화면 캡처를 대조하거나 이 sandbox에서 재실행한 결과가 아니다. 위에 기록된 Android P0 G0-4/G0-5 및 기타 미실행 실기 항목의 상태를 변경하지 않는다.
- 후속 조치: 헤더 겹침 수정, Android 핀치 줌과 별개인 UI 50/75/100% 배율 선택·저장, Tauri Windows 다운로드 완료 경로 알림, P2/P3 spike 및 spike 전용 테스트 정리를 v0.4.5 변경에 반영했다. 자동 테스트는 아래 검증 기록에 별도로 구분한다.

## v0.4.5 안정화 자동 검증 및 남은 실기 게이트 — 2026-12-19

- 자동 검증: 전체 `pytest` **554 passed**; `ruff check .`, `git diff --check`, `cargo fmt --check --manifest-path desktop/src-tauri/Cargo.toml` 통과; Desktop Tauri Rust 테스트 **5 passed**; desktop-template Rust 테스트 **12 passed**.
- 자동 UI 회귀 검증은 좁은 창·고DPI와 EN/KO 헤더 겹침 방지, UI 배율 유지, 다운로드 완료 경로 및 미완료 안내를 포함한다. Rust 단위 테스트는 성공+경로와 실패/취소 공통 안내 payload를 확인한다. 자동 테스트는 소유자 PC의 물리 검증으로 간주하지 않는다.
- v0.4.5 변경에 대한 소유자 PC 실기는 아직 실행하지 않았다. 다음 항목은 **미실행 — 소유자 PC 실기 대기**다: 제품 템플릿 Windows 설치·실행, SmartScreen/SAC, WebView2 동작; `libwebkit2gtk-4.1`이 없는 Linux VM 및 지원 배포판별 실행; 좁은 창·실제 Windows DPI·언어 전환에서 헤더 확인; 데스크톱 WebView 재실행 후 UI 배율 유지 및 다운로드 경로 안내; 웹 UI `desktop_id` 경고 실기 확인(기록에 남아 있는 경우).
- 기존 Android 실기 미완료 상태도 유지한다: P0 G0-4/G0-5 **15개 항목 pending**; Android 앱 삭제·재설치 후 WebView `localStorage`; 패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 전체 E2E; `mediaAutoplay` 제스처 없는 재생과 기본값 false 런타임 동등성; QR 두 번째 스캔/재사용 거부; 실제 unauthorized 기기 표시; 다른 서명 키의 `UPDATE_INCOMPATIBLE` 설치. 이미 소유자가 보고한 통과 항목은 앞선 날짜별 섹션에 그대로 둔다.
- 이 기록은 구현·자동 테스트 결과와 물리 실기 상태를 분리한다. 이후 CI 결과와 커밋 해시는 프로젝트 기록 `#095`에 남긴다. 태그와 GitHub Release는 생성하지 않았다.

## v0.4.5 Windows 11 웹 UI 실기 결과 — 2026-12-20 (소유자 보고)

- 환경: Windows 11 소유자 PC, 기준 커밋 `3fc2cdac492dc6cf6740450ed42fc7b5a7d498f9`.
- 출처: 소유자 보고. 별도 화면·로그 증적을 대조하거나 이 환경에서 재실행하지 않았다. CI 자동 검증과 구분한다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| 웹 UI 헤더 `Canvas HTML → Android APK`와 부제목 겹침 해소 | PASS — 소유자 보고 | 한국어·영어 화면 |
| 웹 UI 배율 50% / 75% / 100% 전환 및 브라우저 새로고침 후 유지 | PASS — 소유자 보고 | 웹 UI 확인이며 데스크톱 앱 재실행 확인은 아님 |
| 웹 UI `desktop_id` 경고 문구 | PASS — 소유자 보고 | 한국어·영어 화면 |

- 메인 Tauri 앱(`desktop/`) 다운로드 성공 안내는 **PENDING — 미실행**이다. 소유자 Windows 11 PC의 로컬 개발 실행에서 웹 UI의 `Desktop export`를 내려받으면 APK/Android SDK 빌드 없이 성공 알림과 저장 경로를 확인할 수 있다.
- 다운로드 취소 안내도 **PENDING**이다. 현재 앱 UI에는 다운로드 취소 조작이 없고 `desktop/src-tauri/src/main.rs`의 `DownloadEvent::Requested`는 항상 `true`를 반환한다. `Finished`는 성공 여부만 전달하므로 앱 UI에서 실제 취소를 시작해 안내를 확인하는 경로는 제공되지 않는다. 취소 조작을 임의로 가정하지 않는다.
- 메인 Tauri 앱의 50% / 75% / 100% 배율 각각에 대해 설정 후 앱을 닫고 다시 실행해 유지되는지, Linux 지원 배포판 실기도 **PENDING — 미실행**이다.
- 실제 Windows DPI 설정·창 크기별 헤더, 제품 템플릿 Windows 설치·SmartScreen/SAC·WebView2, `libwebkit2gtk-4.1` 미설치 Linux VM 확인도 미실행이다.
- 이 업데이트는 Android P0 G0-4 `BLOCKED (연결 기기 없음)` 및 G0-5 `PENDING` 15개 항목을 변경하지 않는다. 기존 미추적 로컬 fixture도 수정·스테이징하지 않았다.

## v0.4.5 Windows 11 데스크톱 설치본 실기 결과 — 2026-12-20 (소유자 보고)

- 환경: Windows 11 소유자 PC, 설치본 `c2a_0.4.5_x64-setup.exe`, Desktop release run `50512923244`.
- 출처: 소유자 보고. 별도 로그·화면 증적을 대조하거나 이 환경에서 재실행한 결과가 아니며 CI 자동 검증과 구분한다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| UI 배율 50% / 75% / 100% 전환 후 앱을 완전히 종료·재실행해도 선택값 유지 | PASS — 소유자 보고 | Windows 11, `c2a_0.4.5_x64-setup.exe`, run `50512923244` |
| 데스크톱 내보내기 다운로드 완료 안내 표시 및 저장 파일 확인 | PASS — 소유자 보고 | Windows 11, `c2a_0.4.5_x64-setup.exe`, run `50512923244` |
| 다운로드 취소 안내 | PENDING | 현재 UI에 다운로드 취소 조작이 없어 실기 경로 없음 |

- 위 두 항목은 앞선 웹 UI 확인과 별개의 메인 데스크톱 설치본 실기 결과다. 해당 항목들의 앞선 PENDING 표기는 이 후속 실기 보고로 대체한다.
- Linux 배포판 실기, 제품 템플릿 Windows 설치·SmartScreen/SAC·WebView2 및 실제 Windows DPI·창 크기 헤더 확인은 미실행 상태로 유지한다.
- Android P0 G0-4는 `BLOCKED (연결 기기 없음)`, G0-5는 **PENDING 15개 항목**으로 유지한다. 나머지 기존 미실행 실기 항목도 변경하지 않는다.

## v0.5 소유자 실기 결과 — 2026-12-20 (소유자 보고)

- 기준 커밋: `ebd572523ad89c15c15c7f95f6e2c0acc9c9a5e7` (`ebd5725`). 출처는 소유자의 직접 보고이며, 별도 화면·로그 증적 대조나 이 환경에서의 재실행 결과가 아니다. CI 자동 검증과 구분한다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| 데스크톱 위젯 내보내기: `transparent + always_on_top + frameless` 창이 테두리 없이 표시되고 드래그 이동·닫기·재실행 | PASS — 소유자 보고 | Windows 11, 기준 커밋 `ebd5725` |
| Google Fonts 오프라인 번들링: `Noto Sans KR` 포함 HTML을 APK 고급 옵션 `strict`로 빌드하고 자산 126개 포함 확인 | PASS — 소유자 보고 | Android, 기준 커밋 `ebd5725` |
| Google Fonts 오프라인 번들링: 비행기 모드 첫 실행에서 글꼴 정상 표시 | PASS — 소유자 보고 | Android, 위와 같은 strict APK |

- 이 결과는 위 표에 명시한 두 실기 시나리오에 한정한다. 기존 P0 G0-4 `BLOCKED (연결 기기 없음)` 및 G0-5의 15개 `PENDING` 항목, 그 밖의 미실행 항목은 변경하지 않았다.
- 보호 대상 미추적 fixture 두 개는 변경·스테이징하지 않았다. 태그와 GitHub Release도 생성하지 않았다.

## v0.5.0 ESM 실기 결과 — 2026-12-20 (소유자 보고)

- 기준 커밋: `1fc0b09c7adf753462615f1359e9f0fa156fe3cf` (`1fc0b09`). 출처는 소유자의 직접 보고이며, 별도 화면·로그 증적 대조나 이 환경에서의 재실행 결과가 아니다. CI 자동 검증과 구분한다.

| 확인 항목 | 상태 | 근거 |
|---|---|---|
| Android 비행기 모드에서 오프라인 ESM 실행 | PASS — 소유자 보고 | 기준 커밋 `1fc0b09` |
| Windows 데스크톱 내보내기에서 오프라인 ESM 실행 | PASS — 소유자 보고 | 기준 커밋 `1fc0b09` |
| `import.meta.resolve` fail-closed 차단 | PASS — 소유자 보고 | 기준 커밋 `1fc0b09` |

- 이 결과는 위 세 실기 확인에 한정한다. 기존 Android P0 G0-4 `BLOCKED (연결 기기 없음)` 및 G0-5 **PENDING 15개 항목**, 그 밖의 미실행 항목은 변경하지 않았다.
- 보호 대상 미추적 fixture 두 개는 변경·스테이징하지 않았다.
