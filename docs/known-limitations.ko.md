# 알려진 한계 (c2a v0.2)

아래 내용은 현재 구현의 경계입니다. inspect 경고가 항상 실행 실패를 뜻하거나 원격 서비스의 접속 가능성을 보장하지는 않습니다. 각 항목에 코드·테스트 링크를 붙였습니다. 2026-12-15 Windows + Samsung SM-S942N 결과는 소유자 보고이며, 미완료 P0 항목은 [실기 테스트 로그](device-test-log.md)에 계속 `PENDING`으로 남아 있습니다.

## 1. 앱 정체성, 프로필, 서명 키

프로필을 선택하면 이 컴퓨터에서 package ID가 고정됩니다. HTML sidecar에는 프로필 ID, package ID, 표시 이름, 허용 목록에 있는 비민감 빌드 옵션만 들어가며, 서명 키·개인 키·비밀번호·토큰·인증서 비밀은 들어가지 않습니다. 같은 컴퓨터에서 프로필을 선택해 HTML 제목을 바꾸고 빌드하면 앱 정체성이 유지됩니다. 소유자는 시험 기기에서 제목 변경 업데이트 후 같은 앱과 데이터가 유지됐다고 보고했습니다([프로필 구현](../cli/c2a/profiles.py), [빌드 구현](../cli/c2a/build.py), [프로필/빌드 테스트](../tests/test_p2_build.py), [sidecar 테스트](../tests/test_p2_profiles.py), [소유자 보고 P2 결과](device-test-log.md)).

sidecar는 서명 키를 옮기는 백업이 아닙니다. 다른 컴퓨터에서 새 키로 빌드한 같은 package는 원래 키로 서명된 설치본을 업데이트할 수 없어 Android `UPDATE_INCOMPATIBLE` 오류가 발생합니다. c2a는 기존 앱을 자동 제거하지 않습니다. 앱을 제거하면 데이터가 삭제될 수 있습니다. 프로필 레지스트리와 sidecar를 모두 잃고 정확히 일치하는 로컬 상태/인증서로 확인된 복구 후보도 없다면 원래 서명 정체성을 재현할 수 없습니다. 키 백업과 PC 간 연속성은 v0.2 범위 밖입니다([키 처리](../cli/c2a/state.py), [ADB 오류 처리](../cli/c2a/adb.py), [프로필 복구](../cli/c2a/profiles.py), [설치 테스트](../tests/test_adb.py)).

## 2. 앱 삭제와 WebView localStorage

