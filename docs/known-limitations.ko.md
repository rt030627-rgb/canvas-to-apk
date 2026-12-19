# 알려진 한계 (c2a v0.4.5 준비본 — 미발행)

아래 내용은 현재 구현의 경계입니다. inspect 경고가 항상 실행 실패를 뜻하거나 원격 서비스의 접속 가능성을 보장하지는 않습니다. 각 항목에 코드·테스트 링크를 붙였습니다. 2026-12-15와 2026-12-16 Windows + Samsung SM-S942N 결과는 소유자 보고이며, 남은 실기 확인과 허용 위험은 9절과 [실기 테스트 로그](device-test-log.md)에 명시했습니다.

## 1. 앱 정체성, 프로필, 서명 키

선택한 프로필은 이 컴퓨터에서 package ID를 고정합니다. 프로필 레지스트리와 내보낸 HTML sidecar는 `schemaVersion: 2`를 사용하며, 버전 1 레지스트리와 sidecar도 계속 읽을 수 있고 다음 쓰기 때 무손실로 마이그레이션합니다. sidecar에는 프로필 ID, package ID, 표시 이름, 허용 목록의 비민감 빌드 옵션만 들어가며, 서명 키·개인 키·비밀번호·토큰·인증서 비밀은 포함되지 않습니다. 같은 컴퓨터에서 같은 프로필을 선택해 HTML 제목을 바꾸고 빌드하면 앱 정체성이 유지됩니다. 유효한 sidecar는 비어 있는 로컬 레지스트리의 시드가 될 수 있지만, 로컬 레지스트리가 있으면 그것이 권위입니다. 기존 로컬 상태를 통한 복구에는 package와 인증서의 정확한 일치 및 사용자의 명시적 확인이 필요합니다. package와 sidecar가 충돌하면 프로필을 조용히 만들거나 덮어쓰지 않고 fail-closed로 멈춥니다([프로필 구현](../cli/c2a/profiles.py), [빌드 구현](../cli/c2a/build.py), [프로필/빌드 테스트](../tests/test_p2_build.py), [스키마/마이그레이션 테스트](../tests/test_p2_profiles.py), [소유자 보고 P2 결과](device-test-log.md)).

sidecar는 서명 키 백업이 아닙니다. 다른 컴퓨터에서 새 키로 빌드하면 원래 키로 서명된 설치본을 업데이트할 수 없어 Android `UPDATE_INCOMPATIBLE` 오류가 발생합니다. c2a는 기존 앱을 자동 삭제하지 않습니다. 앱을 삭제하면 데이터가 사라질 수 있습니다. 레지스트리와 sidecar를 모두 잃고 확인된 정확 일치 로컬 상태/인증서 복구 후보도 없다면 원래 서명 정체성을 재현할 수 없습니다. 키 백업과 PC 간 연속성은 v0.3.0에서 지원하지 않습니다([키 처리](../cli/c2a/state.py), [ADB 오류 처리](../cli/c2a/adb.py), [프로필 복구](../cli/c2a/profiles.py), [설치 테스트](../tests/test_adb.py)).

## 2. 앱 삭제와 WebView localStorage

