# c2a v0.4.0

## Highlights

- **Phone and tablet preview:** Adds tablet-sized presets alongside the existing phone frames. The preview is an approximate browser layout aid, not an Android WebView or device-runtime test.
- **Windows and Linux desktop export:** Export a Windows app folder or ZIP, or a Linux `tar.gz`, from the Web UI or CLI. Exports use a verified, prebuilt host template and keep app data separate from the executable.
- **Safer desktop identity:** The desktop ID selects the WebView storage namespace. The UI warns that different apps using the same ID may share `localStorage` and other WebView data; use a distinct ID when data must be isolated.
- **Optional offline CDN bundle:** `--offline-bundle` explicitly opts in to fetching supported, allowlisted CDN resources for `c2a build` or `c2a desktop`. External images and media remain remote; unresolved resources are reported and fail closed.
- **Unicode-safe desktop entry paths:** Desktop entry URLs encode each path segment, including spaces, non-ASCII characters and reserved symbols, while preserving the original relative path in the export manifest.
- **Template provenance:** Windows and Linux template manifests retain the existing schema and include the CI run, source commit, artifact reference and binary SHA-256 for traceability.

## Included assets (6)

- Windows desktop installer (NSIS `.exe`)
- Linux `.deb` package
- Linux `.AppImage` package
- Python wheel (`.whl`)
- Python source distribution (`.tar.gz`)
- `SHA256SUMS` for the five distributable packages above

## Known boundaries

- `app/icon.png` changes the running window icon. It cannot change the icon embedded in the prebuilt Windows `.exe`.
- The browser preview does not replace testing on the target Android device or desktop host.
- Owner-PC physical testing covered the Windows 11 standalone desktop export smoke checks listed below. ZIP/MOTW SmartScreen was not applicable because the tested ZIP was generated locally (internet-downloaded MOTW SmartScreen and Smart App Control remain unverified), and physical testing on supported Linux distributions remains **not run**.

## Verification status

- **CI and automated checks (separate from owner-PC physical testing):**
  - After applying the CI-built templates, `uv lock --check`, `ruff check .`, and the full `pytest` suite passed (546 passed, 8 skipped, 1 Starlette deprecation warning). `git diff --check`, template manifest/hash checks, 16 targeted desktop-export tests, and sample Windows/Linux exports using the committed templates passed.
  - The Windows and Linux template binaries came from [GitHub Actions run 50113807077](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50113807077), based on source commit `096d2dec83a14328361b1d657ed33045035bd287`; all three jobs passed. Binary SHA-256: Windows `4b6d5127c7d4f3aee8ece1887682727e4e00a6df155ca64bd6151dcb71049a96`; Linux `a5c2c2250934a82acc1396fb0e4206d84fc1c5289a6f581bb592beb27bd4775b`.
  - Template-import commit `fa69da75e971e0d7f60a328834e023d1520267e4` passed all three GitHub Actions jobs in [run 50117063889](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50117063889), and baseline commit `075c23b3d4cc167c5a6349495e5feebd6092d0a9` passed all three jobs in [run 50118631115](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50118631115): tests/static checks, Linux product host build, and Windows product host build plus PE dependency verification.
- **Owner-PC physical smoke test (2026-12-18, owner-reported):**
  - Environment: Windows 11, baseline commit `075c23b`, template `c2a-desktop.exe` SHA-256 `4b6d5127c7d4f3aee8ece1887682727e4e00a6df155ca64bd6151dcb71049a96`.
  - **PASS:** ZIP export and post-extraction launch, window title `Test App A`, task addition + CSV download, `localStorage` persistence, `test-app-b` isolation (`0 tasks`), and dual-instance launch.
  - **Not run / Not applicable:** Linux distribution physical testing (**not run**); ZIP/MOTW SmartScreen (**not applicable** — locally generated ZIP).

---

# c2a v0.4.0 (한국어)

## 주요 변경

