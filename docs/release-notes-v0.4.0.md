# c2a v0.4.0 — release notes draft (not released)

> This is a preparation draft. v0.4.0 has not been published. Do not create the `v0.4.0` tag or a GitHub release until the owner completes the product installation smoke test.

## Highlights

- **Phone and tablet preview:** Adds tablet-sized presets alongside the existing phone frames. The preview is an approximate browser layout aid, not an Android WebView or device-runtime test.
- **Windows and Linux desktop export:** Export a Windows app folder or ZIP, or a Linux `tar.gz`, from the Web UI or CLI. Exports use a verified, prebuilt host template and keep app data separate from the executable.
- **Safer desktop identity:** The desktop ID selects the WebView storage namespace. The UI warns that different apps using the same ID may share `localStorage` and other WebView data; use a distinct ID when data must be isolated.
- **Optional offline CDN bundle:** `--offline-bundle` explicitly opts in to fetching supported, allowlisted CDN resources for `c2a build` or `c2a desktop`. External images and media remain remote; unresolved resources are reported and fail closed.
- **Unicode-safe desktop entry paths:** Desktop entry URLs encode each path segment, including spaces, non-ASCII characters and reserved symbols, while preserving the original relative path in the export manifest.
- **Template provenance:** Windows and Linux template manifests retain the existing schema and include the CI run, source commit, artifact reference and binary SHA-256 for traceability.

## Known boundaries

- `app/icon.png` changes the running window icon. It cannot change the icon embedded in the prebuilt Windows `.exe`.
- The browser preview does not replace testing on the target Android device or desktop host.
- Product-template physical verification is pending: Windows installation and launch smoke, SmartScreen/SAC behavior, WebView2 startup/behavior, and supported Linux distribution launch checks remain **not run — pending owner-PC physical testing**.
- The download links in the README continue to point to the latest published release, v0.3.0, until v0.4.0 is approved and published.

## Verification status

Local test, lint and GitHub Actions results are to be recorded here after the final `origin/main` push. CI evidence will be reported separately from owner-PC physical testing.

---

# c2a v0.4.0 — 릴리스 노트 초안 (미발행)

> 공개 준비 초안입니다. v0.4.0은 아직 발행되지 않았습니다. 소유자가 제품 설치 스모크를 완료하기 전에는 `v0.4.0` 태그나 GitHub 릴리스를 만들지 않습니다.

## 주요 변경

- **휴대폰·태블릿 프리뷰:** 기존 휴대폰 프레임에 태블릿 크기 프리셋을 추가했습니다. 실제 Android WebView나 기기 런타임 검증이 아닌 브라우저 레이아웃 근사 프리뷰입니다.
- **Windows/Linux 데스크톱 내보내기:** 웹 UI 또는 CLI에서 Windows 앱 폴더·ZIP, Linux `tar.gz`를 내보낼 수 있습니다. 검증된 사전 빌드 host 템플릿을 사용하고 앱 데이터와 실행 파일을 분리합니다.
- **데스크톱 앱 ID 경고:** 데스크톱 ID가 WebView 저장소 공간을 고릅니다. 서로 다른 앱이 같은 ID를 사용하면 `localStorage` 등 WebView 데이터를 공유할 수 있음을 UI에 경고합니다. 데이터를 분리하려면 앱마다 고유 ID를 사용하세요.
- **선택형 CDN 오프라인 번들:** `c2a build` 또는 `c2a desktop`에서 `--offline-bundle`을 명시해야 지원·허용된 CDN 리소스를 내려받습니다. 외부 이미지와 미디어는 계속 원격에 남으며, 처리할 수 없는 리소스는 보고하고 fail-closed로 처리합니다.
- **유니코드 데스크톱 진입 경로:** 공백·비ASCII 문자·예약 문자가 포함된 경로를 URL segment별로 인코딩하며, 내보낸 manifest에는 원래 상대 경로를 보존합니다.
- **템플릿 출처 추적:** Windows/Linux 템플릿 manifest는 기존 스키마를 유지하면서 CI run, 기준 커밋, artifact 참조와 바이너리 SHA-256을 기록합니다.

## 알려진 경계

- `app/icon.png`는 실행 중인 창 아이콘을 바꿉니다. 사전 빌드된 Windows `.exe` 안에 내장된 아이콘은 바꿀 수 없습니다.
- 브라우저 프리뷰는 대상 Android 기기나 데스크톱 host의 실기 검사를 대신하지 않습니다.
- 제품 템플릿 실기 검사는 대기 중입니다. Windows 설치·실행 스모크, SmartScreen/SAC 동작, WebView2 시작·동작, 지원 Linux 배포판 실행은 모두 **미실행 — 소유자 PC 실기 대기**입니다.
- v0.4.0 승인·발행 전까지 README 다운로드 링크는 마지막 공개 버전인 v0.3.0을 계속 가리킵니다.

## 검증 상태

`origin/main` 최종 푸시 후 로컬 테스트·린트와 GitHub Actions 결과를 여기에 기록합니다. CI 근거와 소유자 PC 실기 검증은 별도로 구분합니다.