Android는 앱을 삭제할 때 앱별 저장소 파일을 제거합니다([Android 앱별 저장소 공식 문서](https://developer.android.com/training/data-storage/app-specific)). c2a는 HTML 앱의 WebView `localStorage`를 내보내거나 백업·이전하지 않습니다. 이 프로젝트에서 앱 삭제 후 재설치 시 WebView `localStorage`가 어떻게 되는지는 **검증하지 않았으므로**, 앱 데이터가 사라질 위험이 있다고 보고 앱을 삭제하거나 데이터를 지우기 전에 중요한 사용자 데이터를 내보내세요. P0 localStorage 지속성 검사는 계속 `PENDING`이며, 소유자 보고 P2 테스트는 삭제·재설치가 아니라 같은 앱의 제목 변경 업데이트를 다룹니다([실기 테스트 로그](device-test-log.md)). **다음 턴 이월:** Android에서 삭제·재설치 동작을 확인해야 합니다.

## 3. 임시 LAN QR 전달

휴대폰 공유는 사용자가 켠 경우에만 시작되며 완료된 APK만 임시 평문 HTTP 리스너로 제공합니다. bearer token은 **10분** 후 만료되고 완료된 다운로드는 **1회**만 허용됩니다. `HEAD`는 token을 소비하지 않으며, 중간에 끊긴 `GET`은 원래 TTL 안에서 횟수 제한 없이 재시도할 수 있고 전체 응답이 성공하면 token이 소멸합니다. 서버 테스트에서 두 번째 완료 다운로드는 404입니다. 같은 Wi-Fi에서 QR 코드나 링크를 얻은 사람이 먼저 다운로드할 수 있습니다. 개인 네트워크에서 방화벽이 c2a를 허용해야 할 수 있고, 게스트 Wi-Fi나 AP/client isolation 때문에 휴대폰에서 PC에 접속하지 못할 수 있습니다. QR 전달은 암호화나 기기 인증 수단이 아닙니다. 소유자는 2026-12-15 Windows + Samsung SM-S942N에서 같은 Wi-Fi QR 다운로드와 설치가 성공했고 해당 환경에서는 방화벽 차단이 없었다고 보고했습니다([공유 구현](../cli/c2a/web/share.py), [공유/API 테스트](../tests/test_web_share.py), [브라우저 테스트](../tests/test_p3_playwright.py), [소유자 보고 P3 결과](device-test-log.md)). 패키징된 Tauri 앱과 휴대폰 사이의 QR 전체 경로는 검증하지 않았으며, 실제 휴대폰에서 QR 두 번째 스캔/재사용 시도도 실행하지 않았습니다. 서버 테스트는 두 번째 완료 다운로드가 404가 되는 동작을 확인합니다.

## 4. ADB 설치와 호스트 설정

ADB 탐지와 설치는 USB만 지원합니다. 무선 ADB와 logcat 수집/스트리밍은 지원하지 않습니다. 승인되지 않은 기기는 USB 디버깅 승인이 필요하다고 표시되며, 오프라인 기기는 설치 대상으로 선택할 수 없습니다. ADB 가용성과 USB 드라이버 동작은 호스트 운영체제와 기기에 따라 달라집니다. 선택형 관리형 Platform-Tools 다운로드에는 라이선스와 출처에 대한 명시적 동의가 필요합니다. 이미 설치된 시스템 ADB는 해당 다운로드 없이 사용할 수 있습니다. 소유자는 2026-12-15 Windows + Samsung SM-S942N에서 관리형 ADB 동의/다운로드, 기기 선택, 빌드, 설치, 실행까지 통과했다고 보고했습니다([ADB 구현](../cli/c2a/adb.py), [도구 공급 구현](../cli/c2a/toolchain.py), [ADB/도구 공급 테스트](../tests/test_adb.py), [소유자 보고 P5 결과](device-test-log.md)). **ACCEPTED_RISK:** 실제 기기의 unauthorized 상태 표시와 다른 서명 키로 인한 `UPDATE_INCOMPATIBLE` 설치 시나리오는 이번 감사에서 다시 실행하지 않았습니다. 파서/UI 및 오류 처리 테스트는 각각의 코드 경로를 확인합니다.

## 5. 입력 파일과 네트워크 의존 리소스

v0.3.0은 독립 HTML 파일, 프로젝트 폴더 또는 ZIP 아카이브를 입력으로 받습니다. 프로젝트 내부의 상대 경로 구조를 보존하고 HTML 원본은 수정하지 않습니다. 프로젝트 루트에 `index.html`만 있으면 진입 파일로 제안할 수 있으며, HTML 파일이 여러 개이거나 다른 조건에서는 사용자가 진입 파일을 명시적으로 선택해야 합니다. 다음 한도 중 하나라도 초과하면 입력을 거부합니다: ZIP 압축 파일 크기 **50MB**, 총 해제 크기 **100MB**, 단일 파일 크기 **30MB**, 총 파일 수 **1,000개**, 디렉터리 중첩 깊이 **10단계**, 프로젝트 내부 상대 경로 길이 **240자**. 해제 크기가 **1MB 초과**인 파일 또는 아카이브의 압축비가 **100:1 초과**이면 거부하며, 더 작은 파일 또는 아카이브에는 압축비 검사를 적용하지 않습니다. ZIP 절대 경로, `..` 경로 탈출, 심볼릭 링크, 정규화 후 중복 경로, 암호화 ZIP, 손상 ZIP은 거부합니다. 프로젝트 루트 밖을 가리키는 참조는 따라가지 않고, 원격 URL을 프로젝트 파일로 가져오지 않으며, 한도 초과나 입력 오류는 부분 입력을 가져오거나 경고 후 계속하지 않고 fail-closed로 거부합니다([프로젝트 로더](../cli/c2a/project.py), [프로젝트 테스트](../tests/test_project.py), [폴더 업로드 테스트](../tests/test_folder_upload_playwright.py)).

외부 CDN 리소스는 계속 원격에 남으므로 CDN에 의존하는 앱은 오프라인에서 해당 리소스를 불러올 수 없습니다. `CDN_DEPENDENCE`는 알려진 CDN 호스트 일부를 인식하는 검사 경고이지 오프라인 캐시나 접속 가능성 확인이 아닙니다. CDN 번들링은 사용자가 `c2a build` 또는 `c2a desktop`에서 `--offline-bundle`을 명시할 때만 실행됩니다. 허용 목록의 지원 리소스만 내려받으며, 외부 이미지와 미디어는 계속 원격에 남습니다. 처리할 수 없는 URL은 오프라인 보고서에 표시됩니다. 클라이언트 HTML/JavaScript에 넣은 키는 앱이나 소스를 볼 수 있는 사람이 추출할 수 있습니다. inspect는 키 필드의 제공자 형태 키에 일치하는 제공자/API 문맥 또는 명시적 API 헤더/query 사용이 있으면 `warn`, 맥락 없는 단독 하드코딩 할당이면 `info`를 표시합니다. 같은 공급자에서 두 형태가 함께 탐지되면 `warn` 한 건만 남으며, 키 값은 출력하지 않습니다. 클라이언트 자격 증명을 비밀로 만들어 주지는 않습니다([빌드 경로](../cli/c2a/build.py), [inspect 구현](../cli/c2a/analyze.py), [inspect 테스트](../tests/test_analyze.py)). 가상 D패드 오버레이는 선택 기능으로 사용할 수 있으며, 키보드 전용 앱을 감지한 `KEYBOARD_ONLY` 경고가 이를 제안해도 자동으로 켜지지 않습니다([오버레이 구현](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/VirtualDpad.kt), [D패드 테스트](../tests/test_virtual_dpad.py), [브라우저 테스트](../tests/test_virtual_dpad_playwright.py)).

## 6. Inspect 경고 코드와 근거

경고는 제공된 HTML과 스크립트를 살펴보는 휴리스틱입니다. 감지만으로 기능 실패나 원격 서비스 접속 가능성을 확정하지 않습니다. 아래 순서는 `analyze.py`가 경고를 내보내는 순서와 같습니다. 기존에 직접 양성/음성 assertion이 없던 `CANVAS_ONLY_API`, `MEDIA_NO_SEEK`, `SERVICE_WORKER`, `BIG_DATA_URI`, `REACT_19_API_ON_18` **5개 코드에 직접 양성·음성 assertion을 추가했습니다**([직접 assertion](../tests/test_analyze.py)).

| 코드 | 현재 감지 조건 | 근거 |
|---|---|---|
| `CLEARTEXT_CDN` | 감지된 `http://` 참조를 가려서 보고합니다. 모든 HTTP 호스트가 CDN이라는 뜻은 아닙니다. | [analyze.py](../cli/c2a/analyze.py), [참조 테스트](../tests/test_analyze.py) |
| `MULTI_FILE` | 마크업, CSS, script/module 로딩의 상대 참조를 감지합니다. 명시적 허용 옵션이 없으면 필수 상대 참조 때문에 빌드가 중단될 수 있습니다. | [analyze.py](../cli/c2a/analyze.py), [다중 파일 테스트](../tests/test_analyze.py) |
| `CANVAS_ONLY_API` | `window.gemini`, Google generative-language endpoint 등 일부 Google/Gemini API 표식을 감지하며 직접 양성/음성 assertion 쌍이 있습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 테스트](../tests/test_analyze.py) |
| `CDN_DEPENDENCE` | 알려진 외부 script, stylesheet, module-preload 또는 script/style preload 리소스를 표시합니다. 실행 리소스는 stylesheet만 있는 경우보다 높은 신뢰도로 표시됩니다. | [analyze.py](../cli/c2a/analyze.py), [CDN 테스트](../tests/test_analyze.py) |
| `KEYBOARD_ONLY` | 키보드 입력 신호, 상호작용 표면, 감지된 포인터 신호 부재가 함께 필요합니다. 기본 신뢰도는 `medium`이고 키보드 전용이라는 명시적 안내가 있으면 `high`입니다. | [analyze.py](../cli/c2a/analyze.py), [신뢰도 테스트](../tests/test_analyze.py) |
| `API_KEY_EMBEDDED` | 키/자격 증명 필드에 할당된 제공자 형태 키는 일치하는 제공자/API 문맥 또는 명시적 API 헤더/query 사용이 있을 때만 `warn`, 그 외에는 `info`입니다. 공급자별로 중복을 제거하고 `warn`을 우선하며 키 값은 출력하지 않습니다. | [analyze.py](../cli/c2a/analyze.py), [문맥·우선순위·가림 테스트](../tests/test_analyze.py) |
| `API_KEY_PLACEHOLDER` | 키 형태 필드에 인식 가능한 자리표시자 값이 할당되고 주변 코드에 제공자/API 사용 문맥이 있을 때 감지합니다. 실행 시 교체될지는 확인하지 않습니다. | [analyze.py](../cli/c2a/analyze.py), [API 키 문맥 테스트](../tests/test_analyze.py) |
| `API_KEY_PROMPT` | 키 입력과 제공자/API 문맥이 함께 있을 때 키 입력을 요청하는 것으로 보이는 코드를 표시합니다. 일반 매개변수 테스트가 있습니다. | [analyze.py](../cli/c2a/analyze.py), [API 키 테스트](../tests/test_analyze.py) |
| `WIDE_LAYOUT` | 넓은 CSS/Tailwind 너비를 보고합니다. `.container max-width`는 **1024px 이상**일 때만 감지하며 너비 값은 최대 **5개**까지 나열합니다. | [analyze.py](../cli/c2a/analyze.py), [1024px 임계값/너비 테스트](../tests/test_analyze.py) |
| `MEDIA_NO_SEEK` | 실제 `<audio>` 또는 `<video>` 태그가 있으면 경고합니다. seek 동작을 시험하지 않으며 직접 양성/음성 assertion 쌍이 있습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 테스트](../tests/test_analyze.py) |
| `MEDIA_AUTOPLAY` | 실제 `<audio autoplay>` 또는 `<video autoplay>` 속성이 있어야 감지합니다. UI 제안은 자동 적용되지 않습니다. | [analyze.py](../cli/c2a/analyze.py), [자동 재생 테스트](../tests/test_analyze.py), [웹 제안 테스트](../tests/test_p4_playwright.py) |
| `SERVICE_WORKER` | script 텍스트에서 service worker 및 일부 Worker/SharedWorker 표식을 찾으며 직접 양성/음성 assertion 쌍이 있습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 테스트](../tests/test_analyze.py) |
| `BIG_DATA_URI` | `data:` 뒤에 **100,000자 이상**이 이어지는 경우 감지합니다. 디코딩된 바이트가 아니라 문자 수 휴리스틱이며 직접 양성/음성 assertion 쌍이 있습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 테스트](../tests/test_analyze.py) |
| `REACT_19_API_ON_18` | `use()`와 `useOptimistic()` 등을 포함한 일부 React 19 URL/API 표식을 감지하며 직접 양성/음성 assertion 쌍이 있습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 테스트](../tests/test_analyze.py) |