Android는 앱을 삭제할 때 앱별 저장소 파일을 제거합니다([Android 앱별 저장소 공식 문서](https://developer.android.com/training/data-storage/app-specific)). c2a는 HTML 앱의 WebView `localStorage`를 내보내거나 백업·이전하지 않습니다. 이 프로젝트에서 앱 삭제 후 재설치 시 WebView `localStorage`가 어떻게 되는지는 **검증하지 않았으므로**, 앱 데이터가 사라질 위험이 있다고 보고 앱을 삭제하거나 데이터를 지우기 전에 중요한 사용자 데이터를 내보내세요. P0 localStorage 지속성 검사는 계속 `PENDING`이며, 소유자 보고 P2 테스트는 삭제·재설치가 아니라 같은 앱의 제목 변경 업데이트를 다룹니다([실기 테스트 로그](device-test-log.md)).

## 3. 임시 LAN QR 전달

휴대폰 공유는 사용자가 켠 경우에만 시작되며 완료된 APK만 임시 평문 HTTP 리스너로 제공합니다. bearer token은 **10분** 후 만료되고 완료된 다운로드는 **1회**만 허용됩니다. 같은 Wi-Fi에서 QR 코드나 링크를 얻은 사람이 먼저 다운로드할 수 있습니다. 방화벽에서 개인 네트워크의 c2a를 허용해야 할 수 있고, 게스트 Wi-Fi나 AP/client isolation 때문에 휴대폰에서 PC로 접속하지 못할 수 있습니다. QR 전달은 암호화나 기기 인증 수단이 아닙니다. 소유자는 2026-12-15 Windows + Samsung SM-S942N에서 같은 Wi-Fi QR 다운로드와 설치가 성공했고 해당 환경에서는 방화벽 차단이 없었다고 보고했습니다([공유 구현](../cli/c2a/web/share.py), [공유/API 테스트](../tests/test_web_share.py), [브라우저 테스트](../tests/test_p3_playwright.py), [소유자 보고 P3 결과](device-test-log.md)).

## 4. ADB 설치와 호스트 설정

ADB 탐지와 설치는 USB만 지원합니다. 무선 ADB와 logcat 수집/스트리밍은 지원하지 않습니다. 승인되지 않은 기기는 USB 디버깅 승인이 필요하다고 표시되며, 오프라인 기기는 설치 대상으로 선택할 수 없습니다. ADB 가용성과 USB 드라이버 동작은 호스트 운영체제와 기기에 따라 달라집니다. 선택형 관리형 Platform-Tools 다운로드에는 라이선스와 출처에 대한 명시적 동의가 필요합니다. 이미 설치된 시스템 ADB는 이 다운로드 없이 사용할 수 있습니다. 소유자는 2026-12-15 Windows + Samsung SM-S942N에서 관리형 ADB 동의/다운로드, 기기 선택, 빌드, 설치, 실행까지 통과했다고 보고했습니다([ADB 구현](../cli/c2a/adb.py), [도구 공급 구현](../cli/c2a/toolchain.py), [ADB/도구 공급 테스트](../tests/test_adb.py), [소유자 보고 P5 결과](device-test-log.md)).

## 5. 입력 파일과 네트워크 의존 리소스

빌드 입력은 **독립 HTML 파일 1개**입니다. 폴더나 ZIP 프로젝트 묶음은 가져오지 않습니다. 상대 파일 참조는 `MULTI_FILE`로 보고될 수 있고 명시적 다중 파일 허용 옵션이 필요할 수 있습니다. 참조 파일을 자동으로 하나의 파일에 포함하지는 않습니다. 외부 CDN 리소스는 계속 원격에 남으므로 CDN에 의존하는 앱은 오프라인에서 해당 리소스를 불러올 수 없습니다. `CDN_DEPENDENCE`는 알려진 CDN 호스트 일부를 인식하는 검사 경고이지, 오프라인 캐시나 접속 가능성 확인이 아닙니다([빌드 경로](../cli/c2a/build.py), [inspect 구현](../cli/c2a/analyze.py), [inspect 테스트](../tests/test_analyze.py), [v0.3 범위](v0.2-spec.md)).

## 6. Inspect 경고 코드와 근거

경고는 제공된 HTML과 스크립트를 살펴보는 휴리스틱입니다. 감지만으로 기능 실패나 원격 서비스 접속 가능성을 확정하지 않습니다. 아래 순서는 `analyze.py`가 경고를 내보내는 순서와 같습니다. `CANVAS_ONLY_API`, `MEDIA_NO_SEEK`, `SERVICE_WORKER`, `BIG_DATA_URI`, `REACT_19_API_ON_18` **5개 코드는 직접 경고 코드 assertion이 없습니다**. 현재 감지 조건은 소스에서 확인했지만 `test_analyze.py`에 전용 직접 경고 assertion이 없습니다.

| 코드 | 현재 감지 조건 | 근거 |
|---|---|---|
| `CLEARTEXT_CDN` | 감지된 `http://` 참조를 가려서 보고합니다. 모든 HTTP 호스트가 CDN이라는 뜻은 아닙니다. | [analyze.py](../cli/c2a/analyze.py), [참조 테스트](../tests/test_analyze.py) |
| `MULTI_FILE` | 마크업, CSS, script/module 로딩의 상대 참조를 감지합니다. 명시적 허용 옵션이 없으면 필수 상대 참조 때문에 빌드가 중단될 수 있습니다. | [analyze.py](../cli/c2a/analyze.py), [다중 파일 테스트](../tests/test_analyze.py) |
| `CANVAS_ONLY_API` | `window.gemini`, Google generative-language endpoint 등 일부 Google/Gemini API 표식을 감지합니다. 직접 경고 코드 assertion은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 assertion이 없는 테스트 파일](../tests/test_analyze.py) |
| `CDN_DEPENDENCE` | 알려진 외부 script, stylesheet, module-preload 또는 script/style preload 리소스를 표시합니다. 실행 리소스는 stylesheet만 있는 경우보다 높은 신뢰도로 표시됩니다. | [analyze.py](../cli/c2a/analyze.py), [CDN 테스트](../tests/test_analyze.py) |
| `KEYBOARD_ONLY` | 키보드 입력 신호, 상호작용 표면, 감지된 포인터 신호 부재가 함께 필요합니다. 키보드 전용이라는 명시적 안내가 있으면 신뢰도가 높아집니다. | [analyze.py](../cli/c2a/analyze.py), [키보드 테스트](../tests/test_analyze.py) |
| `API_KEY_EMBEDDED` | 제공자 형식에 맞는 내장 키 값을 감지하고 경고 상세/리포트에서 일치한 비밀 값을 가립니다. 클라이언트 HTML의 키를 비밀로 만들어 주지는 않습니다. | [analyze.py](../cli/c2a/analyze.py), [키 가림 테스트](../tests/test_analyze.py) |
| `API_KEY_PLACEHOLDER` | 인식된 자리표시자 값과 실제 제공자 키를 구분합니다. 자리표시자가 실행 시 교체될지는 검증하지 않습니다. | [analyze.py](../cli/c2a/analyze.py), [API 키 테스트](../tests/test_analyze.py) |
| `API_KEY_PROMPT` | API 키를 요청하는 것처럼 보이는 제공자별 코드/입력 필드를 표시합니다. 일반 매개변수 테스트는 있지만 이 코드만을 겨냥한 별도 테스트 이름은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [API 키 테스트](../tests/test_analyze.py) |
| `WIDE_LAYOUT` | 넓은 CSS/Tailwind 너비를 보고합니다. `.container max-width`는 **1024px 이상**일 때만 감지하며 너비 값은 최대 **5개**까지 나열합니다. | [analyze.py](../cli/c2a/analyze.py), [1024px 임계값/너비 테스트](../tests/test_analyze.py) |
| `MEDIA_NO_SEEK` | 실제 `<audio>` 또는 `<video>` 태그가 있으면 경고합니다. seek 동작을 시험하지는 않습니다. 직접 경고 코드 assertion은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [미디어 테스트](../tests/test_analyze.py) |
| `MEDIA_AUTOPLAY` | 실제 `<audio autoplay>` 또는 `<video autoplay>` 속성이 있어야 감지합니다. UI 제안은 자동 적용되지 않습니다. | [analyze.py](../cli/c2a/analyze.py), [자동 재생 테스트](../tests/test_analyze.py), [웹 제안 테스트](../tests/test_p4_playwright.py) |
| `SERVICE_WORKER` | script 텍스트에서 service worker 및 일부 Worker/SharedWorker 표식을 찾습니다. 직접 경고 코드 assertion은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 assertion이 없는 테스트 파일](../tests/test_analyze.py) |
| `BIG_DATA_URI` | `data:` 뒤에 **100,000자 이상**이 이어지는 경우 감지합니다. 디코딩된 바이트를 재는 것이 아니라 문자 수 휴리스틱입니다. 직접 경고 코드 assertion은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [직접 assertion이 없는 테스트 파일](../tests/test_analyze.py) |
| `REACT_19_API_ON_18` | `use()`와 `useOptimistic()` 등을 포함한 일부 React 19 URL/API 표식을 감지합니다. 직접 경고 코드 assertion은 없습니다. | [analyze.py](../cli/c2a/analyze.py), [이 코드 직접 assertion이 없는 React 테스트](../tests/test_analyze.py) |