- **휴대폰·태블릿 프리뷰:** 기존 휴대폰 프레임에 태블릿 크기 프리셋을 추가했습니다. 실제 Android WebView나 기기 런타임 검증이 아닌 브라우저 레이아웃 근사 프리뷰입니다.
- **Windows/Linux 데스크톱 내보내기:** 웹 UI 또는 CLI에서 Windows 앱 폴더·ZIP, Linux `tar.gz`를 내보낼 수 있습니다. 검증된 사전 빌드 host 템플릿을 사용하고 앱 데이터와 실행 파일을 분리합니다.
- **데스크톱 앱 ID 경고:** 데스크톱 ID가 WebView 저장소 공간을 고릅니다. 서로 다른 앱이 같은 ID를 사용하면 `localStorage` 등 WebView 데이터를 공유할 수 있음을 UI에 경고합니다. 데이터를 분리하려면 앱마다 고유 ID를 사용하세요.
- **선택형 CDN 오프라인 번들:** `c2a build` 또는 `c2a desktop`에서 `--offline-bundle`을 명시해야 지원·허용된 CDN 리소스를 내려받습니다. 외부 이미지와 미디어는 계속 원격에 남으며, 처리할 수 없는 리소스는 보고하고 fail-closed로 처리합니다.
- **유니코드 데스크톱 진입 경로:** 공백·비ASCII 문자·예약 문자가 포함된 경로를 URL segment별로 인코딩하며, 내보낸 manifest에는 원래 상대 경로를 보존합니다.
- **템플릿 출처 추적:** Windows/Linux 템플릿 manifest는 기존 스키마를 유지하면서 CI run, 기준 커밋, artifact 참조와 바이너리 SHA-256을 기록합니다.

## 포함 에셋 (6종)

- Windows 데스크톱 설치 프로그램 (NSIS `.exe`)
- Linux `.deb` 패키지
- Linux `.AppImage` 패키지
- Python wheel (`.whl`)
- Python 소스 배포본 (`.tar.gz`)
- 위 다섯 배포 파일의 `SHA256SUMS`

## 알려진 경계

- `app/icon.png`는 실행 중인 창 아이콘을 바꿉니다. 사전 빌드된 Windows `.exe` 안에 내장된 아이콘은 바꿀 수 없습니다.
- 브라우저 프리뷰는 대상 Android 기기나 데스크톱 host의 실기 검사를 대신하지 않습니다.
- 소유자 PC 실기 확인은 아래 Windows 11 설치 스모크 항목에 한정됩니다. ZIP/MOTW SmartScreen은 로컬에서 생성한 ZIP이라 해당 없음이며(외부 다운로드 기준 MOTW SmartScreen 및 Smart App Control 미검증), 지원 Linux 배포판 실기 실행은 **미실행**입니다.

## 검증 상태

- **CI 및 자동 검증 (소유자 PC 실기 검증과 구분):**
  - CI 템플릿을 반영한 뒤 `uv lock --check`, `ruff check .`, 전체 `pytest`가 통과했습니다(546 passed, 8 skipped, Starlette deprecation 경고 1건). `git diff --check`, 템플릿 manifest/해시 검사, 데스크톱 내보내기 대상 테스트 16개, 커밋 템플릿을 사용한 Windows/Linux 샘플 내보내기도 통과했습니다.
  - Windows/Linux 템플릿 바이너리는 기준 커밋 `096d2dec83a14328361b1d657ed33045035bd287`의 [GitHub Actions run 50113807077](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50113807077)에서 가져왔으며 세 job이 모두 통과했습니다. 바이너리 SHA-256: Windows `4b6d5127c7d4f3aee8ece1887682727e4e00a6df155ca64bd6151dcb71049a96`; Linux `a5c2c2250934a82acc1396fb0e4206d84fc1c5289a6f581bb592beb27bd4775b`.
  - 템플릿 반영 커밋 `fa69da75e971e0d7f60a328834e023d1520267e4`은 [GitHub Actions run 50117063889](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50117063889)에서, 기준 커밋 `075c23b3d4cc167c5a6349495e5feebd6092d0a9`은 [GitHub Actions run 50118631115](https://github.com/rt030627-rgb/canvas-to-apk/actions/runs/50118631115)에서 3개 job 모두 통과했습니다: 테스트·정적 검사, Linux 제품 host 빌드, Windows 제품 host 빌드 및 PE 의존성 검증.
- **소유자 PC 실기 설치 스모크 (2026-12-18, 소유자 보고):**
  - 환경: Windows 11, 기준 커밋 `075c23b`, 템플릿 `c2a-desktop.exe` SHA-256 `4b6d5127c7d4f3aee8ece1887682727e4e00a6df155ca64bd6151dcb71049a96`.
  - **PASS:** ZIP 내보내기·압축 해제 후 실행, 창 제목 `Test App A`, 할 일 추가 + CSV 다운로드, `localStorage` 유지, `test-app-b` 격리(`0 tasks`), 이중 실행.
  - **미실행 / 해당 없음:** Linux 배포판 실기(**미실행**), ZIP/MOTW SmartScreen(**해당 없음** — 로컬 생성 ZIP).