## 7. 화면 켜짐 및 미디어 옵션

`keepScreenOn`과 `mediaAutoplay`는 선택 기능이며 기본값은 `false`입니다. 화면을 계속 켜 두면 배터리 소모가 늘 수 있습니다. 미디어 자동 재생을 허용하면 소리를 포함해 재생이 시작될 수 있습니다. 소유자는 2026-12-15 `keepScreenOn`을 켠 빌드가 화면 꺼짐 **15초** 설정에서도 화면을 유지했다고 보고했습니다. 이 보고는 제스처 없는 자동 재생이나 기본값이 꺼진 빌드의 런타임 동등성을 검증한 것은 아닙니다([셸 구현](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt), [P4 테스트](../tests/test_p4_playwright.py), [소유자 보고 결과](device-test-log.md)). **ACCEPTED_RISK:** `mediaAutoplay`와 기본값 false의 Android 실기 검증이 남아 있습니다.

가상 D패드는 선택 기능이며 기본값은 `false`입니다. JavaScript가 만든 `KeyboardEvent`를 디스패치하므로 `isTrusted` 값은 `false`이며, 하드웨어 키보드에서 발생한 신뢰 이벤트를 요구하는 앱은 이 입력을 무시할 수 있습니다. 포인터나 마우스 이벤트는 발생시키지 않습니다([오버레이 구현](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/VirtualDpad.kt), [브라우저 회귀 테스트](../tests/test_virtual_dpad_playwright.py)).