## 7. 화면 켜짐 및 미디어 옵션

`keepScreenOn`과 `mediaAutoplay`는 선택 기능이며 기본값은 `false`입니다. 화면을 계속 켜 두면 배터리 소모가 늘 수 있습니다. 미디어 자동 재생을 허용하면 소리를 포함해 재생이 시작될 수 있습니다. 소유자는 2026-12-15 `keepScreenOn`을 켠 빌드가 화면 꺼짐 **15초** 설정에서도 화면을 유지했다고 보고했습니다. 이 보고는 자동 재생 동작을 시험한 것은 아닙니다([셸 구현](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt), [P4 테스트](../tests/test_p4_playwright.py), [소유자 보고 결과](device-test-log.md)).

## 8. 의도적으로 열지 않은 설정

v0.2에서는 `overscroll`, `longPress`, `backExitMode`, `externalLinks` 제어를 제공하지 않습니다. 빌드 옵션으로 cleartext 예외, mixed content, file/universal access, WebView debugging, JavaScript bridge 노출 확대도 열지 않습니다. P4 정본은 `keepScreenOn`과 `mediaAutoplay` 두 플래그만 허용합니다([P4 정본](v0.2-spec.md), [빌드 옵션](../cli/c2a/build.py), [WebView 셸](../shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt)).

## 9. 검증 기록

소유자는 2026-12-15 Samsung SM-S942N에서 P2 프로필 업데이트, P3 같은 Wi-Fi QR 흐름, P4 `keepScreenOn`, P5 Windows ADB 빌드/설치/실행 게이트가 통과했다고 보고했습니다. 이는 소유자 보고 기록이며 별도 화면 캡처나 로그를 독립 확인한 결과는 아닙니다. P0 실기 확인은 계속 `PENDING`입니다([실기 테스트 로그](device-test-log.md)).