## 8. 의도적으로 열지 않은 설정

v0.4.5 준비본도 `overscroll`, `longPress`, `backExitMode`, `externalLinks` 제어를 제공하지 않습니다. 빌드 옵션으로 cleartext 예외, mixed content, file/universal access, WebView debugging, JavaScript bridge 노출 확대도 열지 않습니다. 지원되는 선택형 셸 설정은 `keepScreenOn`, `mediaAutoplay`, `virtualDpad`입니다. `virtualDpad`는 화면 키보드 조작 기능이지 일반 WebView 입력이나 보안 설정이 아닙니다([v0.3 규격](v0.3-spec.md), [빌드 옵션](../cli/c2a/build.py), [WebView 셸](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt)).

## 9. 검증 기록

소유자는 2026-12-15 Windows + Samsung SM-S942N에서 P2 프로필 제목 변경 업데이트와 데이터 유지, P3 같은 Wi-Fi QR 다운로드·설치, P4 `keepScreenOn`(화면 꺼짐 15초), P5 관리형 ADB 동의/다운로드·기기 선택·빌드/설치/실행 통과를 보고했습니다. 이는 소유자 보고이며 별도 캡처나 로그로 독립 검증한 결과가 아닙니다([실기 테스트 로그](device-test-log.md)). 자동 테스트는 폴더/ZIP 검증·업로드, 가상 D패드, P5 SSE 오류 경로를 다루지만 실기 확인을 대체하지 않습니다([프로젝트 테스트](../tests/test_project.py), [폴더 업로드 Playwright 테스트](../tests/test_folder_upload_playwright.py), [D패드 테스트](../tests/test_virtual_dpad.py), [D패드 브라우저 테스트](../tests/test_virtual_dpad_playwright.py), [P5 Playwright 회귀](../tests/test_p5_playwright.py)). 실기 미실행: Windows 릴리스 인스톨러 설치·실행·삭제 스모크, WebView `localStorage` 삭제·재설치 동작, 패키징된 Tauri에서 휴대폰으로 QR 다운로드·설치 E2E. 가상 D패드 실기 터치는 아래에 기록한 2026-12-16 소유자 보고 기준으로 통과했습니다. P0 실기 항목은 계속 `PENDING`입니다. **ACCEPTED_RISK:** 제스처 없는 media autoplay, 기본값 false 런타임 동등성, QR 두 번째 스캔/재사용 거부, 실제 unauthorized 기기 표시, 다른 서명 키의 실제 `UPDATE_INCOMPATIBLE` 설치는 남아 있습니다. 원본 P1–P5 Low 목록은 프로젝트 소스에서 찾지 못했으므로 과거 항목을 임의로 추가하지 않았습니다([실기 테스트 로그](device-test-log.md)).

### 2026-12-16 소유자 보고 실기 결과

소유자는 2026-12-16 Windows + Samsung SM-S942N에서 ZIP/폴더 프로젝트 진입 파일 제안·빌드·QR 설치 및 휴대폰의 CSS/JS/SVG 리소스 동작, 가상 D패드 실기 터치(이동·Space 동작·키 고착 없음), 새 앱 생성 후 `[APK 만들기]` 완료 직후 `[빌드 및 설치]` 동작을 통과했다고 보고했습니다. 별도 로그나 화면 캡처로 대조한 결과는 아닙니다. 위 미실행 세 항목과 별도 P0 보류 상태는 변경되지 않습니다.

## 10. P2 Windows/Linux 데스크톱 앱 출력

데스크톱 템플릿은 x86_64 Windows 10 1709 이상(WebView2 포함), Windows 11, 그리고 Ubuntu 22.04+, Debian 12+, Fedora 37+ Linux를 대상으로 합니다. Windows 출력은 폴더 또는 ZIP이고, Linux 출력은 `tar.gz`이며 `run-linux.sh`로 실행합니다. 런처는 `libwebkit2gtk-4.1` 설치 여부를 확인하고 없으면 Ubuntu/Debian/Fedora 설치 명령을 안내합니다. 앱의 변경 불가 데스크톱 ID는 WebView 저장소 디렉터리를 고릅니다. 서로 다른 앱이 같은 ID를 쓰면 `localStorage` 등 WebView 데이터를 공유할 수 있으므로 데이터를 분리하려면 고유 ID를 사용하세요. ID를 바꾸면 별도 저장소 공간이 선택되어 기존 데이터가 보이지 않을 수 있습니다. Windows 실행 파일 아이콘은 미리 빌드한 `.exe`에 포함되어 있어 내보내기마다 바꿀 수 없습니다. `app/icon.png`는 실행 중 창 아이콘만 바꾸며 `.exe` 파일 아이콘은 바꾸지 않습니다([P2 규격](v0.4-spec.md), [데스크톱 호스트](../desktop-template/src/main.rs), [출력기](../cli/c2a/desktop_export.py), [출력기 테스트](../tests/test_p2_desktop_export.py)).

데스크톱 내보내기에는 선택형 창 설정 `transparent`, `always_on_top`, `frameless`가 있습니다. 기본값은 모두 `false`이며 Android APK에는 영향을 주지 않습니다. 테두리 없는 모드에는 HTML 페이지 위쪽에 좁은 이동 영역과 닫기 버튼을 추가합니다. 투명+테두리 없는 조합에서는 네이티브 그림자를 명시적으로 끕니다. 페이지 또는 `body`에 불투명 배경이 있으면 투명 효과가 가려질 수 있으므로 필요하면 HTML/CSS 배경을 조정하세요. Rust/Python 자동 테스트와 CI는 설정·패키징을 확인하지만 Windows 11 렌더링이나 실제 데스크톱 동작을 검증하지는 않습니다([Tauri 창 커스터마이징](https://v2.tauri.app/learn/window-customization/), [호스트 README](../desktop-template/README.md), [출력기 테스트](../tests/test_p2_desktop_export.py), [Rust 테스트](../desktop-template/src/lib.rs)).

제품 템플릿 실기 검사는 아직 실행하지 않았습니다: Windows 설치·실행 스모크, SmartScreen/SAC, WebView2 시작·동작, `libwebkit2gtk-4.1`이 없는 VM, Linux 배포판별 실행 검사는 모두 **미실행 — 소유자 PC 실기 대기**입니다. 이전 Windows 스파이크의 CI artifact 및 소유자 보고 SmartScreen/SAC 관찰은 [P2 스파이크 기록](v0.4-p2-spike.md)에 별도 기록되어 있으며 제품 템플릿의 실기 검증으로 간주하지 않습니다. 소유자가 직접 검사할 때까지 해당 항목은 **미실행 — 소유자 PC 실기 대기**로 표시합니다. Rust/Python CI와 패키지 artifact 해시는 자동화 근거이며 실기 실행 근거가 아닙니다.

## 11. P1 휴대폰·태블릿 근사 프리뷰

프리뷰는 휴대폰·태블릿 CSS 뷰포트 프리셋을 사용하는 격리된 브라우저 iframe입니다. Android WebView나 실제 기기 렌더링·런타임 검증을 대신하지 않으며, 브라우저 프리뷰에서는 `localStorage`를 지원하지 않습니다. WebView별 동작은 대상 기기에서 확인해야 합니다([프리뷰 UI](../cli/c2a/web/static/index.html), [브라우저 프리뷰 테스트](../tests/test_p2_web.py), [프리뷰 사양](v0.4-spec.md)).

## 12. v0.4.5 안정화와 남은 게이트

GitHub Release asset `c2a_0.4.0_x64-setup.exe`를 Windows 11 소유자 PC에서 다운로드·설치·실행한 결과는 성공(**PASS — 소유자 보고**)이었다. 소유자는 헤더 제목과 부제목이 겹치는 문제도 보고했다. 이는 이 sandbox에서 직접 수행한 실기 테스트가 아니라 소유자 보고다.

v0.4.5 구현은 헤더를 반응형으로 바꾸고 Android 핀치 줌과 별개인 UI 50%/75%/100% 배율을 제공합니다. 웹 UI는 `localStorage`, 데스크톱 앱은 `C2A_HOME/ui-scale`에 값을 저장하며 인증된 데스크톱 API가 WebView 선택값과 데스크톱 저장값을 동기화합니다. Windows Tauri 다운로드가 완료되면 저장 경로를 표시하고, 실패와 취소는 Tauri 이벤트에서 취소 원인을 구분할 수 없어 “다운로드가 완료되지 않음”으로 함께 알립니다. 이 UI 동작은 자동 회귀 테스트로 다루며 소유자 PC 실기 검사는 별도입니다.

제품 본구현 회귀 테스트와 과거 실측 근거를 일반 테스트·문서 경로에 보존한 뒤, 사용하지 않는 P2/P3 spike 디렉터리와 spike 전용 테스트를 제거했습니다. 제품 템플릿의 Windows 설치·실행, SmartScreen/SAC, WebView2, `libwebkit2gtk-4.1`이 없는 Linux VM 및 배포판별 Linux 실행은 모두 **미실행 — 소유자 PC 실기 대기**입니다.

그 밖에 남은 소유자/실기 게이트: Android P0 G0-4/G0-5 **15개 항목 pending**; Android 앱 삭제·재설치 후 `localStorage` 확인; 패키징된 Tauri에서 휴대폰으로 QR 다운로드·설치 전체 E2E; 기록에 남아 있는 경우 웹 UI `desktop_id` 경고 실기 확인. 자동 테스트와 CI는 실기 검증으로 간주하지 않습니다. 릴리스 발행은 소유자 PC 실기 확인 후 진행합니다.
