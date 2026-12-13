# Canvas → APK 초고속 변환기 (`c2a`) — 통합 설계 v2

> **한 줄 정의**: Gemini Canvas / Claude Artifacts에서 나온 **단일 HTML**을 넣으면, PC 기준 레이아웃을 폰 화면에 맞게 보정하고 **네이티브 앱처럼 동작하는 .apk**를 몇 초 안에 뽑아주는 도구. 1차는 로컬 CLI, 2차는 웹 UI.
>
> **문서 성격**: 수창 님 원안(1페이지 MVP) + 대화에서 짚은 보완점 + 추가 기술 조사(2026-12-12 기준)를 하나로 합친 **마스터 설계**. 개발 착수 시 이 문서만 보고 P0를 시작할 수 있게 썼다.
>
> **표기 규칙**: `[확인]` 공식 문서·소스·실측으로 확인됨 / `[추정]` 근거는 있으나 이 환경에서 측정·검증하지 못함 / `[미검증]` 가설. **P0/P1에서 반드시 실기 검증할 항목은 `⚑`** 표시.
>
> **조사·집필 시점**: 2026-12-12 (KST). 버전은 이 날짜 기준.
>
> **개정 이력**: ① 2026-12-12 정정 13건(§3.6 인증서 영속, §7.1 절대 클래스명 등). ② 같은 날 `c2a 검토 상세본`의 **차단급 B1~B12 · 중간 M1~M12 · 낮음 L**을 전부 반영하고, 사용자 확정 2건(**B1 아이콘 A안 = `minSdk 24` + 레거시 PNG 5장 병행**, **B9 React 런타임 A안 = UMD 자동 주입 + `--strict` 계열 오류**)을 §13에 박았다. 항목별 반영 위치는 **부록 D 대장**에 있다(누락 검사용). ③ 같은 날 `c2a 재검토 상세본`의 **잔여 R1~R6 + 소소한 것 7건**을 반영했다(픽스처 06 분리, SAF 소유권·`pendingSaf` 1건, 백업 `app_webview/`·`allowBackup` 값 패치, React 주입 멱등·위치·18.x 검증, `icacls (R,W)`, P2 동적 Host + HttpOnly 쿠키). ④ P0-4 승인 결정으로 §7.3.3의 카메라 캡처 파일 정리 정책을 **24시간 lease**로 확정했다. 이전 규칙과의 차이는 WebView URI 소비 완료 신호가 없어 즉시 삭제가 안전하지 않다는 점이며, 소유자 승인에 따라 보존 상한·갱신·회수 규칙을 문서화했다.
> **개정(2026-12-13, P2-3)**: 설치 안내와 report를 최종 산출 APK 기준으로 동기화했다. Build Tools 36.0.0 `aapt2 dump badging`의 4개 권한 항목과 `dump xmltree`/`dump permissions` 간 READ 항목 차이를 기록하고, Android 9 이하 원격 다운로드 런타임 권한·SAF/MediaStore·`allowBackup`·설치 화면 출처 한계를 §12 및 부록 D에 추가했다.

---

## 0. 결론 요약 (먼저 읽을 5줄)

1. **원안의 뼈대(셸 APK 1개 사전 빌드 + 매 요청 리패킹 + 서명)는 그대로 유효하다.** 다만 매 요청 경로에서 `apktool`을 쓰면 "2~3초"가 아니라 5~10초가 되고, 리소스 재인코딩으로 간헐적 실패가 난다. `[확인]`
2. **매 요청 경로는 "ZIP 외과수술 + AXML 값 패치 + zipalign + v2 서명"으로 바꿔야 한다.** 이 경로는 비-JVM 구간이 **실측 25~30ms**이고, 실패 지점이 명확하며, `resources.arsc`를 건드리지 않아 깨질 여지가 적다. `[확인: 실측]`
3. **`WebViewAssetLoader`(`https://appassets.androidplatform.net/assets/index.html`)는 선택이 아니라 필수다.** `file://`는 Origin이 `null`이라 ESM·스토리지·Canvas 픽셀 읽기가 깨진다. `[확인]`
4. **"진짜 앱 티"는 리패커가 아니라 셸에서 결정된다.** safe-area 처리, alert/confirm 네이티브화, `blob:` 다운로드, 뒤로가기, 테마색/스플래시, 다크모드 — 이 7개가 전부 셸 코드 일이다. `[확인]`
5. **결정 6건은 이미 확정됐다**(§13): ① 로컬 CLI 우선 ② 경로 C → 경로 D 스파이크 ③ 앱별 HKDF 파생키 + 인증서 영속 ④ 적응형 2장 **+ 레거시 5장 병행**(B1 A안) ⑤ **React 런타임 UMD 자동 주입**(B9 A안) ⑥ JSX 사전 트랜스파일. 남은 건 **문서가 아니라 실기 측정**이다(계획서 부록 E의 12개).

---

## 1. 제품 정의

### 1.1 목표 / 비목표 (원안 유지)

| 구분 | 내용 | 판정 |
|---|---|---|
| 목표 | 단일 HTML → **모바일 보정** → **단독 실행되는 안드로이드 .apk**를 수 초 내 산출 | 유지 |
| 목표 | 폰에서 **"진짜 안드로이드 앱처럼"** 보이고 동작(스플래시·상태바·뒤로가기·파일저장·다이얼로그) | **강화**(§3.5) |
| 목표 | 산출물은 **파일로 소장**(APK 다운로드) | 유지 |
| 비목표 | iOS `.ipa` | 유지 |
| 비목표 | Play Store 출시/심사 대응 | 유지 |
| 비목표 | 요청마다 Gradle 풀 컴파일 | 유지 |
| 비목표 | 카메라/블루투스 등 네이티브 권한 연동 | 유지(단, 파일 선택·저장은 "앱 티"의 일부라 포함) |

### 1.2 포지션 (누구의 어떤 문제를 푸는가)

**타깃 사용자**: Gemini Canvas / Claude Artifacts로 "쓸 만한 웹앱"을 만든 사람. 문제는 딱 두 가지다.

- **문제 ①**: 결과물이 **PC 화면 기준**이라 폰에서 사이드바가 화면 반을 먹고, 버튼이 작고, `hover`가 안 먹고, 가로로 삐져나온다.
- **문제 ②**: 결과물이 브라우저 탭 안에 있어서 **"내 앱"이 아니다**. 공유 링크는 로그인이 필요하거나(`g.co/gemini/share`는 gemini.google.com에서만 열림 `[확인: S24]`), 오프라인에서 안 열린다.

`c2a`는 이 둘을 한 번에 푼다: **모바일 보정 + APK 소장**. 기존 "웹사이트→APK" 도구들은 URL/PWA를 감싸는 데 최적화돼 있고(§4.4), **"AI가 만든 단일 HTML의 PC 레이아웃을 폰 앱으로 재해석"** 하는 데는 아무도 최적화하지 않았다. 그게 빈칸이다.

---

## 2. 원안 명세와 항목별 판정

원안(수창 님 1페이지 MVP)을 그대로 옮기고, 각 항목에 **유지 / 수정 / 폐기** 판정을 붙였다.

### 2.1 유저 플로우 (3단계) — 유지

> 용어: 패처 레벨(**L0/L1/L2**, §6.3)과 셸의 safe-area 정책(**`safe=pad|immersive`**, §3.2)은 서로 다른 축이다.

| 단계 | 원안 | 판정 |
|---|---|---|
| 입력 | `.html` 업로드 또는 코드 붙여넣기 + 앱 이름 + 아이콘(PNG 또는 이모지/배경색 자동 생성) + 화면 방향(세로 고정/자동) | **유지**. 단, Canvas는 "다운로드 버튼"이 없어 **붙여넣기가 주 경로**다(§4.3). 아이콘은 "PNG / 이모지 / 글자+배경색" 3택. |
| 변환 | HTML 모바일 보정 → 템플릿 APK 리패키징 → 서명 | **유지**(구현 방식 수정, §4.1) |
| 출력 | `.apk` 즉시 다운로드 (+ 모바일 프레임 미리보기) | **유지**. 미리보기는 "근사"임을 명시(브라우저 ≠ WebView). |

### 2.2 핵심 구조 3조각 — 판정

| 조각 | 원안 | 판정 |
|---|---|---|
| ① HTML 모바일 패처 | viewport 강제 주입, 노치/내비바 회피, `overflow-x: hidden`, 터치 하이라이트 제거, CDN "인터넷 필요" 배지 | **수정**. `overflow-x:hidden`은 *증상*만 가리고 레이아웃은 여전히 PC 폭이다. **safe-area는 CSS가 아니라 셸에서 처리**(§6.2), `overflow-x`는 `clip` + 원인 리포트로 대체. |
| ② 템플릿 WebView 셸 | `assets/index.html` 로드, `javaScriptEnabled`, `domStorageEnabled`, 뒤로가기 `goBack()` | **수정**. 로드는 `file://`가 아니라 `WebViewAssetLoader`(`https://appassets...`) — 필수. 뒤로가기는 `goBack()` + **SPA 모달 우선 + 두 번 눌러 종료**. |
| ③ 초고속 리패커 | `apktool d` → 파일 3종 교체 → `apktool b` → `zipalign` → `apksigner` | **수정(핵심)**. 매 요청에 `apktool` 금지. ZIP 외과수술 + AXML 값 패치(§8). `apktool`은 **템플릿 1회 베이킹**에만 쓴다. |

### 2.3 구현 단계 — 유지 + 수용 기준 추가

원안 `P0(셸 1개) → P1(CLI) → P2(웹 UI)`를 그대로 가되, 각 단계에 **실기 수용 테스트**를 붙였다(§11). "완료 문구"가 아니라 **폰에서 눈으로 확인되는 것**이 기준이다.

---

## 3. 대화에서 짚은 보완점 7개 → 설계 반영

각 항목: **문제 → 결정 → 구현 지점**.

### 3.1 `WebViewAssetLoader` 필수 (`file://`의 Origin `null` 문제)

- **문제** `[확인]`: `file:///android_asset/index.html`은 origin이 `null`이다. 그 결과 ① `<script type="module">`/import map이 CORS로 막히고, ② `localStorage`/`indexedDB` 접근이 `SecurityError`로 죽고, ③ `canvas.getImageData()`가 tainted로 막히며, ④ `crypto.subtle`·클립보드 같은 secure-context API가 없다.
- **결정**: `WebViewAssetLoader`로 `https://appassets.androidplatform.net/assets/index.html`에서 서빙. 이 도메인은 안드로이드가 예약한 "가로채기 전용" 도메인이라 실제 네트워크로 나가지 않는다. `[확인: S8]`
- **부수 효과(좋음)**: secure context가 되므로 Service Worker, `navigator.clipboard`, `crypto.subtle`, `window.isSecureContext === true`가 전부 정상. Canvas/Artifacts 코드가 브라우저에서 기대하던 동작을 그대로 얻는다.
- **주의**: `AssetsPathHandler`는 MIME을 `URLConnection.guessContentTypeFromName()`으로 추정한다. `.mjs`/`.wasm`/`.json`에서 MIME이 틀리면 ESM 로드가 "MIME type" 오류로 죽는다 → **커스텀 `PathHandler`로 확장자→MIME 표를 직접 준다**(§7.3). `⚑P0`

### 3.2 Android 14/15/16 Edge-to-Edge와 `env(safe-area-inset-*)`

- **문제** `[확인: S9,S10,S11,S12]`: WebView는 오랫동안 `env(safe-area-inset-*)`를 **항상 `0px`**로 보고했다(Chromium 이슈 40699457, 2020년 제기). 수정은 단계적으로 들어왔다.

| WebView 버전 | 내용 | 범위 |
|---|---|---|
| M136 | `displayCutout()`/`systemBars()`를 CSS safe-area로 노출 | **풀스크린 WebView 한정** |
| M139 | IME(키보드)가 visual viewport를 리사이즈 | 전체 |
| M140 | 내부 inset 리스너가 서로 덮어쓰던 버그 수정 (생태계가 기다린 지점) | 전체 |
| M144 | 풀스크린 여부와 무관하게 safe-area 노출 | 전체 |

- **현재(2026-12)**: 최신 WebView는 150대 `[확인: S20]`라 **업데이트된 기기에서는 `env()`가 동작**한다. 그러나 사용자 기기의 WebView는 Play 스토어 업데이트에 달려 있어 **구버전이 섞여 있다** `[확인: S11 커뮤니티 보고]`.
- **결정(2단)** — 정책 이름은 `safe=pad` / `safe=immersive`로 고정한다(패처 레벨 L0/L1/L2와 혼동 방지):
  - **`safe=pad` 기본(권장)**: 셸이 **WebView 자체에 systemBars inset만큼 padding**을 준다. HTML은 아무것도 안 해도 노치/내비바에 안 가린다. CSS 의존 0.
  - **`safe=immersive` 옵션**: "몰입 모드(edge-to-edge)" — WebView를 화면 끝까지 채우고, 셸이 `--c2a-inset-top/right/bottom/left` CSS 변수를 주입한다. HTML 쪽 CSS는 `var(--c2a-inset-top, env(safe-area-inset-top, 0px))` 패턴을 쓰면 **구·신 WebView 모두 커버** `[확인: S12가 쓰는 정확히 같은 패턴]`.
- **하지 말 것**: `windowOptOutEdgeToEdgeEnforcement`로 버티기. Android 15에서는 되지만 **Android 16(API 36)에서는 무시**된다. `[확인: S11,S13]`
- **주의**: WebView는 **자기 bounds와 실제로 겹치는 시스템 UI에 대해서만** non-zero inset을 준다. 부모 레이아웃에 padding을 주면 WebView가 보는 inset은 0이 된다(중복 계산 방지). 즉 **"decor padding"과 "WebView inset 전달"은 택일**이다. `[확인: S9]` `⚑P0`

### 3.3 리패커 속도·안정성 & 아이콘 함정

- **문제 A** `[확인: S1,S4]`: `apktool d`는 기본적으로 `classes.dex`까지 smali로 푼다 → 느리고 자주 깨진다. `--no-src`(v2의 `-s`)로 dex를 건너뛰어야 한다. 다만 v3부터 **고급 옵션의 단축 플래그가 제거**돼 `--no-src` 롱폼만 쓴다. `[확인: S1]`
- **문제 B** `[확인: S3]`: `resources.arsc`를 **재인코딩**하는 순간부터 위험이 시작된다(경고·실패·정렬 깨짐). Android 11(API 30) 이상은 `resources.arsc`가 **무압축 + 4바이트 정렬**이어야 설치된다. `apktool`이 압축해서 빌드하면 `INSTALL_FAILED_... resources.arsc ... 4-byte boundary`로 죽는다. `[확인: S14,S3]`
- **문제 C** `[확인]`: 요즘 템플릿은 `mipmap-anydpi-v26/ic_launcher.xml`(Adaptive Icon)을 우선 읽는다. 밀도별 PNG만 바꿔치기하면 **API 26+에서 기본 아이콘이 그대로 뜬다**.
- **문제 D(검토 B1, `minSdk 24`의 반대편)** `[확인]`: `minSdk 24`를 유지하는데 템플릿에 `mipmap-anydpi-v26/`(적응형)만 있으면 **API 24~25는 적응형 아이콘을 못 읽어 기본 아이콘이 뜬다**. 게다가 P0의 "런처 2종 확인"은 최신 폰만 보면 그대로 통과한다 — **거짓 통과**다.
- **결정(B1 A안 확정, 2026-12-12)** — `minSdk 24` 유지 + **두 벌을 모두 교체**:
  - **매 요청 경로에서 `apktool` 제거**(§8). `apktool`은 템플릿 1회 베이킹 시에만.
  - 적응형(API 26+): 템플릿의 `mipmap-anydpi-v26/ic_launcher.xml`(고정) + `ic_launcher_foreground/background.png` **2장 × 5밀도 = 10장**.
  - 레거시(API 24~25, 그리고 적응형을 무시하는 일부 서드파티 런처): `mipmap-*/ic_launcher.png` **5장 = 48/72/96/144/192px**.
  - **리패커 교체 대상 = 15장**(10 + 5). `template/manifest.json`의 `contract`에 `iconLegacy` 배열을 추가하고, P1-3가 적응형 fg+bg에서 **레거시 합성본**(같은 `--icon-fit` 규칙, §9.2)을 만들어 같은 실행에서 함께 낸다(§9.2).
  - B안(`minSdk 26`)/C안(`minSdk 29`)은 **버리지 않고 기록만** 한다: API 26~28에는 여전히 MediaStore Downloads가 없어 SAF 경로가 남으므로 단순화 효과가 절반이고, C안은 구기기 포기다(ADR-010).

### 3.4 `maximum-scale=1.0` 강제 & 뒤로가기

- **문제**: 핀치 줌을 막으면 차트·문서·코드류 HTML이 답답해진다. `goBack()`만 있으면 SPA의 모달/드로어에서 뒤로가기가 앱을 꺼버린다.
- **결정**:
  - viewport는 `width=device-width, initial-scale=1`까지만. **`maximum-scale`/`user-scalable=no`는 기본 미주입**, "핀치 줌 잠금" 옵션으로만 넣는다(게임/키오스크용).
  - 확대 **버튼**(웹뷰 티)은 항상 숨긴다(`setDisplayZoomControls(false)`). 핀치 줌은 `--zoom`으로 결정한다 — `free`(기본)는 `setSupportZoom(true)`, `lock`은 `setSupportZoom(false)` + viewport `maximum-scale=1`(이중 방어). 구현 분기는 §7.2(B4).
  - 뒤로가기 우선순위: **① 앱이 등록한 `window.__c2a._back()`(모달 닫기) → ② `webView.canGoBack()` → ③ 2초 내 두 번 누르면 종료 토스트**.
  - `about:blank` 히스토리 오염 방지: 초기 로드 후 `webView.clearHistory()`.

### 3.5 "웹뷰 껍데기" 탈출 — 변환 + 네이티브 브리지

이게 제품의 승부처다. 4개 축으로 정리한다.

| 축 | 문제 | 결정 |
|---|---|---|
| **레이아웃** | PC용 사이드바/고정폭/작은 버튼 → "축소판 웹사이트" 티 | **결정론적 CSS 패치(L1)** + **선택적 AI 리팩터링(L2)** (§6.3) |
| **네이티브 동작** | `alert/confirm/prompt` 투박, `blob:` 다운로드 무반응, 클립보드/공유/파일선택 무반응 | **JS 브리지 + WebChromeClient/DownloadListener** (§7.4) |
| **크롬(OS 표면)** | 흰 깜빡임, 회색 상태바, 스플래시 없음 | `theme-color` 추출 → 스플래시/상태바/루트 배경 동기화 (§9) |
| **영속성** | 재시작하면 초기화 | `domStorageEnabled` + `databaseEnabled`(deprecated) → localStorage/IndexedDB 정상. **Artifacts 코드는 원래 스토리지를 못 쓰므로, APK로 오면 오히려 기능이 늘어난다** `[확인: S25]` |

### 3.6 서명 키(Keystore) 유지 정책

- **문제** `[확인]`: 매번 임시 랜덤 키로 서명하면, 같은 패키지로 재빌드해도 서명이 달라 **덮어쓰기 업데이트가 거부**된다(`INSTALL_FAILED_UPDATE_INCOMPATIBLE`). 사용자는 앱을 지우고 다시 깔아야 하고, 그때 **localStorage 데이터가 날아간다**(앱 데이터 삭제).
- **결정**: **패키지명에서 결정적으로 파생한 키**. `HKDF-SHA256(masterSecret, "c2a-sign-v1|" + packageName)` → ECDSA P-256 → 자체서명 인증서 → PKCS#12. 장점: ① 같은 앱은 언제나 같은 키(업데이트 가능), ② 앱마다 다른 키(전체 유출 반경 축소), ③ DB 불필요(결정적). `[추정: 표준 기법, P1에서 apksigner 수용 여부 실측]` `⚑P1`
- 대안 비교는 §10.

> **⚠️ 검토 B10 보강(2026-12-12)**: p12 **비밀번호·alias 규칙의 단일 출처는 P1-5**다(계획서 §P1-5). 이 문서·계획서 어디에도 별도 규칙을 두지 않는다 — `alias=c2a`, 비밀번호 `c2a-<pkg>`(결정적·비밀 아님), 파일 권한이 실제 방어선. Windows에서는 0600이 무효이므로 **`icacls` ACL(소유자만 R/W, 상속 제거) 또는 DPAPI 암호화** 중 하나를 P1-5에서 구현한다.

> **⚠️ 정정(2026-12-12, 실측)**: HKDF로 **키**는 결정적으로 파생되지만, 그 키로 **자체서명 인증서를 ECDSA로 만들면 매번 서명 난수(k)가 달라져 인증서 DER 바이트가 매번 달라진다**(같은 키·같은 serial·같은 유효기간으로 2회 생성 → DER 불일치. 이 샌드박스 `cryptography 49.0.0` 실측: EC cert 301B, 2회 상이 / RSA PKCS#1 v1.5는 2회 동일 698B). 안드로이드는 **인증서 바이트**로 서명자를 비교하므로, 인증서를 매번 새로 만들면 같은 키여도 `INSTALL_FAILED_UPDATE_INCOMPATIBLE`이 난다. → **결정 보강**: ① 키는 HKDF 파생(그대로), ② 인증서는 최초 1회 생성 후 `C2A_HOME/keys/<pkg>.p12`(기본 `~/.c2a`, 0600 / Windows는 `icacls`·DPAPI)로 **영속**, ③ `state/<pkg>.json`에 `certSha256`을 기록해 드리프트를 감지, ④ 로컬 상태 없이 재현하고 싶으면 RSA-2048 결정적 키 + PKCS#1 v1.5(서명 결정적) 또는 RFC 6979 EC를 P1-5b 스파이크로. `⚑P1`

### 3.7 웹 서비스화(P2) 장애물

- **결정**: **로컬 CLI(P1)로 엔진을 완성한 뒤** 그 엔진을 큐 서버로 올린다. 서버는 "변환"이 아니라 **"이미 검증된 파이프라인의 실행기"**가 된다.
- 장애물 목록·대응은 §12. (OOM/타임아웃, 악성 HTML, 미리보기 XSS, 사이드로드 이탈률, 남용)

---

## 4. 추가 조사 결과

### 4.1 리패킹 기술 5경로 비교 (핵심 조사 ①)

| # | 경로 | 필요 런타임 | 예상 소요 `[추정]` | 깨질 지점 | 판정 |
|---|---|---|---|---|---|
| **A** | `apktool d --no-src` → 파일 교체 → `apktool b` | JVM(apktool 3.0.3) | **2~10초** (`assets`/PNG 크기·리소스 수에 비례) | `resources.arsc` 재인코딩, `doNotCompress` 누락 → 압축된 arsc, XML 라운드트립 실패 | **템플릿 베이킹 전용** |
| **B** | APKEditor `d` → JSON/raw 수정 → `b` | JVM + ARSCLib | 1~4초 | ARSCLib 버전 의존, 대형 리소스에서 느림 | 폴백 |
| **C** | **ZIP 외과수술 + AXML 값 패치 + `zipalign` + `apksigner`** | Python + build-tools(apksigner=JVM) | **비-JVM 25~30ms(실측) + 서명 0.6~1.5초** | AXML 속성 순서, arsc 압축/정렬, 서명 순서 | **P1 권장** |
| **D** | C에서 `zipalign`·v2 서명까지 **네이티브/Python**으로 (REapk 등) | **JVM 불필요** | **50~150ms** `[추정]` | 라이브러리 성숙도(REapk: 2026-06 공개, ★17) `[확인: S5]` | P1.5 스파이크 |
| **E** | `aapt2 link`로 매 요청 리소스+매니페스트를 **새로 링크** | aapt2(네이티브) | 200~500ms `[추정]` | 사전 컴파일된 `res/` flat 파일 관리 | 안정성 우선 대안 |

**왜 C가 정답인가** — 실측(이 샌드박스, 4 vCPU, Python 3.12.16, 2026-12-12):

| 측정 항목 | 조건 | 결과 |
|---|---|---|
| AXML string pool 재작성 | 676개 문자열, UTF-8 / UTF-16 | **0.38ms / 0.32ms** (pool 24.8KB / 45.5KB) |
| ZIP 전체 재작성 | 템플릿 1.47MB, 64 엔트리, `assets/index.html` 교체 포함 | **25.3ms** |
| HTML DEFLATE | 1.39MB HTML | level1 2.9ms→141KB / level6 6.0ms→118KB / level9 13.3ms→104KB |

즉 **"패치 + 다시 묶기"는 25~30ms대**다. 진짜 병목은 **서명(JVM 기동)** 이다. `apksigner`는 JVM을 띄우므로 요청당 0.5~1.5초가 붙는다 `[추정 — P1에서 실측]`. 이 1초를 없애는 것이 D 경로(무JVM v2 서명)이고, 그래서 "2~3초 컷"이 아니라 **"0.2초 컷"** 까지 노릴 수 있다.

**실무 선례(패턴 검증됨)** `[확인]`:
- `jayluxferro/APKProxyHelper`: "**패치는 디코딩이 필요 없다**" — zip surgery로 AXML/arsc를 건드리고 `zipalign -p 4` + `apksigner`. "apktool 2.10이 정상 바이너리 XML을 못 풀어서(`Could not decode file, replacing by FALSE value`) 재빌드가 아예 불가능한 APK가 있다"는 이유까지 문서화. `[S6]`
- `flipphoneguy/apk-editor`: **APK에서 `AndroidManifest.xml` 하나만** 꺼내 `pyaxml`로 고쳐 되넣고 `zipalign`+`apksigner`. **고정 서명 키**로 "다시 편집해도 업데이트로 설치된다". 우리 설계와 사실상 동일. `[S7]`
- `JRBusiness/REapk`: Python만으로 AXML/DEX 파싱, **zipalign·v2/v3 서명까지** 수행(`apk.save()`), MIT. `[S5]`

**AXML 패치의 진짜 함정** `[확인: S30]`: 매니페스트에 **속성을 "추가"** 할 때는 `resource id 오름차순 정렬`을 지켜야 한다(`AttributeResolution.cpp`가 두 배열을 merge-walk 하면서 순서가 틀린 속성을 **조용히 건너뛴다**; `aapt2 dump xmltree`에는 보인다). → **설계 회피책: 템플릿 매니페스트에 필요한 속성을 전부 넣어 두고, 요청 시에는 "값"만 바꾼다.** 추가/삭제가 없으면 정렬 문제가 발생하지 않는다.

### 4.2 Android WebView 공식 스펙 (핵심 조사 ②)

**WebViewAssetLoader** `[확인: S8]`
- 기본 도메인 `appassets.androidplatform.net`은 "앱 자산 가로채기용으로 예약된 미사용 도메인".
- 사용: `Builder().addPathHandler("/assets/", AssetsPathHandler(ctx))` → `WebViewClient.shouldInterceptRequest`에서 `assetLoader.shouldInterceptRequest(request.url)`.
- **`@WorkerThread`** 에서 호출된다. 핸들러 안에서 UI/뷰 접근 금지.
- 2026-12-02 릴리스에서 `about:blank`/`data:`/`blob:` 같은 opaque URI에서 NPE가 나던 버그 수정 → **`androidx.webkit:webkit:1.18.0` 이상 고정** 권장 `[확인: S20]`.
- `AssetHelper.openAsset`은 `InputStream`만 주고 **Range 요청을 지원하지 않는다** → `<video>`/`<audio>` **시킹 불가**(Google 이슈 283693355, 2023 제기·현재도 Assigned) `[확인: S18]`. 우회: JS에서 `fetch(url).then(r=>r.blob())` 후 `URL.createObjectURL` `[확인: S18 코멘트]`.

**Edge-to-Edge / insets** — §3.2 표 참조. 공식 문서 "Understand window insets in WebView"(2026-12-04 갱신)가 M136/M139/M144 타임라인의 1차 출처 `[확인: S9]`.

**Blob 다운로드** `[확인: S19]`
- `DownloadListener`는 `blob:`을 못 받는다. blob은 **렌더러 프로세스 메모리**에만 있고 DownloadManager는 별도 프로세스다.
- 정석 패턴(2026-07 커밋에서 그대로 씀): ① JS에서 `fetch(blobUrl)` → `arrayBuffer` → base64, ② `@JavascriptInterface`로 조각내어 전달(바인더 2MB 제한 회피), ③ 네이티브가 **MediaStore(`Downloads`)** 에 저장, ④ MIME은 `DownloadListener`의 추정값보다 **Blob의 `type`** 을 우선.
- MetaMask 모바일(2026)도 같은 방식 + `a[download]` 클릭 가로채기. **Web Share API는 WebView에 노출되지 않아** 별도 브리지가 필요하다. `[확인: S19]`

**기타 공식 사실**
- `WebSettingsCompat.setAlgorithmicDarkeningAllowed(true)` — WebView 105+에서 모든 안드로이드 버전 지원. targetSdk 33+에서는 `setForceDark`가 무효라 이 API가 유일. `[확인: S20]`
- `core-splashscreen:1.2.0`(2025-11-05) — `installSplashScreen()`, `windowSplashScreenBackground`, `windowSplashScreenAnimatedIcon`, `postSplashScreenTheme`. API 23+까지 Android 12 스플래시를 백포트. `[확인: S21]`
- 설치 하한: **Android 15/16/17 모두 `targetSdk ≥ 24`** 요구(미달 시 `INSTALL_FAILED_DEPRECATED_SDK_VERSION`). Play는 2026-08-31부터 신규/업데이트 **API 36** 요구(우리는 해당 없음). `[확인: S16,S17]`

### 4.3 Gemini Canvas / Claude Artifacts HTML 실제 패턴 (핵심 조사 ③)

**Gemini Canvas** `[확인: S23,S24]`
- **앱/웹페이지는 "다운로드" 버튼이 없다.** `Share & export`에 있는 건 Docs/Slides/PDF/Colab이고, 앱은 **`Code` 뷰에서 전체 복사**가 유일한 반출 경로다. → **입력 UX의 1순위는 "코드 붙여넣기"**.
- 공유 링크(`g.co/gemini/share`)는 **gemini.google.com에서만** 열린다 → "APK 소장"의 가치가 더 커진다.
- **Canvas 앱이 Gemini AI를 페이지 안에서 호출하면, 그 부분은 Canvas 밖에서 동작하지 않는다.** → 패처가 `window.gemini`/내부 API 호출을 감지해 **경고**해야 한다(V2에서 "AI 기능 제거" 리팩터링 옵션).
- 코드 형태(커뮤니티에 공유된 Canvas 지침 캡처 기준) `[확인: S26]`: HTML은 **Tailwind 클래스만** 사용, React는 **미리 로드된 Tailwind/lucide/shadcn/recharts를 import 없이** 쓴다고 가정. 즉 **Canvas React 산출물에는 `<script src="react">`가 없을 수 있다.**

**Claude Artifacts** `[확인: S25]`
- 샌드박스 iframe이 `allow-same-origin` 없이 돈다 → **`localStorage`/`sessionStorage`/`indexedDB`가 즉시 `SecurityError`**. 그래서 Artifacts 코드는 애초에 "저장"을 포기하고 짜여 있다.
- 외부 스크립트는 **`cdnjs.cloudflare.com`만 허용**(커뮤니티 다수 보고, 공식 문서 아님). React/Tailwind/Recharts/shadcn/lucide는 **런타임이 미리 로드**.
- React 아티팩트는 JSX를 브라우저에서 Babel로 컴파일한다.
- **따라서 `importmap`만 주입하면 JSX 문법에서 `SyntaxError` → 흰 화면**이 된다(§부록 B 의사코드의 원래 구멍). `c2a`는 두 갈래로 처리한다: (a) **CLI 단계에서 esbuild로 JSX를 미리 JS로 트랜스파일**(기본 — 폰 오프라인·로딩 속도 유리, Babel CDN 2.9MB·eval 제거), (b) esbuild가 없으면 **Babel 런타임 유지 폴백** + `JSX_RUNTIME_REQUIRED` 경고. `⚑P1`
  - **M10**: esbuild의 Windows 바이너리 패키지 이름은 **`@esbuild/win32-x64`**(npm optional dependency)다. `esbuild-windows-64`는 **옛 이름**이라 tarball URL이 404가 난다. 계획서 §9.4의 설치 경로도 이 이름으로 고정한다.
- **함의 2개**:
  1. Artifacts HTML을 APK로 옮기면 **스토리지가 새로 생긴다**(기능 증가). "설정 저장" 같은 게 원래 안 되던 앱이 되기 시작한다.
  2. 반대로 **미리 로드된 라이브러리를 못 받으면 빈 화면**이 된다 → `c2a`는 **"React/Artifacts 모드"** 를 두고 import map(+필요시 로컬 vendored React)을 주입해야 한다.

#### React 런타임 자동 주입 — **B9 A안 확정**(2026-12-12)

**문제**: JSX 사전 트랜스파일은 `React.createElement`를 만들 뿐 React 자체를 넣어주지 않는다. 분석기가 `NEEDS_RUNTIME`을 내도 빌드는 계속되므로, **빌드 성공 + 실행 시 `ReferenceError` + 흰 화면**이라는 거짓 성공이 난다(§6.1 원칙 3 위반).

**결정(A안)**
| 조건 | 동작 |
|---|---|
| `react.global=true`(코드에 `React.createElement` / `ReactDOM.createRoot` 있음) **그리고** 입력에 React `<script src>`가 없음 | 셸이 아니라 **패처가** UMD React + ReactDOM `<script src>`를 **자동 주입**. `report.transform.react = {mode:"inject", version:"18.3.1"}`, `offline.needed=true`, 경고 `REACT_RUNTIME_INJECTED`(info) |
| 같은 상태 + `--react off` | 주입하지 않고 경고 `NEEDS_RUNTIME`(warn) — 사용자가 명시적으로 거절한 경우만 |
| 같은 상태 + `--strict` 계열(`--strict`, `--strict-runtime`) | **오류 `E0205 REACT_RUNTIME_MISSING`으로 빌드 중단**(APK 미생성) |
| 이미 React 스크립트가 있음 | 아무것도 안 함(`mode:"present"`) |

- **UMD는 React 18.3.1로 고정**한다. `[확인]` **React 19는 UMD 빌드를 제거**했고(공식 업그레이드 가이드 "UMD builds removed", esm.sh 권장) `react@19/umd/*`는 404다. 그래서 "UMD 주입"은 18.3.1이 마지막 공식 선택지이고, 18 UMD에는 `ReactDOM.createRoot`가 있으므로 Canvas/Artifacts의 `createRoot` 코드도 돈다.
- 주입 URL(둘 다 SRI 없이 고정 버전): `https://unpkg.com/react@18.3.1/umd/react.production.min.js`, `https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js`.
- **주입 위치·멱등성(R4)**: `<head>` **끝이 아니라** ① 첫 `<meta charset>` 직후 → ② 없으면 첫 `<script>` 앞 → ③ 둘 다 없으면 `<head>` 시작. head 안 인라인 스크립트가 `React`를 쓰는 경우가 있기 때문이다. 두 태그는 `id="c2a-react"`/`id="c2a-react-dom"`으로 넣고, **재패치 때 둘 다 제거**한 뒤 다시 넣는다(하나만 지우면 ReactDOM이 중복되어 `createRoot`가 깨질 수 있다).
- **버전 검증(R4)**: `--react-version`은 `^18\.\d+\.\d+$`만 허용하고, `19.x` 등은 **`E0207 REACT_VERSION_UNSUPPORTED`** 로 빌드를 중단한다(19는 UMD 자체가 404라서 "빌드는 되는데 실행이 안 되는" 결과를 낸다).
- **한계 명시**: React 19 전용 API(`use()`, `ref` as prop, `defaultProps` 제거 등)를 쓰는 코드는 18 UMD에서 깨진다 → 감지 시 경고 `REACT_19_API_ON_18`(warn)을 내고, `--react esm`을 주면 UMD 대신 **esm.sh import map + `window.React` 심** 경로로 간다(V1.5, 기본 아님).
- `--react auto|inject|off|esm`(기본 `auto`) · `--react-version 18.3.1`(기본, **`18.x`만 허용** — `19`는 `E0207`). `auto`=`inject`와 같다.

**import map 병합 규칙(B9 후반)** — 두 번째 import map을 또 넣지 않는다
1. 입력에 `<script type="importmap">`가 **이미 있으면**: JSON을 파싱해 **그 맵에 병합**한다(기존 키가 이긴다 → 사용자 의도 우선). `id="c2a-importmap"`가 붙은 기존 맵이 우리가 이전에 넣은 것이면 같은 규칙으로 덮어쓴다.
2. 파싱 실패(주석·트레일링 콤마 등) → **원본 맵을 그대로 두고** 아무것도 넣지 않는다 + 경고 `IMPORTMAP_INVALID`. 두 번째 맵을 넣어 "무시되는 맵"을 만드는 것보다 낫다.
3. bare import 처리: `react`, `react-dom`, `react-dom/client`, `react/jsx-runtime`, `lucide-react`, `recharts`, `clsx`, `tailwind-merge`는 **고정 버전 esm.sh 매핑**을 기본 제공하고, 그 밖의 bare specifier는 경고 `BARE_IMPORT_UNMAPPED`(warn) + `offline.needed`에 `esm.sh` 추가. `lucide-react`/`recharts`는 React를 peer로 쓰므로 `?external=react,react-dom`을 붙인다.
4. `type="module"` 스크립트보다 **앞**에 있어야 한다(뒤면 무시됨) — §P1-2 함정 1.

**CDN/오프라인** `[확인: S22]`
- Tailwind **Play CDN은 공식적으로 "development purposes only"**. v4 브라우저 빌드(`@tailwindcss/browser@4`)는 **WebAssembly**를 쓰므로 로컬 번들 시 `.wasm` MIME과 파일 배치가 필요하고, v3 Play CDN은 순수 JS다. `[확인: S22, S31]`
- Canvas/Artifacts에서 실제로 자주 나오는 의존성: `cdn.tailwindcss.com` / `@tailwindcss/browser@4`, `esm.sh`(import map), `unpkg`, `cdn.jsdelivr.net`, `cdnjs.cloudflare.com`, `fonts.googleapis.com`, React UMD, Babel standalone, lucide, chart.js, d3, three.js, mathjs, papaparse, xlsx.
- **오프라인 인라인 번들링은 "import map 재작성 + 전이 의존성"이라 V2 과제**다. V1은 "인터넷 필요" 배지 + 호스트 목록 리포트로 정직하게 표시.

### 4.4 유사 도구 대비 포지션 (핵심 조사 ④)

| 도구/방식 | 무엇을 감싸나 | 산출 | 소요/비용 | 한계 | 우리와의 차이 |
|---|---|---|---|---|---|
| **Web2Apk(websitetoapk.dev)** | URL / HTML / ZIP | 서명된 APK | 클라우드 "분 단위", 무료 5MB | 서버 업로드, PC 레이아웃 보정 없음, 큐 대기 | 우리는 **로컬·초 단위**, Canvas 특화 보정 |
| **APK Maker / FreeWebToApk** | URL/HTML/ZIP | APK + AAB | 무료 | 동일(보정 없음) | 동일 |
| **WebViewGold** | URL/로컬 폴더 | **Android Studio 프로젝트** ($109) | 수동 빌드 | 개발자용 템플릿, 빌드 필요 | 우리는 원클릭 산출 |
| **PWABuilder / Bubblewrap (TWA)** | PWA(HTTPS+manifest+assetlinks) | AAB/APK | 무료 | 호스팅 필수, **오프라인 파일 번들 불가**(서비스워커 캐시만), 검증 실패 시 URL바 노출 | 우리는 호스팅 불필요 |
| **Capacitor / Cordova** | 프로젝트 | APK | 앱마다 Gradle 빌드 | 무겁고 느림, 개발 지식 필요 | 우리는 Gradle 없음 |
| **오픈소스 셸 템플릿**(webshell, Web-View-Apk-Template 등) | `assets/`에 HTML 넣고 빌드 | APK | GitHub Actions/Gradle | **여전히 빌드 파이프라인** | 우리는 "빌드"를 1회로 고정, 이후 치환 |
| **c2a (우리)** | **단일 HTML** | APK (2차: 웹) | **0.2~3초 목표** | 사이드로드 경고, 네이티브 권한 없음 | **PC 레이아웃→폰 앱 재해석 + 네이티브 브리지 + 무빌드** |

**한 줄 포지션**: "빌드 도구"가 아니라 **"AI 산출물용 모바일 런타임 변환기"**. 경쟁 상대는 Web2Apk가 아니라 **"그냥 브라우저로 열기"** 다.

---

## 5. 아키텍처

### 5.1 빌드 타임(요청 1건) — `c2a build`

```
input.html + (이름, 아이콘, 방향, 옵션)
   │
   ▼
① 패처 (텍스트 변환, 무의존)
   · viewport 교체 · prelude 주입
   · 외부 리소스 스캔 → 로컬/원격/미상
   · Canvas 전용 API · cleartext · 다중파일 검사
   · theme-color 추출
   → index.html(패치본) + report.json
   │
   ▼
② 아이콘 생성 (적응형 fg/bg 10장 + 레거시 ic_launcher 5장 = **15장**, B1 A안)
③ 매니페스트 값 패치 (label·package·versionCode·방향)
   │
   ▼
template.apk  (사전 1회 빌드)
   · META-INF 제거
   · resources.arsc = STORED
   │  ZIP 외과수술 (엔트리만 치환, 나머지 바이트 보존)
   ▼
unsigned.apk
   │  zipalign -p -f 4   (arsc 4바이트 정렬 보장)
   ▼
aligned.apk
   │  apksigner --v2 --v3   (v1 off, 앱별 파생키)
   ▼
app.apk + report.json (+ 미리보기)
```

**불변식(절대 깨면 안 되는 것)**
1. `resources.arsc`는 **재생성하지 않는다**. 파일은 항상 `STORED`, 정렬은 `zipalign`이 맞춘다. **단 하나의 예외**: P1-4b의 **4바이트 색 값 패치본**(`c2a_splash`)은 재생성이 아니므로 `STORED + 4바이트 정렬`로 교체해 다시 넣는다(B8). "교체 금지"가 아니라 "**재인코딩 금지**"다.
2. 매니페스트는 **속성 추가 없이 값만** 바꾼다 → AXML 속성 정렬 함정 회피.
3. `zipalign` **다음** `apksigner`. 서명 후에는 **1바이트도 수정 금지**. `[확인: S15]`
4. 템플릿은 **적응형(`mipmap-anydpi-v26`)과 레거시(`mipmap-*/ic_launcher.png`)를 둘 다** 가진다 — 어느 한쪽만 있으면 API 24~25 또는 API 26+ 중 한쪽에서 기본 아이콘이 뜬다(§9.2).

### 5.2 런타임(폰에서 앱이 뜰 때)

```
런처 아이콘 탭
   │
   ▼
MainActivity
   ├─ installSplashScreen()   배경 = theme color
   ├─ enableEdgeToEdge()      safe=pad | immersive
   ├─ WebView (배경 = theme color → 흰 깜빡임 제거)
   ├─ WebViewAssetLoader
   │    /assets/ → Assets (MIME 강제)   ※ /res/ 핸들러는 두지 않는다(M11: 페이지가 앱 리소스를 읽을 이유가 없다)
   ├─ loadUrl("https://appassets.androidplatform.net/assets/index.html")
   ├─ onPageFinished(WebViewClient) → insets/CSS 변수 **재주입** · clearHistory(1회) · 테마색 재확인
   └─ window.C2A ⇄ @JavascriptInterface
        saveChunk → MediaStore(Downloads)
        copy / share / openExternal / exit / toast
        setThemeColor → 상태바·내비바 명암
```

---

## 6. ① HTML 모바일 패처 명세

### 6.1 설계 원칙

1. **결정론 우선**: 같은 입력 → 같은 출력(바이트 단위 재현 가능). AI는 옵션(L2)에서만.
2. **원본 보존**: 패치는 `<head>` 말미에 "우리 블록" 하나를 넣는 방식. 기존 CSS/JS를 **삭제·재작성하지 않는다**(디버깅 가능성 유지).
3. **거짓 성공 금지**: 못 고치는 건 고친 척하지 않고 `report.json`에 적는다.
4. **증상 가리기 금지**: `overflow-x:hidden`은 넘치는 원인을 숨긴다 → `clip` + **원인 요소 리포트**(가장 넓은 요소 top5).

### 6.2 주입 블록(전문)

```html
<!-- c2a:patch v1 — 이 블록은 c2a가 자동 생성/교체합니다 -->
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<style id="c2a-base">
  :root{
    --c2a-inset-top: env(safe-area-inset-top, 0px);
    --c2a-inset-right: env(safe-area-inset-right, 0px);
    --c2a-inset-bottom: env(safe-area-inset-bottom, 0px);
    --c2a-inset-left: env(safe-area-inset-left, 0px);
  }
  html{ -webkit-text-size-adjust:100%; text-size-adjust:100%; }
  html,body{ overscroll-behavior:none; }
  body{
    overflow-x: clip;                 /* hidden 대신 clip: 스크롤 컨테이너 생성 안 함 */
    -webkit-tap-highlight-color: transparent;
    -webkit-user-select: none; user-select: none;   /* 터치 드래그로 글자 선택되는 '웹 티' 제거 */
  }
  /* 텍스트를 실제로 읽는 영역은 선택 허용 */
  p, li, pre, code, blockquote, .prose,
  input, textarea, select, [contenteditable="true"]{
    -webkit-user-select: text; user-select: text;
  }
  img, svg, video, canvas{ max-width:100%; }
  video, canvas{ height:auto; }
  ::-webkit-scrollbar{ width:0; height:0; }   /* 스크롤바 흔적 제거 */
  *{ scrollbar-width:none; }
  input, select, textarea{ font-size: max(16px, 1em); }  /* 포커스 시 확대/줌 방지 */
  /* safe=immersive 일 때만 셸이 실제 px로 덮어쓴다 */
  .c2a-safe-top{ padding-top: var(--c2a-inset-top); }
  .c2a-safe-bottom{ padding-bottom: var(--c2a-inset-bottom); }
</style>
<script id="c2a-prelude">
(function(){
  var d = document.documentElement;
  d.classList.add('c2a');
  window.__c2a = {
    version: 1,
    /* 앱이 모달/드로어를 닫는 훅을 등록하면 뒤로가기가 그걸 먼저 부른다 */
    backHandlers: [],
    onBack: function(fn){ this.backHandlers.push(fn); },
    _back: function(){ for (var i=this.backHandlers.length-1;i>=0;i--){ try{ if(this.backHandlers[i]()===true) return true; }catch(e){} } return false; }
  };
  /* blob:/data: 다운로드 + download 속성 앵커 가로채기 (DownloadListener가 못 잡는 경로) */
  document.addEventListener('click', function(ev){
    var a = ev.target && ev.target.closest ? ev.target.closest('a[download],a[href^="blob:"],a[href^="data:"]') : null;
    if (!a) return;
    ev.preventDefault();
    window.__c2a.saveUrl(a.href, a.getAttribute('download') || 'download');
  }, true);

  /* blob → base64 조각 → 네이티브 MediaStore (바인더 크기 제한 회피)
     M2: transferId로 같은 파일명 동시 저장을 분리하고, 크기 상한·중단을 명시한다. */
  window.__c2a.MAX_SAVE_BYTES = 100 * 1024 * 1024;      // 네이티브 쪽 상한과 반드시 같다
  window.__c2a._seq = 0;
  window.__c2a.saveUrl = async function(url, name){
    var B = window.C2A;
    if (!B || !B.saveChunk) return;                      // 브리지 없는 브라우저 미리보기
    try{
      var res = await fetch(url);
      var blob = await res.blob();
      if (blob.size > window.__c2a.MAX_SAVE_BYTES) {
        if (B.toast) B.toast('저장 실패: 파일이 너무 큽니다(' + Math.round(blob.size/1048576) + 'MB)');
        return;
      }
      var buf = new Uint8Array(await blob.arrayBuffer());
      var CH = 48 * 1024, mime = blob.type || 'application/octet-stream';
      var tid = 't' + (++window.__c2a._seq) + '_' + Date.now().toString(36);
      var b64 = function(arr){
        var s = '';
        for (var i = 0; i < arr.length; i += 8192) s += String.fromCharCode.apply(null, arr.subarray(i, i + 8192));
        return btoa(s);
      };
      if (buf.length === 0) { B.saveChunk(name, mime, '', true, tid); return; }
      for (var off = 0; off < buf.length; off += CH){
        B.saveChunk(name, mime, b64(buf.subarray(off, off + CH)), off + CH >= buf.length, tid);
      }
    }catch(e){ if (window.C2A && C2A.toast) C2A.toast('저장 실패: ' + e.message); }
  };
})();
</script>
```

> **`--selectable` (2026-12-12 보완)**: 위 `user-select:none`은 "터치 드래그로 글자가 파랗게 잡히는 웹 티"를 없애지만, **결과물을 `<div>` 카드에 띄우고 드래그 복사하게 만드는 유틸리티성 Canvas 앱**에서는 복사가 막힌다. 그래서 CLI에 `--selectable auto|all|none`(기본 `auto`)과 `--select-scope <selector>`(반복)를 둔다.
> - `auto`: 위 기본값(본문 텍스트 태그만 허용)
> - `all`: `body{user-select:text}` — 문서·코드·리포트류
> - `none`: 전역 금지(입력 필드만 허용) — 게임/키오스크
> - `--select-scope .result-card`: 해당 셀렉터를 `:is(...)`로 묶어 허용 목록에 추가
>
> 생성 규칙: `#c2a-base` 블록은 **항상 동일하게** 두고(멱등 해시 유지), `all`/`none`/scope는 `#c2a-select` `<style>`을 **추가로** 주입해 덮어쓴다.

> 위 블록은 **`<head>`의 마지막**에 넣는다(사이트 CSS 우선순위 유지). `id="c2a-base"`/`id="c2a-prelude"`가 이미 있으면 **교체**(멱등).
> `viewport-fit=cover`는 **`safe=immersive`일 때만** 넣는다(`safe=pad`에서는 네이티브 패딩이 처리하므로 env()를 쓸 이유가 없다. 넣어도 무해하지만 의도를 명확히).

### 6.3 보정 레벨 (옵션, 기본 L1)

| 레벨 | 내용 | 위험 | 기본 |
|---|---|---|---|
| **L0** | viewport + base CSS만 | 낮음 | — |
| **L1** | + 터치 타깃 보정 + 폭 초과 원인 리포트 + `theme-color` 추출 | 낮음~중 | **ON** |
| **L2** | + **AI 모바일 리팩터링**(PC 전용 레이아웃을 모바일로 재조립) | 중~높음(환각) | OFF |

**L1 터치 타깃 보정(선택 적용)**: `@media (pointer: coarse)` 안에서만, 그리고 **`button, [role="button"], a.btn, input[type=submit]`** 처럼 명백한 컨트롤에만 `min-height:44px; min-width:44px` 적용. 전역 `button{...}`는 레이아웃을 깨므로 금지.

**L2 AI 리팩터링 규격(옵션)** — 반드시 이 제약을 프롬프트에 박는다:
1. **단일 파일 유지**, 외부 파일 생성 금지, 빌드 스텝 금지
2. 기존 기능/텍스트/데이터 구조 변경 금지(스타일·레이아웃만)
3. `hover:` 전용 스타일은 `active:`/`focus-visible:` 병기
4. 고정폭(`w-[1200px]`, `min-w-[...]`)은 제거, 사이드바는 하단 탭/드로어로
5. 결과는 **전체 HTML로만** 출력(설명 금지)
6. 사후 검증: ① `<html` 포함 ② 원본 대비 텍스트 토큰 90% 이상 보존 ③ 새 외부 URL 0개 ④ 크기 1.3배 이내 → 실패 시 **원본+L1로 폴백**

### 6.4 리포트(`report.json`) 스키마 — UI/CLI 공통

```json
{
  "schema": 2,
  "build": {"id": "b_20261212T131000_ab12", "engine": "c", "durMs": {"total": 958}},
  "input": {"bytes": 412331, "title": "습관 트래커"},
  "transform": {
    "jsx": {"mode": "pre", "tool": "esbuild 0.2x", "blocks": 2},
    "react": {"mode": "inject", "version": "18.3.1"},
    "importmap": {"mode": "merged", "sources": ["esm.sh"]},
    "selectable": "auto"
  },
  "patches": ["viewport replaced", "c2a-base injected", "react umd injected"],
  "offline": {"needed": true, "hosts": ["cdn.tailwindcss.com", "fonts.googleapis.com"]},
  "warnings": [
    {"code": "CLEARTEXT_CDN", "severity": "warn", "detail": "http://cdn.example/x.js — targetSdk 28+에서 차단됨"},
    {"code": "CANVAS_ONLY_API", "severity": "warn", "detail": "window.gemini 호출 감지 — Canvas 밖에서 동작하지 않음"},
    {"code": "WIDE_LAYOUT", "severity": "warn", "detail": "1200px 고정폭 컨테이너 3개 (가로 넘침 원인)"},
    {"code": "MULTI_FILE", "severity": "error", "detail": "./app.js 상대 경로 — 단일 파일 아님"}
  ],
  "theme": {"color": "#0f172a", "scheme": "dark", "source": "meta[name=theme-color]"},
  "icon": {"source": "emoji", "glyph": "🧪", "bg": "#111827", "files": {"adaptive": 10, "legacy": 5}},
  "apk": {"package": "app.c2a.k3f9x2m8q1", "versionCode": 7, "certSha256": "4227b2…", "entries": {"arsc": "stored", "icons": 15, "aligned": true}}
}
```

> `build.engine`은 `c|d1|d2|d3` 중 실제로 쓴 서명 엔진이다(M6). G1-6이 이 필드의 존재를 요구하므로 스키마에 반드시 있어야 하고, `--dry-run`에서는 `null`이다.
> `warnings[].severity`는 `info | warn | error`. **`error`가 하나라도 있으면 APK를 내보내지 않는다**(계획서 §2.3과 동일 규칙).

### 6.5 경고 코드 대장 (L — 에러 코드표와 분리)

경고는 "빌드는 계속하되 사실대로 적는다"는 §6.1 원칙 3의 출력이다. **코드를 새로 만들면 이 표에 먼저 추가**하고, 조용한 문자열 경고를 만들지 않는다.

| 코드 | 기본 severity | 의미 | 발생 지점 | 런타임 영향 |
|---|---|---|---|---|
| `CLEARTEXT_CDN` | warn | `http://` 외부 리소스 | P1-1 | targetSdk 28+에서 차단 → 그 리소스만 실패 |
| `MULTI_FILE` | error / warn(`--allow-multifile`) | 상대 경로 외부 파일 참조 | P1-1 | APK에 파일이 없어 404 |
| `CANVAS_ONLY_API` | warn | `window.gemini` 등 Canvas 전용 호출 | P1-1 | 해당 기능만 죽음(앱은 뜬다) |
| `WIDE_LAYOUT` | warn | 고정폭/`max-width:1200px` 컨테이너 | P1-1(M8) | 가로 넘침 또는 불필요 축소 |
| `BIG_DATA_URI` | warn | 100KB 초과 data URI | P1-1 | 메모리 폭증, 로딩 지연 |
| `NEEDS_RUNTIME` | warn | React 전역을 쓰는데 React 스크립트 없음 (`--react off`일 때만 남는다) | P1-1 | **흰 화면** |
| `REACT_RUNTIME_INJECTED` | info | UMD React 18.3.1 주입됨(B9 A안) | P1-2 | 없음(네트워크 필요) |
| `REACT_19_API_ON_18` | warn | React 19 전용 API를 18 UMD로 돌리려 함 | P1-1/P1-2 | 런타임 오류 가능 |
| `BARE_IMPORT_UNMAPPED` | warn | 매핑 없는 bare import | P1-2 | 모듈 로드 실패 → 빈 화면 |
| `IMPORTMAP_INVALID` | warn | 기존 import map JSON 파싱 실패 | P1-2 | 매핑 없음(원본 유지) |
| `JSX_RUNTIME_REQUIRED` | warn | esbuild 없음 → Babel 폴백 | P1-2 | 오프라인 불가(Babel CDN 2.9MB) |
| `JSX_TRANSPILE_PARTIAL` | warn | 일부 블록 트랜스파일 실패 → 런타임 폴백 | P1-2 | 오프라인 불가 |
| `MEDIA_NO_SEEK` | info | `<video>/<audio>` 있음 | P1-1 | 시킹 불가(§4.2 S18) |
| `SERVICE_WORKER` | warn | `serviceWorker`/`Worker` 사용 | P1-1 | 자산 도메인에서 등록 실패 가능 |
| `SPLASH_COLOR_STATIC` | warn | arsc에서 `c2a_splash` 값을 못 찾음 | P1-4b | 스플래시가 고정색 |
| `ICON_UPSCALED` | info | 업로드 PNG가 1024px 미만 | P1-3 | 아이콘 흐림 |
| `TEMPLATE_DRIFT` | error(`E0004`) | 템플릿 sha256/엔트리 불일치 | P1-0/P1-4 | 빌드 중단 |

> **에러 코드(E0xxx)와 구분**: 에러는 종료 코드를 바꾸고 APK를 안 낸다(계획서 §2.5·§2.6). 경고는 종료 코드 0을 유지한다 — 단 `--strict` 계열은 아래 표의 `warn`을 **error로 승격**한다.

| 플래그 | 승격되는 경고 |
|---|---|
| `--strict` | 전부(`info` 제외) |
| `--strict-jsx` | `JSX_RUNTIME_REQUIRED`, `JSX_TRANSPILE_PARTIAL` → `E0201` |
| `--strict-runtime` | `NEEDS_RUNTIME`, `REACT_19_API_ON_18` → `E0205` |
| `--strict-imports` | `BARE_IMPORT_UNMAPPED`, `IMPORTMAP_INVALID` → `E0206` |

---

## 7. ② Kotlin 셸 구현 포인트

> 템플릿: `minSdk 24`, `targetSdk 36`, `compileSdk 36`. R8 minify ON. `[확인: S16,S20,S21]`

### 7.0 Gradle 뼈대 — **고정 버전 계약**(B2)

**규칙**: `+`/`latest`/버전 범위 표기는 **금지**한다(재현성 파괴). 외부 플러그인·라이브러리 버전은 `gradle/libs.versions.toml` **한 곳**에만 두고 빌드 스크립트는 카탈로그 별명만 참조한다. AGP 9.5 내장 Kotlin은 별도 KGP 버전이나 플러그인 별칭을 두지 않는다.

| 항목 | 고정값 | 근거 |
|---|---|---|
| AGP (`com.android.application`) | **9.5.0** (9.5.x 패치가 있으면 최신 패치) | `[확인: 2026-12-12 릴리스 노트]` 9.5가 현재 안정, 최대 API 37, build-tools 36.0.0, JDK 17 |
| Gradle | **9.6.0**(wrapper) | `[확인]` AGP 9.5의 최소·기본 Gradle |
| Kotlin (AGP 내장) | 별도 KGP 버전·플러그인 적용 없음 | `[확인: 2026-12-12 구성 실측]` AGP 9.5 내장 Kotlin이 정본이다. KGP 2.2.10 적용 시 기존 `kotlin` 확장과 이름 충돌이 발생했고, KGP 제거 후 `kotlin { compilerOptions { ... } }` 구성은 통과했다. SDK 위치 오류로 Kotlin 컴파일 자체는 미도달 |
| JDK | **17**(toolchain 17) | `[확인]` AGP 9.x 최소 |
| SDK Build Tools | **36.0.0** | `[확인]` `zipalign`·`apksigner`·`aapt2` 모두 이 버전으로 고정 |
| `compileSdk` / `targetSdk` / `minSdk` | 36 / 36 / 24 | 설계 §7, ADR-010 |
| `androidx.webkit:webkit` | **1.18.0** | `[확인: S20]` `about:blank` NPE 수정 포함 |
| `androidx.core:core-splashscreen` | **1.2.0** | `[확인: S21]` |
| `androidx.core:core-ktx` | **1.17.0** | `[확인: G0-1 releaseRuntimeClasspath]` |
| `androidx.activity:activity-ktx` | **1.11.0** | `[확인: G0-1 releaseRuntimeClasspath]` (ComponentActivity·`enableEdgeToEdge`) |
| `androidx.browser:browser` | **1.9.0** | `[확인: G0-1 releaseRuntimeClasspath]` B3 Custom Tabs — **이 의존성이 없으면 `openCustomTab`이 컴파일되지 않는다** |
| `com.google.android.material:material` | **1.13.0** | `[확인: G0-1 releaseRuntimeClasspath]` `MaterialAlertDialogBuilder` |

```toml
# shell/gradle/libs.versions.toml  (값은 위 표가 유일 출처)
[versions]
agp = "9.5.0"
coreKtx = "1.17.0"
activity = "1.11.0"
webkit = "1.18.0"
splash = "1.2.0"
browser = "1.9.0"
material = "1.13.0"

[libraries]
core-ktx        = { module = "androidx.core:core-ktx", version.ref = "coreKtx" }
activity-ktx    = { module = "androidx.activity:activity-ktx", version.ref = "activity" }
webkit          = { module = "androidx.webkit:webkit", version.ref = "webkit" }
core-splash     = { module = "androidx.core:core-splashscreen", version.ref = "splash" }
browser         = { module = "androidx.browser:browser", version.ref = "browser" }
material        = { module = "com.google.android.material:material", version.ref = "material" }

[plugins]
android-application = { id = "com.android.application", version.ref = "agp" }
```

**최초 1회 wrapper 생성 경로(B2의 닭-달걀 해소)** — 셋 중 하나, 순서대로 시도:
1. **Android Studio**로 `shell/`을 열고 *New Project → Empty Views Activity*를 한 번 만들면 wrapper가 생긴다(그 후 소스는 우리 것으로 교체).
2. 전역 Gradle이 이미 있으면: `cd shell && gradle wrapper --gradle-version 9.6.0 --distribution-type bin`
3. 위 둘 다 없으면: 다른 프로젝트의 `gradle/wrapper/` 4개 파일(`gradlew`, `gradlew.bat`, `gradle-wrapper.jar`, `gradle-wrapper.properties`)을 복사하고 `distributionUrl`만 9.6.0으로 고친다.

> wrapper 생성은 **P0-1의 첫 15분**이다. 이걸 빼면 §9.3의 `.\gradlew.bat` 안내가 성립하지 않는다.
> **B2 — 빌드 스크립트 형태(AGP 9.5 내장 Kotlin)**: `app/build.gradle.kts`의 `plugins` 블록에는 **`alias(libs.plugins.android.application)`만** 적용한다. 루트 `build.gradle.kts`도 Android 애플리케이션 alias만 `apply false`로 선언한다. **`alias(libs.plugins.kotlin.android)`를 루트·모듈 어디에도 적용하지 않고**, 카탈로그의 `kotlin` 버전과 `kotlin-android` 항목도 제거한다. Kotlin 컴파일 옵션은 AGP 9.5 내장 `kotlin { compilerOptions { ... } }` 확장을 사용한다. 2026-12-12 구성 단계에서는 이 블록이 평가됐으나 SDK 위치 오류로 Kotlin 컴파일은 미도달 — **전문은 계획서 P0-1이 정본**.
> `doctor`는 `shell/**/*.gradle.kts`에 `+` 표기가 있으면 경고 `VERSION_UNPINNED`를 낸다(빌드는 막지 않음).
> **L — `android.enableResourceOptimizations` 실측**: 2026-12-12 AGP 9.5 구성에서 `android.enableResourceOptimizations=false`는 **deprecated 경고**를 냈고, 출력은 현재 기본값이 `true`이며 AGP 9.0에서 제거될 예정이라고 알렸다. 이번 빌드는 SDK 위치 오류로 APK 생성 전에 중단되어 리소스 엔트리 이름 보존 여부는 **미확인**이다. 경고는 관측 완료, Gate 7 실측은 G0-1 미완료로 구분한다.

### 7.1 매니페스트(템플릿 원본 — 속성은 전부 미리 넣어 둔다)

```xml
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="app.c2a.k3f9x2m8q1"    <!-- 빌드 산출물 기준. 18자 고정 → 요청마다 값만 치환(소스에는 쓰지 않음) -->
    android:versionCode="1"          <!-- 패치: int(0x10) -->
    android:versionName="1.0">       <!-- 패치: 문자열 풀 -->

  <uses-permission android:name="android.permission.INTERNET"/>

  <application
      android:label="C2A App"                  <!-- 패치 -->
      android:icon="@mipmap/ic_launcher"       <!-- 리소스 참조: 파일만 교체 -->
      android:allowBackup="true"                  <!-- --no-backup이면 false로 값 패치(L·R3, P1-4 값 표) -->
      android:dataExtractionRules="@xml/data_extraction_rules"   <!-- API 31+ -->
      android:fullBackupContent="@xml/backup_rules"              <!-- API 23~30 -->
      android:supportsRtl="true"
      android:usesCleartextTraffic="false"
      android:hardwareAccelerated="true"
      android:debuggable="false"               <!-- 패치 값 고정: 릴리스 false -->
      android:enableOnBackInvokedCallback="true"
      android:theme="@style/Theme.C2A.Splash">

    <activity android:name="app.c2a.k3f9x2m8q1.MainActivity"   <!-- 절대 클래스명(정정): dex 경로 유지 -->
        android:exported="true"
        android:launchMode="singleTask"
        android:screenOrientation="unspecified"          <!-- 패치: portrait|unspecified -->
        android:configChanges="orientation|screenSize|smallestScreenSize|screenLayout|keyboardHidden|uiMode|density|fontScale"
        android:windowSoftInputMode="adjustResize">
      <intent-filter>
        <action android:name="android.intent.action.MAIN"/>
        <category android:name="android.intent.category.LAUNCHER"/>
      </intent-filter>
    </activity>

    <!-- M3: 카메라 캡처. API 24+는 file:// 를 넘길 수 없다(FileUriExposedException) → FileProvider.
         authorities는 "패키지명 + 고정 접미"라 리패커가 **같은 길이로 함께 패치**한다(P1-4 값 표) -->
    <provider
        android:name="androidx.core.content.FileProvider"
        android:authorities="app.c2a.k3f9x2m8q1.c2a.fileprovider"
        android:exported="false"
        android:grantUriPermissions="true">
      <meta-data android:name="android.support.FILE_PROVIDER_PATHS" android:resource="@xml/file_paths"/>
    </provider>
  </application>
</manifest>
```

> **AGP 8+ 주의(2026-12-12 보완)**: 소스 매니페스트에 `package="..."`를 쓰면 **빌드 에러**다(`namespace`가 주입). 위 블록의 `package`/`versionCode`/`versionName`은 **APK 안에 최종적으로 들어가는 값**을 뜻하며 `namespace`·`applicationId`·`defaultConfig`에서 주입된다. 소스에는 넣지 말고, **산출물에 존재하는지**를 Gate로 확인한다(P1-4가 패치할 대상이 실제로 있어야 한다).
>
> **B5 — `namespace` vs `applicationId` 구분(중요)**: 둘은 역할이 다르다. `namespace`는 **소스의 `R` 클래스·`BuildConfig` 위치**(컴파일 타임)를 정하고, `applicationId`는 **설치 식별자 + 매니페스트 `package` 값**(런타임)을 정한다. 우리 리패커는 **`applicationId` 쪽만**(= 산출물 매니페스트의 `package`) 18자 값으로 바꾼다.
> - `namespace`를 요청마다 바꾸면 Kotlin 소스 패키지(`app.c2a.k3f9x2m8q1`)·R 클래스 위치가 어긋나 컴파일이 깨진다 → **템플릿 빌드에서 한 번 정하고 절대 안 바꾼다**.
> - 매니페스트 `package` ≠ arsc 패키지명인 상태는 **정상**이며(§8.3), 그 상태의 최종 판정은 P0가 아니라 **G1-4(실제 리패킹 산출물)** 에서만 성립한다(§11 P0-5 Gate 문구 정정).
>
> **L·R3 — 백업 규칙**: `allowBackup=true`는 "업데이트·기기이전에 localStorage가 살아남는다"는 장점과 "앱 데이터가 사용자의 Google Drive로 올라간다"는 사실을 함께 갖는다. 그래서 ① `res/xml/backup_rules.xml`·`res/xml/data_extraction_rules.xml`을 템플릿에 **미리 넣어 두고**(ZIP 복사만, 요청별 패치 없음) `app_webview/` 내부의 `Cache/`·`Code Cache/`·`GPUCache/`·`DawnCache/`·`GrShaderCache/`만 제외, ② `--no-backup`이면 `android:allowBackup=false`로 **값만 패치**(P1-4 `manifest.py` 값 표의 boolean 행 + "속성이 산출물에 존재" Gate), ③ 설치 안내 카드(P2-3)에 백업 여부를 한 줄 적는다. 기본값은 `true`.
>
> **⚠️ R3 정정 — 경로가 틀렸다**: WebView의 localStorage/IndexedDB는 `files/`가 아니라 **앱 데이터 루트의 `app_webview/`** 에 있고, full-backup 도메인으로는 `file`(`files/`)이 아니라 **`root`** 다. `<include domain="file" path="."/>`는 WebView 상태를 **하나도** 백업하지 못한다. 확정 본문(두 파일 전문)은 **계획서 P0-1**이 정본이다.
>
> ```xml
> <!-- res/xml/backup_rules.xml (API 23~30) -->
> <full-backup-content>
>   <include domain="root" path="app_webview/" />
>   <exclude domain="root" path="app_webview/Default/Cache/" />
>   <exclude domain="root" path="app_webview/Default/Code Cache/" />
>   <exclude domain="root" path="app_webview/Default/GPUCache/" />
>   <exclude domain="root" path="app_webview/Default/DawnCache/" />
>   <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
> </full-backup-content>
> ```
> ```xml
> <!-- res/xml/data_extraction_rules.xml (API 31+) -->
> <data-extraction-rules>
>   <cloud-backup>
>     <include domain="root" path="app_webview/" />
>     <exclude domain="root" path="app_webview/Default/Cache/" />
>     <exclude domain="root" path="app_webview/Default/Code Cache/" />
>     <exclude domain="root" path="app_webview/Default/GPUCache/" />
>     <exclude domain="root" path="app_webview/Default/DawnCache/" />
>     <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
>   </cloud-backup>
>   <device-transfer>
>     <include domain="root" path="app_webview/" />
>     <exclude domain="root" path="app_webview/Default/Cache/" />
>     <exclude domain="root" path="app_webview/Default/Code Cache/" />
>     <exclude domain="root" path="app_webview/Default/GPUCache/" />
>     <exclude domain="root" path="app_webview/Default/DawnCache/" />
>     <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
>   </device-transfer>
> </data-extraction-rules>
> ```
> `⚑P0` **실측 확인 태그 유지**: ① `adb shell run-as <pkg> ls -R app_webview`로 `app_webview/Default/Local Storage/leveldb` 존재 확인 → ② `adb shell bmgr backupnow <pkg>` + `dumpsys backup`로 대상 포함 확인. **이 두 줄을 통과하기 전에는 "백업된다"고 쓰지 않는다.**

- `adjustResize` + M139+의 IME visual-viewport 리사이즈 덕분에 **키보드가 입력창을 가리는 문제**가 크게 줄어든다 `[확인: S9]`.
- `configChanges`로 회전 시 Activity 재생성(=WebView 재로드, 상태 소실)을 막는다. WebView는 화면 크기 변경을 자체 처리한다.

> **⚠️ 정정 2건(2026-12-12)** — ① `android:name=".MainActivity"`(상대명)를 쓰면 **패키지 값만 패치했을 때 클래스 해석이 `app.c2a.<새 suffix>.MainActivity`로 바뀌어 실행 즉시 `ClassNotFoundException`**이 난다. dex 안의 클래스 경로는 옛 패키지 그대로이기 때문이다. → 템플릿은 **절대 클래스명**을 쓴다. ② `versionCode`/`versionName`은 `<application>`이 아니라 **`<manifest>` 속성**이고 값 패치 대상이므로 **템플릿에 미리 넣어 둬야** 한다(없는 속성을 추가하면 §4.1의 resource-id 정렬 함정에 걸린다).

### 7.2 Activity 골격

```kotlin
class MainActivity : ComponentActivity() {
    private lateinit var web: WebView
    private var lastBackAt = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()          // super.onCreate 전에
        enableEdgeToEdge()             // targetSdk 35+ 강제 edge-to-edge 대응
        super.onCreate(savedInstanceState)

        val themeColor = PatchMeta.themeColor(this)   // assets/c2a_config.json에서 읽음
        window.setBackgroundDrawable(ColorDrawable(themeColor))
        Theme.applySystemBars(this, themeColor)

        web = WebView(this).apply {
            setBackgroundColor(themeColor)            // 첫 프레임 흰 깜빡임 제거
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true               // deprecated지만 구형 WebView 호환
                loadWithOverviewMode = false
                useWideViewPort = true
                mediaPlaybackRequiresUserGesture = false
                allowFileAccess = false              // 보안: file:// 차단
                allowContentAccess = false
                textZoom = 100                       // 폰트 부스팅 고정
                userAgentString = userAgentString + " c2a/1.0"

                /* B4 — c2a_config.json의 zoom/dark로 분기한다(고정값 금지) */
                if (PatchMeta.zoomLocked(this@MainActivity)) {
                    // lock: 핀치 줌 금지. viewport에도 maximum-scale=1이 들어가 있다(이중 방어)
                    builtInZoomControls = false
                    displayZoomControls = false
                    setSupportZoom(false)
                } else {
                    // free(기본): 핀치 줌 허용. 단 웹뷰 자체 확대 버튼은 절대 노출하지 않는다
                    builtInZoomControls = true
                    displayZoomControls = false
                    setSupportZoom(true)
                }

                if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING)) {
                    // auto = 허용, off = 금지(B4). targetSdk 33+에서 setForceDark는 무효라 이 API가 유일
                    WebSettingsCompat.setAlgorithmicDarkeningAllowed(this, PatchMeta.darkAllowed(this@MainActivity))
                }
            }
            webViewClient = AssetClient()
            webChromeClient = ShellChromeClient()
            addJavascriptInterface(C2ABridge(this@MainActivity), "C2A")   // ⚠ 이 객체는 **모든 프레임**에 노출된다 — 경계는 §7.4(M1)
        }
        setContentView(web)
        applyInsetsPolicy(web)                       // §7.5
        web.loadUrl(ENTRY)                           // https://appassets.androidplatform.net/assets/index.html
    }
}
```

### 7.2.1 런타임 설정 `assets/c2a_config.json`

빌드 1건마다 CLI가 생성해 `assets/`에 넣는다. 셸은 **이 파일 하나만** 읽고 동작을 정한다(코드에 하드코딩 금지 → 셸 재빌드 없이 정책 변경 가능). 없거나 깨졌으면 **기본값으로 조용히 폴백**하고 크래시하지 않는다.

```json
{
  "schema": 1,
  "buildId": "b_20261212T131000_ab12",
  "name": "습관 트래커",
  "package": "app.c2a.k3f9x2m8q1",
  "versionCode": 7,
  "theme": { "color": "#0f172a", "scheme": "dark", "source": "meta[name=theme-color]" },
  "safe": "pad",
  "orientation": "portrait",
  "zoom": "free",
  "dark": "auto",
  "selectable": "auto",
  "builtAt": "2026-12-12T13:10:00+09:00"
}
```

| 키 | 셸 사용처 | 기본값 |
|---|---|---|
| `theme.color` | 스플래시/루트 배경/WebView 배경/시스템바 명암 | `#FFFFFF` |
| `safe` | `pad` = inset 패딩, `immersive` = CSS 변수 주입 (§7.5) | `pad` |
| `dark` | `auto` = 알고리즘 다크닝 허용, `off` = 금지 | `auto` |
| `zoom` | `lock` = `setSupportZoom(false)` + `builtInZoomControls=false`(viewport `maximum-scale=1`, B4), `free` = `setSupportZoom(true)` + `builtInZoomControls=true` + `displayZoomControls=false`(핀치만, 버튼 없음) | `free` |
| `versionCode` | 디버그 표시용(실제 값은 매니페스트가 진실) | `1` |

### 7.3 자산 서빙 (MIME 강제)

```kotlin
private const val ENTRY = "https://appassets.androidplatform.net/assets/index.html"

private class MimeHandler(private val ctx: Context) : WebViewAssetLoader.PathHandler {
    private val assets = WebViewAssetLoader.AssetsPathHandler(ctx)
    override fun handle(path: String): WebResourceResponse? {
        val r = assets.handle(path) ?: return null
        val mime = when (path.substringAfterLast('.', "").lowercase()) {
            "js", "mjs" -> "text/javascript"
            "css" -> "text/css"
            "json", "map" -> "application/json"
            "wasm" -> "application/wasm"
            "svg" -> "image/svg+xml"
            "woff2" -> "font/woff2"
            "woff" -> "font/woff"
            "ttf" -> "font/ttf"
            "html" -> "text/html"
            else -> return r          // 기본 추정값 사용
        }
        return WebResourceResponse(mime, "utf-8", r.data)
    }
}

private inner class AssetClient : WebViewClient() {
    private val loader = WebViewAssetLoader.Builder()
        .addPathHandler("/assets/", MimeHandler(this@MainActivity))
        // M11: "/res/" (ResourcesPathHandler) 는 두지 않는다 — 페이지가 앱 리소스를 읽을 이유가 없고,
        //      노출면만 넓힌다. 테마색은 arsc 값 패치(P1-4b)로 해결한다.
        .build()

    override fun shouldInterceptRequest(v: WebView, req: WebResourceRequest) =
        loader.shouldInterceptRequest(req.url)

    override fun shouldOverrideUrlLoading(v: WebView, req: WebResourceRequest): Boolean {
        val u = req.url
        return when (u.scheme) {
            "http", "https" -> {                    // 앱 밖으로 나가는 링크는 크롬 탭으로
                if (u.host == "appassets.androidplatform.net") false
                else { openCustomTab(u); true }
            }
            "intent" -> { tryStartIntent(u); true }
            "tel", "mailto", "sms" -> { startActivity(Intent(Intent.ACTION_VIEW, u)); true }
            else -> false
        }
    }

    // B3 정정: onPageFinished는 MainActivity가 아니라 **WebViewClient의 메서드**다.
    // 여기서 inset CSS 변수 재주입·clearHistory(1회)·테마색 재확인을 한다(§7.5, M4).
    override fun onPageFinished(v: WebView, url: String?) {
        super.onPageFinished(v, url)
        if (!historyCleared) { v.clearHistory(); historyCleared = true }
        act.applyInsetsNow(v)          // immersive: CSS 변수 재주입
    }
}
```

> `⚑P0`: `text/javascript` MIME이 실제로 ESM을 통과시키는지, `.wasm`이 `instantiateStreaming`에 먹는지 실기 확인.

#### 7.3.1 `openCustomTab` — **B3 확정: Custom Tabs 채택 + `ACTION_VIEW` 폴백**

의존성 `androidx.browser:browser:1.9.0`(§7.0 표)을 **반드시** 넣는다. 없으면 `MainActivity`가 컴파일되지 않는다(원고의 구멍).

```kotlin
fun Activity.openCustomTab(uri: Uri) {
    if (uri.scheme != "http" && uri.scheme != "https") return
    val intent = CustomTabsIntent.Builder()
        .setShowTitle(true)
        .setUrlBarHidingEnabled(true)
        .build()
    intent.intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    // Custom Tabs 앱이 없거나 launch 실패 → 일반 브라우저로 폴백(크래시 금지)
    runCatching { intent.launchUrl(this, uri) }
        .recoverCatching {
            startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
}
```

- 호출 지점은 두 곳뿐: `AssetClient.shouldOverrideUrlLoading`(UI 스레드) 과 `C2ABridge.openExternal`(`runOnUiThread` 경유). **워커 스레드(`shouldInterceptRequest`/`handle`)에서 부르지 않는다.**
- `tel:`/`mailto:`/`sms:`는 Custom Tab 대상이 아니다(`ACTION_VIEW` 그대로).
- `ACTION_VIEW`만 쓰는 단순화(B3의 대안)는 의존성 1개를 줄이지만 브라우저 앱 전체가 뜨는 "웹 티"가 남는다 → **채택 안 함**(P1에서 문제가 생길 때만 되돌린다, ADR로 기록).

#### 7.3.2 `Downloads.saf()` — API 24~28 경로(B3)

API 29+는 `MediaStore.Downloads`(§7.7). **API 24~28에는 `MediaStore.Downloads`가 없고**, `WRITE_EXTERNAL_STORAGE`를 직접 쓰는 것보다 **SAF 1회 대화상자**가 안전하고 권한도 필요 없다(이 경로 때문에 `WRITE_EXTERNAL_STORAGE`는 실제로는 `DownloadListener`의 `DownloadManager` 경로에서만 쓰인다 — M12).

```kotlin
// MainActivity에 launcher 등록(프로퍼티 초기화 = onCreate 이전에 등록되어야 안전)
// ★ R2 확정: CreateDocument(mime)이 아니라 **Intent(ACTION_CREATE_DOCUMENT) 직접 생성** — 파일마다 MIME이 다르기 때문
private val createDoc = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
    val p = pendingSaf
    pendingSaf = null; safBusy = false
    if (p == null) return@registerForActivityResult
    try {
        val uri = res.data?.data
        if (res.resultCode != Activity.RESULT_OK || uri == null) { toast("저장 취소"); return@registerForActivityResult }
        contentResolver.openOutputStream(uri, "w")!!.use { out -> p.file.inputStream().use { it.copyTo(out) } }
        toast("저장됨: $uri")
    } catch (e: Exception) {
        toast("저장 실패: ${e.message}")               // 던지지 않는다
    } finally {
        p.file.delete()      // ★ 성공·취소·실패 **콜백 안에서만** 회수(대화상자 전 삭제 금지 — R2)
    }
}

private data class PendingSaf(val file: File, val name: String, val mime: String)
private var pendingSaf: PendingSaf? = null
private var safBusy = false

fun requestSafSave(file: File, name: String, mime: String): Boolean {
    if (safBusy) return false                        // pendingSaf 1건 제한(R2)
    safBusy = true; pendingSaf = PendingSaf(file, name, mime)
    val i = Intent(Intent.ACTION_CREATE_DOCUMENT)
        .addCategory(Intent.CATEGORY_OPENABLE)
        .setType(mime.ifBlank { "application/octet-stream" })   // Blob의 type을 그대로
        .putExtra(Intent.EXTRA_TITLE, name)
    runOnUiThread { try { createDoc.launch(i) } catch (e: Exception) { pendingSaf = null; safBusy = false; file.delete() } }
    return true
}

override fun onDestroy() { pendingSaf?.file?.delete(); pendingSaf = null; super.onDestroy() }
```

- **R2 — 소유권 규칙**: SAF 경로에서는 정리 블록이 임시 파일을 **지우지 않는다**. 소유권은 `requestSafSave` → launcher 콜백으로 넘어가고, 삭제는 **콜백의 `finally` 한 곳**이다(예전 코드는 대화상자가 뜨기 전에 지워서, 사용자가 폴더를 고를 때 원본이 없었다).
- `requestSafSave`가 `false`를 돌려주면(이미 1건 진행 중) **호출한 `saf()`가 파일을 회수**하고 "저장 중입니다" 토스트를 띄운다 — `pendingSaf`를 덮어쓰면 첫 파일이 영원히 사라진다(R2).
- `Intent(ACTION_CREATE_DOCUMENT)`를 쓰는 이유: `CreateDocument(mime)`은 **MIME을 생성자에서 고정**하므로(launch 인자는 제안 파일명일 뿐) blob의 `type`이 매번 다르면 MIME별 인스턴스가 필요해진다. **한 방식만** 쓴다(둘을 섞지 않는다).
- 저장 대화상자는 **비동기**다. 그 사이 `saveChunk`가 또 들어와도 `pendingSaf`는 **1건만**이고 두 번째는 거절된다(위 `safBusy`).
- SAF 경로는 사용자가 폴더를 고르므로 `Downloads/c2a` 고정이 아니다 — 토스트에 **실제 URI**를 보여준다(§7.7과 문구가 달라지는 이유).
- 파일 선택기 `launcher`의 **등록 위치**: `MainActivity`의 프로퍼티 초기화(또는 `onCreate`의 `setContentView` 이전). `ShellChromeClient`에 **launcher를 만들지 않는다**(ActivityResult 등록은 Activity만 가능). `ShellChromeClient`는 `MainActivity`가 넘긴 `launchFileChooser(cb, params)` 람다만 호출한다.

#### 7.3.3 `FileProvider` — 카메라 캡처(M3)

API 24+에서 `file://` URI를 다른 앱(카메라)에 넘기면 **`FileUriExposedException`** 이다. 캐처 출력은 반드시 `content://`다.

`res/xml/file_paths.xml` (템플릿 고정)
```xml
<paths xmlns:android="http://schemas.android.com/apk/res/android">
  <cache-path name="c2a_capture" path="capture/" />
</paths>
```
```kotlin
private var capFile: File? = null

fun launchCameraCapture(): Boolean {
    val dir = File(cacheDir, "capture").apply { mkdirs() }
    val f = File(dir, "cap_${System.nanoTime()}.jpg").also { capFile = it }
    // ★ authority는 런타임 packageName에서 만든다 — 리패킹이 매니페스트 값을 같이 바꾸므로 항상 맞는다
    val uri = FileProvider.getUriForFile(this, "$packageName.c2a.fileprovider", f)
    val i = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
        .putExtra(MediaStore.EXTRA_OUTPUT, uri)
        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        .setClipData(ClipData.newRawUri("c2a", uri))     // 일부 카메라 앱은 clipData로만 권한을 받는다
    return try { pickCamera.launch(i); true } catch (e: Exception) {
        capFile = null; fileCb?.onReceiveValue(null); fileCb = null
        launchDocPickerForCapture()                       // 카메라 앱이 없음 → 파일 선택기 폴백
    }
}
```
- `FileProvider`는 **`androidx.core.content.FileProvider`**(core-ktx에 포함)라 추가 의존성이 없다.
- 결과는 `pickCamera` 콜백에서 `capFile`이 **0바이트가 아닐 때만** `arrayOf(uri)`로 전달하고, 아니면 `onReceiveValue(null)`(취소 규칙과 같다).
- **승인된 파일 수명 정책(2026-12-12)**: WebView file chooser에는 전달한 `content://` URI를 다 읽었다는 완료 콜백이 없으므로, 성공 전달 직후 파일을 지우지 않는다. `cacheDir/capture/cap_<nano>.jpg`를 **최대 24시간 lease**로 보존하고, WebView가 `FileProvider.openFile(..., "r")`로 실제 읽을 때 lease를 갱신한다.
- 회수는 ① 앱 진입 시 ② 다음 캡처 직전 ③ lease 만료 작업에서 수행하며, `cap_<숫자>.jpg` 관리 파일 중 24시간 지난 파일만 삭제한다. 취소·빈 파일·콜백 전달 실패는 즉시 삭제하고, Activity가 카메라 결과 전에 종료되면 제한된 lease로 보존한다. 영속 URI 권한은 부여하지 않는다.
- 이 24시간 정책은 소유자가 P0-4 구현 검토에서 승인한 결정이며, 원래의 "결과 전달 직후 삭제" 문구를 대체한다.
- **매니페스트 `android:authorities`는 리패커가 패키지와 함께 패치**한다(같은 길이 — P1-4 값 표). 이걸 빼먹으면 첫 앱은 되는데 두 번째 18자 패키지 앱에서 `IllegalArgumentException: Failed to find configured root`나 authority 충돌이 난다.

### 7.4 브리지 (WebView 티 제거의 본체)

```kotlin
class C2ABridge(private val act: MainActivity, private val web: WebView) {

    /** 전송 ID: 임시 파일명(`dl_<nano>_<id>.bin`)에 그대로 들어가므로 **문자셋을 제한**한다(R: `../` 주입 차단) */
    private val TX_ID = Regex("^[A-Za-z0-9_-]{1,32}$")

    @JavascriptInterface fun toast(msg: String) = act.runOnUiThread { Toast.makeText(act, msg, Toast.LENGTH_SHORT).show() }

    @JavascriptInterface fun copy(text: String) { /* ClipboardManager + 토스트 */ }

    @JavascriptInterface fun share(text: String, url: String?) {
        val i = Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, listOfNotNull(text, url).joinToString("\n"))
        act.startActivity(Intent.createChooser(i, null))
    }

    @JavascriptInterface fun openExternal(url: String) { act.openCustomTab(Uri.parse(url)) }

    @JavascriptInterface fun setThemeColor(hex: String) { act.runOnUiThread { Theme.applySystemBars(act, Color.parseColor(hex)) } }

    @JavascriptInterface fun exit() { act.runOnUiThread { act.finish() } }

    /* blob:/data:/a[download] 저장: JS(`window.__c2a.saveUrl`)가 base64를 조각내어 보낸다.
       M2: transferId로 같은 이름 동시 저장을 분리하고, 네이티브에서도 크기 상한을 강제한다. */
    @JavascriptInterface fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, transferId: String) {
        if (!trusted) return
        if (!TX_ID.matches(transferId)) return                     // 길이만 보면 `../`가 통과한다(R)
        act.saveChunkToDownloads(name, mime, b64, isLast, transferId)   // §7.7
    }

    @JavascriptInterface fun abortSave(transferId: String) {
        if (!trusted) return
        act.downloads.abort(transferId)
    }
}
```

**`alert/confirm/prompt`**: `WebChromeClient.onJsAlert/onJsConfirm/onJsPrompt`에서 `MaterialAlertDialogBuilder`. 기본 WebView 다이얼로그는 "웹뷰 티"의 최대 원인.

**브리지 보안 — 실제 경계를 정직하게(M1)** `[확인]`

- 사실 1: `addJavascriptInterface`로 넣은 객체는 **모든 프레임**에 노출된다. 메인 프레임이 "신뢰"인 동안 **원격 iframe 안의 스크립트도 `C2A.saveChunk`를 부를 수 있다**.
- 사실 2: 브리지 메서드 안에서 **호출한 프레임을 알 수 없다**. `web.url`은 **최상위 문서** URL만 알려준다.
- 따라서 `trusted` 플래그(`onPageStarted`에서 host 비교)는 "지금 최상위 문서가 우리 자산인가"만 말해 준다. **서브프레임/CDN 스크립트를 막지 못한다.** 이 문서의 보안 서술은 그 수준으로만 주장한다.
- 결론(제품 전제): **입력 HTML이 로드하는 외부 스크립트와 iframe은 브리지 신뢰 경계 안**이다. 즉 "사용자가 자기가 만든 Canvas 산출물을 넣는다"는 전제가 유일한 방어선이다. 설치 안내 카드(P2-3)에 **"외부 CDN 스크립트가 들어 있는 앱은 그 스크립트가 파일 저장·공유를 호출할 수 있다"**를 한 줄 적는다.
- 완화책(지금 구현하는 것): ① 노출 메서드를 **7개로 고정**(위), ② 인자 검증(이름 128자·금지 문자, mime 128자, b64 64KB, `transferId`는 **`^[A-Za-z0-9_-]{1,32}$`**(R), 저장 총량 100MB), ③ `openExternal`은 `http(s)`만 + 자기 도메인 거부, ④ `setThemeColor`는 `Color.parseColor` 실패 시 무시, ⑤ `copy` 100KB 상한, ⑥ `exit`는 `trusted`일 때만.
- **교체 옵션(P0-4에서 시간이 남으면, 아니면 V1.5)**: `WebViewCompat.addWebMessageListener(web, "C2A", setOf("https://appassets.androidplatform.net"), listener)` + JS는 `C2AChannel.postMessage`. 이건 **origin 규칙으로 메인 문서만** 수신하므로 위 한계를 실제로 닫는다. 비용: JS 프로토콜 전면 교체(§6.2 prelude) + `androidx.webkit` 요구. **P0 기본은 `@JavascriptInterface` 유지**하고, 바꿀 때는 이 문단을 ADR-012로 갱신한다.

**파일 선택기(M3)** — `acceptTypes`·다중·카메라·취소를 전부 다룬다

```kotlin
// MainActivity 프로퍼티(등록 위치는 onCreate 이전)
private var fileCb: ValueCallback<Array<Uri>>? = null

private val pickDocs = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
    fileCb?.onReceiveValue(if (uris.isNullOrEmpty()) null else uris.toTypedArray())
    fileCb = null
}
private val pickDoc = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
    fileCb?.onReceiveValue(if (uri == null) null else arrayOf(uri))
    fileCb = null
}

fun launchFileChooser(cb: ValueCallback<Array<Uri>>, params: WebChromeClient.FileChooserParams): Boolean {
    fileCb = cb            // ★ 반드시 먼저 보관 — 취소 콜백을 위해
    val mimes = params.acceptTypes
        .filter { it.contains("/") }                 // ".pdf" 같은 확장자는 MIME이 아니다 → 버린다
        .toTypedArray()
        .ifEmpty { arrayOf("*/*") }
    return try {
        if (params.isCaptureEnabled && mimes.any { it.startsWith("image/") }) {
            launchCameraCapture()                     // M3: FileProvider URI + EXTRA_OUTPUT(§7.3.3)
        } else if (params.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
            pickDocs.launch(mimes)
        } else {
            pickDoc.launch(mimes)
        }
        true
    } catch (e: ActivityNotFoundException) {
        fileCb?.onReceiveValue(null); fileCb = null
        false
    }
}
```

- `onShowFileChooser`는 `fileCb = callback`만 하고 `launchFileChooser(params)`를 부른 뒤 `true`를 돌려준다.
- **취소 시 `filePathCallback?.onReceiveValue(null)`은 필수**다. 빼먹으면 그 `<input type=file>`이 **영구히 죽는다**(다시 눌러도 무반응).
- `acceptTypes`는 MIME 배열이다(`.pdf` 같은 확장자가 섞여 오기도 한다). `OpenDocument`는 MIME을 받으므로 확장자 항목은 거른다.
- 카메라(`isCaptureEnabled`)는 `cacheDir/capture/` 파일을 만들고 **`FileProvider` URI**로 `MediaStore.ACTION_IMAGE_CAPTURE`에 넘긴다(§7.3.3). **`file://`를 그대로 넘기면 API 24+에서 `FileUriExposedException`** 으로 죽는다. 결과 URI를 `arrayOf(uri)`로 돌려준다. 카메라 앱이 없거나 거부하면 **파일 선택기로 폴백**한다(예외를 삼키지 말고 폴백 후 `⚑` 로그).
- 반환 URI는 `content://`이고 **영속 권한이 없다**(하루 안에 만료). 페이지가 나중에 다시 읽을 거라면 `takePersistableUriPermission`을 쓰는 `ACTION_OPEN_DOCUMENT` 경로가 필요하다 — V1.5 과제로만 기록.

**다운로드(원격 URL)**: `DownloadListener`에서 `http(s)`면 `DownloadManager`(쿠키/UA 전달), `blob:`이면 위 브리지 경로로 회수. `[확인: S19]`

**다크모드**: `prefers-color-scheme`은 앱 테마(`uiMode`)를 따라간다. `setAlgorithmicDarkeningAllowed(true)`를 켜면 **다크 테마에서 밝은 HTML을 자동 반전**해 준다(과하면 끄는 옵션).

### 7.5 Edge-to-Edge 정책 (`safe=pad` / `safe=immersive`)

```kotlin
private val TYPE_BARS =
    WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()

private var lastInsets: WindowInsetsCompat? = null     // 페이지 재로드 후 재주입용(M4)

/** WebView가 스스로 IME를 처리하는 버전인가(M139+ visual viewport 리사이즈) */
private fun webHandlesIme(): Boolean {
    val v = WebView.getCurrentWebViewPackage()?.versionName ?: return false
    return (v.substringBefore('.').toIntOrNull() ?: 0) >= 139
}

private fun applyInsetsPolicy(web: WebView) {
    val immersive = PatchMeta.immersive(this)
    ViewCompat.setOnApplyWindowInsetsListener(web) { v, insets ->
        lastInsets = insets
        if (!immersive) {
            // safe=pad: systemBars+cutout은 항상 패딩.
            // IME는 "WebView가 스스로 줄이는 버전"에서 빼야 이중 축소가 없다(M4 판정 규칙).
            val types = if (webHandlesIme()) TYPE_BARS else TYPE_BARS or WindowInsetsCompat.Type.ime()
            val b = insets.getInsets(types)
            v.setPadding(b.left, b.top, b.right, b.bottom)
        } else {
            val b = insets.getInsets(TYPE_BARS)
            val ime = if (webHandlesIme()) 0 else insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
            v.post { injectInsets(v, b, ime) }
        }
        WindowInsetsCompat.CONSUMED
    }
    ViewCompat.requestApplyInsets(web)
}

/** immersive: CSS 변수 주입. 로드 전에 넣은 값은 사라지므로 onPageFinished에서 또 부른다. */
private fun injectInsets(web: WebView, b: androidx.core.graphics.Insets, imeBottom: Int) {
    web.evaluateJavascript(
        "(function(s){s.setProperty('--c2a-inset-top','${b.top}px');" +
        "s.setProperty('--c2a-inset-right','${b.right}px');" +
        "s.setProperty('--c2a-inset-bottom','${b.bottom}px');" +
        "s.setProperty('--c2a-inset-left','${b.left}px');" +
        "s.setProperty('--c2a-inset-ime','${imeBottom}px');})(document.documentElement.style);",
        null)
}

/** onPageFinished(WebViewClient)에서 호출: 새 문서에 다시 주입(M4) */
fun applyInsetsNow(web: WebView) {
    if (!PatchMeta.immersive(this)) return
    val insets = lastInsets ?: return
    val b = insets.getInsets(TYPE_BARS)
    val ime = if (webHandlesIme()) 0 else insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
    injectInsets(web, b, ime)
}
```

**M4 — 주입 타이밍·IME·이중 축소 판정 규칙**

| 문제 | 규칙 |
|---|---|
| `safe=immersive`의 CSS 변수가 **사라진다** | `onPageFinished`(=`WebViewClient` 메서드)에서 `applyInsetsNow`로 **재주입**한다. 로드 전 `evaluateJavascript`는 새 문서에 적용되지 않는다 |
| IME에서 키보드가 입력창을 덮는다 | `webHandlesIme()==false`(WebView <139)이면 **IME 인셋을 직접 패딩/변수로 준다**. true면 **주지 않는다**(visual viewport가 이미 줄어든다) |
| `safe=pad` 이중 축소 | 판정: 키보드 표시 시 ① 콘텐츠가 한 번 줄고 **아래에 빈 공간**이 생기면 → 이중 축소(IME 인셋 제외) ② 입력창이 가려지면 → 누락(IME 인셋 포함). 둘 다 아니면 통과 |
| `safe=immersive`에서 IME | `--c2a-inset-ime`를 주고, 페이지는 `padding-bottom: var(--c2a-inset-ime, 0px)`를 **원할 때만** 쓴다(강제하지 않음) |

> **택일 원칙**: 부모(decor)에 padding을 주면 WebView가 보는 inset이 0이 된다 → **둘 중 하나만** 한다. `[확인: S9]`
> `safe=immersive`에서도 `adjustResize`는 `configChanges`에 `keyboardHidden`이 있어 Activity 재생성을 막는다 — IME는 인셋으로만 다룬다.

### 7.6 뒤로가기

```kotlin
onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
    override fun handleOnBackPressed() {
        web.evaluateJavascript("window.__c2a && window.__c2a._back()") { res ->
            if (res == "true") return@evaluateJavascript
            if (web.canGoBack()) { web.goBack(); return@evaluateJavascript }
            val now = SystemClock.uptimeMillis()
            if (now - lastBackAt < 2000) finish()
            else { lastBackAt = now; Toast.makeText(this@MainActivity, "한 번 더 누르면 종료됩니다", Toast.LENGTH_SHORT).show() }
        }
    }
})
```

### 7.7 파일 저장 (blob → Downloads) — 조각 전송

> **정정(2026-12-12)**: 아래는 `IS_PENDING` 3단계를 실제 순서대로 펼친 구현이다. 원래 스니펫은 `IS_PENDING=0`만 적혀 있어 **복사 전에 파일이 공개되는** 순서 오류가 있었다. `⚑P0`

```kotlin
// JS: arrayBuffer → base64 → 48KB(raw) 조각 → C2A.saveChunk(name, mime, b64, isLast, transferId)
//     같은 전송의 조각은 JS 스레드에서 순서대로 호출된다(@JavascriptInterface는 동기 호출).
//     M2: 키를 **파일명이 아니라 transferId**로 잡고, 상한·미완료 정리를 넣는다.

private const val MAX_SAVE_BYTES = 100L * 1024 * 1024   // JS __c2a.MAX_SAVE_BYTES와 반드시 같은 값
private const val TX_IDLE_MS = 60_000L                 // 조각이 60초 끊기면 미완료로 간주

private class Tx(val name: String, val mime: String, val file: File, val out: OutputStream) {
    var written = 0L
    var lastAt = SystemClock.elapsedRealtime()
}
private val txs = ConcurrentHashMap<String, Tx>()       // key = transferId (M2)
/** R: 취소 플래그 — **큐에 넣기 전(호출 스레드)에 먼저 선다**. 큐에 남은 조각이 publish하지 못하게 한다 */
private val aborted = ConcurrentHashMap<String, Long>() // transferId → 취소 시각
private val ioThread = HandlerThread("c2a-io").apply { start() }
private val ioHandler = Handler(ioThread.looper)

// 15초마다 미완료 전송 정리: 스트림 누수·cacheDir 고갈·"isLast가 영영 안 오는" 경우를 막는다
private val sweeper = object : Runnable {
    override fun run() {
        val now = SystemClock.elapsedRealtime()
        txs.entries.filter { now - it.value.lastAt > TX_IDLE_MS }.map { it.key }.forEach { abort(it) }
        aborted.filterValues { now - it > TX_IDLE_MS }.keys.forEach { aborted.remove(it) }   // 플래그 회수
        ioHandler.postDelayed(this, 15_000)
    }
}
fun startDownloads() { ioHandler.post(sweeper) }

fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, id: String) {
    val safe = sanitizeName(name)                       // 경로 구분자/제어문자 제거, 128자 상한
    val bytes = if (b64.isEmpty()) ByteArray(0) else Base64.decode(b64, Base64.DEFAULT)
    ioHandler.post {
        if (aborted.containsKey(id)) return@post         // ⓪ 큐에 들어온 뒤에도 취소를 다시 확인(R)
        val tx = txs.getOrPut(id) {
            val f = File(cacheDir, "dl_${System.nanoTime()}_$id.bin")
            Tx(safe, mime, f, f.outputStream())
        }
        tx.lastAt = SystemClock.elapsedRealtime()
        tx.written += bytes.size
        if (tx.written > MAX_SAVE_BYTES) {               // JS를 믿지 않고 네이티브에서도 막는다
            abort(id); toast("저장 실패: 100MB 초과"); return@post
        }
        try { tx.out.write(bytes) } catch (e: IOException) { abort(id); toast("저장 실패: ${e.message}"); return@post }
        if (!isLast) return@post
        runCatching { tx.out.flush(); tx.out.close() }
        txs.remove(id)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            // publishToDownloads가 자기 임시 파일을 finally에서 회수한다. 실패는 여기서 **삼켜 토스트**한다
            try { publishToDownloads(tx.file, tx.name, tx.mime) }
            catch (e: Exception) { tx.file.delete(); toast("저장 실패: ${e.message}") }
        } else {
            // ★ API 24~28: 파일 소유권을 SAF 콜백으로 넘긴다. **여기서 delete하면 대화상자 전에 원본이 사라진다**(R2)
            val accepted = requestSafSave(tx.file, tx.name, tx.mime)
            if (!accepted) { tx.file.delete(); toast("저장 중입니다 — 대화상자를 닫은 뒤 다시 시도하세요") }
        }
    }
}

/** JS의 abortSave 또는 스위퍼가 호출: **플래그를 먼저(호출 스레드)**, 스트림·파일 정리는 큐에서 */
fun abort(id: String) {
    aborted[id] = SystemClock.elapsedRealtime()          // ① 이 줄이 publish보다 앞서야 한다(R)
    ioHandler.post {
        val tx = txs.remove(id) ?: return@post
        runCatching { tx.out.close() }
        tx.file.delete()
    }
}

@RequiresApi(Build.VERSION_CODES.Q)
private fun publishToDownloads(file: File, name: String, mime: String) {
    val res = contentResolver
    val values = ContentValues().apply {
        put(MediaStore.Downloads.DISPLAY_NAME, name)
        put(MediaStore.Downloads.MIME_TYPE, mime)
        put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/c2a")
        put(MediaStore.Downloads.IS_PENDING, 1)           // ① pending 상태로 먼저 insert
    }
    val uri = res.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
        ?: throw IOException("MediaStore insert 실패")
    try {
        res.openOutputStream(uri, "w")!!.use { out ->    // ② 복사 → 스트림 close
            file.inputStream().use { it.copyTo(out) }
        }
        res.update(uri, ContentValues().apply {           // ③ 복사가 끝난 뒤에만 공개
            put(MediaStore.Downloads.IS_PENDING, 0)
        }, null, null)
    } catch (e: Exception) {
        res.delete(uri, null, null)                       // ④ 실패 시 0바이트 항목 회수
        throw e
    } finally {
        file.delete()                                     // ⑤ MediaStore가 사본을 가졌으므로 임시 파일은 항상 회수
    }
    toast("저장됨: Downloads/c2a/$name")
}
```

**M2 규칙 4개**

| 규칙 | 값 | 이걸 빼면 |
|---|---|---|
| 키 | `transferId`(JS가 저장 1건마다 생성) | 같은 파일명 동시 저장 시 **두 스트림이 섞인다** |
| 크기 상한 | 100MB(JS·네이티브 양쪽) | `fetch`한 blob이 cacheDir를 채워 앱이 죽는다 |
| 미완료 타임아웃 | 60초 무조각 → abort | `isLast`가 안 오면 **스트림·임시파일이 영구 누수** |
| 중단 API | `C2A.abortSave(transferId)` | 페이지가 저장을 취소해도 네이티브가 계속 받는다 |
| 중단 순서(R) | `abort()`가 **호출 스레드에서 플래그를 먼저** 세우고 정리는 큐에서 | 큐 뒤에 쌓인 마지막 조각이 **publish해 부분 파일이 Downloads에 남는다** |

> 같은 이름을 **동시에** 두 번 저장하면 MediaStore가 `name (1)`로 중복 생성한다 — 실패가 아니므로 그대로 둔다(리포트 `DUPLICATE_SAVE` info).
> `MainActivity.onCreate`에서 **`downloads.start()`를 한 번** 부른다 — 안 부르면 스위퍼가 안 돌아 미완료 전송이 정리되지 않는다.

**순서를 뒤집으면**(`IS_PENDING=0`으로 먼저 insert) 다운로드 앱·갤러리·Media Scanner가 **0바이트/깨진 파일**을 먼저 집어가고, 복사 중인 파일이 다른 앱에 노출된다. `IS_PENDING=1 → insert → openOutputStream 복사 → close → IS_PENDING=0 → update`가 최소 조건이고, 실패 시 `delete`가 4번째 조건이다.

---

## 8. ③ 리패커 파이프라인 (권장안)

### 8.1 템플릿 베이킹 (1회, 개발자 PC)

```bash
# 템플릿 베이킹은 스크립트 하나로 끝난다(make 없음 — Windows에 make가 없다, B6)
python tools/bake_template.py     # ① assembleRelease ② unsigned 복사 ③ META-INF 제거
                                   # ④ arsc STORED 확인 ⑤ 엔트리 검증 ⑥ template/manifest.json 작성
python tools/verify_template.py template/template.apk
```

> `make template` / `make test` 표기는 **문서·스크립트·안내 어디에도 쓰지 않는다**. Makefile은 만들지 않고, 모든 명령은 `python tools/*.py` 또는 `c2a ...`다(Windows 기본 환경 전제, B6).
> wrapper가 없으면 먼저 §7.0의 3경로 중 하나로 만든다. `bake_template.py`는 wrapper 부재를 감지하면 그 안내를 출력하고 exit 3으로 끝난다.
>
> 템플릿은 **서명하지 않는다**. 매 요청에 서명한다. `apktool`을 쓰지 않으므로 `resources.arsc` 재인코딩 위험이 0. `[확인: S3,S6]`

### 8.2 요청 경로 (P1 권장: 경로 C)

```
1. patch_html()                    ~5ms     텍스트 변환 + 리포트
2. render_icons()                  ~20ms    Pillow: 적응형 10장 + 레거시 5장 = **15장**
3. patch_axml(manifest, values)    ~0.4ms   §8.3
4. rewrite_zip(template, entries)  ~25ms    실측(1.47MB/64엔트리)
5. zipalign -p -f 4                ~10ms    arsc 4바이트 정렬
6. apksigner sign --v2 --v3        ~600~1500ms [추정]  ← 병목
합계: 0.05~0.07초 + 서명
```

D 경로(무JVM)로 가면 5·6을 Python에서 끝내 **총 100ms 이하**를 노릴 수 있다(REapk의 native zipalign + v2 서명 사용). `[추정]` `⚑P1`

> **참고**: 5번(`zipalign`)은 ZIP을 다시 쓰는 우리 `zipops`가 **쓰면서 정렬**(STORED 엔트리 데이터 오프셋을 4바이트 배수로)하면 별도 프로세스 없이 대체할 수 있다. 그래도 `zipalign -c -v 4`로 **검증은 반드시** 한다(정렬 규칙을 잘못 구현하면 설치는 되고 실행 중 깨지는 형태라 조용히 지나간다). `.so`가 없는 셸이라 16KB 페이지 정렬 대상은 없다.

### 8.3 매니페스트 값 패치 규칙

| 값 | AXML 타입 | 패치 방법 | 비고 |
|---|---|---|---|
| `package` | string | **고정 길이** `app.c2a.` + 10자(소문자+숫자) → 문자열 풀 재작성 없이 **같은 길이 치환** | 리소스 참조가 ID 기반이라 arsc의 패키지명과 달라도 동작 `[확인: S2]` |
| `android:label` | string | 문자열 풀 재작성(실측 0.3~0.4ms) | 길이 자유 |
| `android:versionCode` | int(0x10) | 4바이트 값만 교체 | 업데이트 판정용 |
| `android:versionName` | string | 문자열 풀 재작성 | 선택 |
| `android:screenOrientation` | int(enum) | 4바이트 값만 교체 | portrait=1, unspecified=-1 |
| `android:debuggable` | boolean | 4바이트 | 릴리스 false |
| `android:allowBackup` | boolean(0x12) | 4바이트 + `rawValue=NO_INDEX` | 기본 `true`, `--no-backup`이면 `false`(R3). 템플릿에 **반드시 존재**해야 하고(없으면 `E0402`), `res/xml/` 두 파일은 그대로 둔다 |

**왜 `package` 길이를 고정하나**: 문자열 풀 재작성 없이 **바이트 오프셋이 그대로** 유지돼 패치가 사실상 memcpy가 된다. 패키지명에 의미를 둘 필요도 없다(사용자에게 보이는 건 label). `[추정: 구현 최적화]`

**왜 arsc 패키지명을 안 바꾸나** `[확인: S2]`: aapt는 `AndroidManifest.xml`의 `package`로 arsc 패키지명을 정하지만, **둘이 달라도 되는 게 정상**이다(MIUI `miuisystem.apk`: manifest `com.miui.system` / res `miui.system`). 리소스 참조는 `0x7f...` ID 기반이고, 우리 셸은 **커스텀 attr을 정의하지 않으므로** `http://schemas.android.com/apk/res/<pkg>` 네임스페이스 이슈도 없다. → **manifest만 바꾸면 충분**. `⚑P0(설치·리소스 해석 확인)`

#### 8.3.1 AXML 패치의 진짜 함정 2개 (B7)

**함정 ① — 부분 문자열 오염(바이트 검색-치환 금지)**

패키지 문자열 `app.c2a.k3f9x2m8q1`은 액티비티 값 `app.c2a.k3f9x2m8q1.MainActivity` 안에 **부분 문자열**로 들어 있다. 파일 전체에서 `b"app.c2a.k3f9x2m8q1"`을 찾아 치환하면 **클래스명까지 바뀌어 정정 1이 무력화**되고 실행 시 `ClassNotFoundException`이 난다. 길이가 같아서 **성공한 것처럼 보인다**.

- 규칙: 패치 전에 **문자열 풀을 파싱해 엔트리 (offset, length) 목록**을 만들고, 속성의 `rawValue`/`data`가 가리키는 **그 엔트리만** 덮는다. 파일 바이트 검색은 금지.
- 필수 테스트: 패키지만 바꾼 뒤 **다른 모든 풀 엔트리가 바이트 동일**임을 확인(`test_axml.py::test_no_collateral_string_change`) — ① `...MainActivity` ② `C2A App` ③ `1.0`.

**함정 ② — 풀 엔트리 공유(참조 카운트)와 정렬 플래그**

`label`/`versionName`이 다른 속성과 **같은 풀 엔트리**를 공유할 수 있다(예: 앱 label과 activity label이 둘 다 `C2A App`). 제자리 교체하면 **다른 속성 값까지 바뀜**.

- 교체 전에 전체 AXML을 훑어 그 **인덱스의 참조 횟수**를 센다.
  - 참조 1회 → 그 엔트리만 교체(오프셋 재계산).
  - 참조 2회 이상 → **풀 끝에 새 엔트리를 추가**하고 해당 속성 인덱스만 새 인덱스로 바꿈(다른 참조 불변).
- **`SORTED_FLAG`(0x1)**: 풀 flags에 정렬 비트가 켜져 있으면 문자열이 오프셋 순으로 정렬돼 있다는 뜻이고 aapt2가 이를 신뢰한다. 끝에 추가하면 정렬이 깨지므로 ① 추가 후 **`SORTED_FLAG`를 내린다**(UTF8_FLAG `0x100`은 유지) — 기본. ② 정렬을 유지하려면 전체 재작성(§P1-4a)이다.
- **UTF-8 풀의 이중 길이**: UTF-8 엔트리는 `UTF-16 길이` + `UTF-8 바이트 길이` 두 개를 **가변길이(1~2바이트)** 로 갖는다. 한글 라벨에서 둘을 혼동하면 오프셋이 어긋나 **풀 전체가 깨진다**. 인코딩/디코딩을 한 함수 쌍으로만 쓰고, 라운드트립 테스트(한글·이모지·40자)를 고정한다. NUL은 수정 UTF-8 `0xC0 0x80`.
- **`versionCode`의 `rawValue`**: typed 값(`dataType=0x10`)만 바꾸면 **`rawValue`가 옛 `"1"`** 을 가리킨 채 남아 `aapt2 dump badging`이 옛 값을 보여준다 → `rawValue = 0xFFFFFFFF`(NO_INDEX)로 지운다. `screenOrientation`(enum)도 같다.

> 고정 테스트 5개: ① 부분 문자열 불변 ② 공유 엔트리 분리 ③ SORTED_FLAG 내림 후 dump 정상 ④ 한글 라벨 라운드트립 ⑤ `rawValue=NO_INDEX`.

### 8.4 파이프라인 함정 체크리스트

| # | 함정 | 증상 | 대응 |
|---|---|---|---|
| 1 | `resources.arsc` 압축 | `INSTALL_FAILED_... 4-byte boundary` | 템플릿에서 STORED 고정, `zipalign` 후 재확인 `[S14]` |
| 2 | 서명 후 수정 | `INSTALL_PARSE_FAILED_NO_CERTIFICATES` / v2 검증 실패 | `zipalign`→`apksigner` 순서 고정 `[S15]` |
| 3 | v1만 서명 | Android 11+ 설치 거부 | `--v2-signing-enabled true --v3-signing-enabled true` `[S14]` |
| 4 | AXML 속성 추가 | 값이 조용히 무시됨 | **속성 추가 금지**, 값만 패치 `[S30]` |
| 5 | 어댑티브 아이콘 우선 | 아이콘 안 바뀜 | §9 정책 |
| 6 | `mipmap` 밀도 누락 | 저해상 기기에서 아이콘 없음/깨짐 | 5밀도 전부 생성 |
| 7 | 패키지 충돌 | 기존 앱 덮어씀/설치 거부 | `slug+hash`, 서로 다른 HTML은 다른 패키지 |
| 8 | 같은 패키지·다른 키 | `UPDATE_INCOMPATIBLE` | 패키지별 결정적 키(§10) |
| 9 | versionCode 미증가 | 업데이트 거부 | 빌드마다 +1 (`state/<pkg>.json`) |
| 10 | `usesCleartextTraffic=false` + http CDN | 리소스 로드 실패 | 리포트에 `CLEARTEXT_CDN` 경고 |
| 11 | `about:blank` 히스토리 | 뒤로가기 한 번에 종료 | 로드 후 `clearHistory()` |
| 12 | 대용량 HTML | 압축·전송 지연 | 30MB 상한 + level6 |

### 8.5 `resources.arsc` 규칙 충돌 해소 (B8)

원고는 "arsc는 절대 교체 대상 아님"(불변식 1·P1-4c)과 "arsc 4바이트 색 패치는 기본 ON"(P1-4b)을 동시에 적어 **모순**이었다. 규칙을 이렇게 **하나로** 고정한다.

> **규칙**: `resources.arsc`는 **재생성하지 않는다**. 단, P1-4b의 **4바이트 값 패치본**은 `STORED + 4바이트 정렬`로 **교체**한다.

ZIP writer 우선순위(충돌 해소):

| 상황 | 어떻게 되는가 |
|---|---|
| 비교체 엔트리 | 로컬 헤더 + 압축 데이터 페이로드를 **바이트 그대로** 복사(재압축 금지) |
| 앞 엔트리 크기가 바뀜(HTML 교체) | 뒤 엔트리 오프셋이 밀린다 → **오프셋은 항상 재계산**한다("그대로"는 페이로드에만 적용) |
| 밀린 결과 `resources.arsc`가 4의 배수가 아님 | **정렬 패딩(extra field `0xD935`) 삽입이 이긴다** — 바이트 보존보다 정렬이 우선 |
| 정렬 대상 | **STORED 엔트리 중 arsc·(있다면) `.so`만**. deflate 엔트리는 정렬하지 않는다 |

**순서 고정**: ① 모든 교체 적용 → ② arsc가 패치본이면 `method=stored` 강제 → ③ 정렬 패딩 삽입 → ④ 중앙 디렉터리 오프셋 재계산 → ⑤ `zipalign -c -v 4` 검증(실패 `E0407`).

> 정렬 검증을 빼면 "설치는 되고 가끔 실행 중에 깨지는" 형태라 조용히 지나간다. `zipalign -c`는 **필수**다.

---

## 9. 아이콘 · 스플래시 · 테마

### 9.1 아이콘 3소스

| 소스 | 생성 | 비고 |
|---|---|---|
| PNG 업로드 | 1024px 권장 → 적응형 10장 + 레거시 5장(§9.2) | 투명 배경 허용. **fit 모드**로 축소 방식 선택(M9) |
| 이모지 | 컬러 이모지 폰트 → PNG, 배경색 위 중앙 배치 | 플랫폼별 렌더 차이 → **Noto Color Emoji 고정** 권장 |
| 글자+배경색 | 이니셜 1~2자, 배경 대비 자동(명도 기반) | 가장 빠르고 균일 |

### 9.2 아이콘 정책 — **적응형 + 레거시 병행**(B1 A안 확정)

`minSdk 24`를 유지하는 한 **두 벌이 모두 필요**하다. 적응형만 있으면 API 24~25에서 기본 아이콘, 레거시만 있으면 API 26+에서 "축소된 옛날 앱" 룩이 된다.

| 대상 | APK 안 파일 | 크기 | 개수 |
|---|---|---|---|
| 적응형(API 26+) | `res/mipmap-anydpi-v26/ic_launcher.xml`(고정) + `ic_launcher_foreground.png` + `ic_launcher_background.png` | 108/162/216/324/432px | 1 XML + **10** |
| 레거시(API 24~25) | `mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher.png` | **48/72/96/144/192px** | **5** |
| 합계 교체 대상 | | | **15** (XML은 교체 안 함) |

```xml
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
  <background android:drawable="@mipmap/ic_launcher_background"/>
  <foreground android:drawable="@mipmap/ic_launcher_foreground"/>
</adaptive-icon>
```

XML은 템플릿에서 **고정**이고, 요청마다 바뀌는 건 **PNG 15장**뿐이다. 적응형은 런처가 원형/스퀘어클/스퀴클로 마스킹해도 **네이티브 앱과 동일한 룩**이 된다. `[확인: 어댑티브 아이콘 우선순위 일반 사실]` `⚑P0(실기 확인)`

**레거시 합성 규칙(P1-3)**
- 적응형 전경·배경에서 **그 자리에서** 레거시를 만든다: 배경으로 캔버스를 꽉 채우고, 전경을 같은 비율로 올린 뒤 48/72/96/144/192로 리샘플(`LANCZOS`).
- 레거시 아이콘은 API 24~25 런처에서 **마스킹 없이 그대로** 보이므로(일부 런처는 원형 마스크), 모서리가 각지지 않게 **둥근 모서리(반지름 0.2×size)** 로 그리고 바깥은 투명.
- 배경은 **불투명**(투명이면 런처가 검은 배경을 깐다 — 적응형과 동일 규칙).

**M9 — 업로드 PNG의 축소 방식을 나눈다**

| 소스 | `--icon-fit` 기본 | 처리 |
|---|---|---|
| 이모지·글자(글리프) | `safe` | 캔버스 중앙 **66.7%**(72/108 안전영역) 안에만 그린다 — 마스킹해도 잘리지 않음 |
| 업로드 PNG(사진형) | **`fullbleed`** | 캔버스를 **꽉 채운다**(cover). 66.7%로 줄이면 테두리 있는 축소본이 되어 "앱 아이콘"이 아니라 "사진 넣은 아이콘"이 된다 |
| 수동 지정 | `--icon-fit fullbleed\|safe\|contain` | `contain`은 원본 전체를 안전영역 안에 (여백 허용) |

- `fullbleed`는 마스킹에서 가장자리가 잘릴 수 있다 → `--icon-preview out/icon-preview.png`(원형·스퀘어클·스퀴클 3종)로 **생성 시점에 확인**할 수 있게 한다.
- 레거시 합성에도 같은 fit을 적용한다(fullbleed면 전경을 100%로).
- 리포트에 `icon.fit`을 기록한다(같은 입력·같은 옵션 = 같은 결과 유지).

### 9.3 스플래시 / 상태바

- `core-splashscreen:1.2.0`으로 API 23+까지 Android 12 스플래시 백포트 `[확인: S21]`.
- `windowSplashScreenBackground` = 추출한 theme color, `windowSplashScreenAnimatedIcon` = 생성 아이콘(정적 PNG).
- **API 31+ 기본 동작**: 아이콘을 안 주면 **런처 아이콘을 자동 사용**한다 → 아이콘만 잘 만들어도 스플래시가 "앱"처럼 보인다.
- 상태바: `WindowInsetsControllerCompat.isAppearanceLightStatusBars = (밝기 > 0.5)`. `setStatusBarColor`는 API 35에서 무의미(투명+edge-to-edge)하므로 **루트 배경색**으로 처리. `[확인: S13]`
- 첫 프레임 흰 깜빡임: `window.setBackgroundDrawable(themeColor)` + `WebView.setBackgroundColor(themeColor)` + 스플래시 배경 동일색. 3중으로 맞춰야 안 보인다.

---

## 10. 서명 키 정책 비교

| 정책 | 업데이트 가능 | 키 유출 반경 | 운영 | 판정 |
|---|---|---|---|---|
| 매 요청 임시 키 | ❌ (재설치 필요, 데이터 소실) | 0 | 단순 | 금지 |
| **단일 고정 배포 키** | ✅ | **전체**(유출 시 모든 앱 위조 가능, 패키지명만 알면 사칭) | 단순 | 비권장 |
| **앱별 결정적 파생키** (HKDF) | ✅ | **1앱** | DB 불필요, 재현 가능 | **권장** |
| 앱별 랜덤 키 + DB | ✅ | 1앱 | DB/백업 필수, CLI에선 관리 부담 | 웹서비스에서만 |

**구현(Python, 10ms대)** `[추정]`:

```python
seed = hkdf_sha256(master=b"<32B secret>", info=b"c2a-sign-v1|" + package.encode(), length=32)
key  = ec.derive_private_key(int.from_bytes(seed, "big") % CURVE_ORDER, ec.SECP256R1())
cert = self_signed(key, subject=package, days=36500)      # 100년
pkcs12.serialize_key_and_certificates(b"c2a", key, cert, None, BestAvailableEncryption(b"c2a"))
```

- `apksigner`이 PKCS#12 + EC P-256을 받는지 P1에서 1회 확인. `⚑P1`
- **주의**: 파생키는 마스터 시크릿이 곧 "모든 앱의 서명 권한"이다. CLI는 `C2A_HOME/master.key`(기본 `~/.c2a`, 0600), 웹은 KMS/시크릿 매니저. **절대 저장소에 커밋 금지.**
- 서버에서 서비스할 때 패키지명이 전 사용자 공통이면 **타 사용자 앱과 충돌**한다 → 패키지 해시에 **유저/설치 salt**를 섞는다(로컬은 `machine-id`, 웹은 `userId`).

**B10 — 서명 명령·비밀번호·파일 보호**

1. **`--max-sdk-version`을 넣지 않는다.** 이 값은 "서명이 검증되는 최고 API"다. `36`으로 고정하면 API 37+ 기기에서 검증 범위를 **스스로 좁히는** 셈이다. `--min-sdk-version 24`만 명시하고 max는 도구 기본값에 맡긴다.
2. **비밀번호·alias의 단일 출처는 P1-5**(계획서)다: `alias=c2a`, p12 비밀번호 `c2a-<pkg>`(결정적·비밀 아님). 이 문서를 포함한 어디에도 두 번째 규칙을 두지 않는다.
3. **Windows 파일 보호**: 0600은 Windows에서 사실상 무력하다. `master.key`·`*.p12`에 **`icacls` ACL**(상속 제거 후 현재 사용자만 R/W) 또는 **DPAPI**(`CryptProtectData`) 중 하나를 P1-5에서 구현하고, `doctor`가 권한 상태를 출력한다. 비밀번호가 공개 규칙이라 **파일 권한이 유일한 방어선**이다. **명령은 `icacls <file> /inheritance:r /grant:r "%USERNAME%:(R,W)"` 한 줄**이다 — `:R`과 `:W`를 따로 주면 두 번째가 첫 ACE를 교체해 **쓰기 전용**이 된다(R5).
4. `state/`·`keys/`의 경로는 **`C2A_HOME` > `~/.c2a`** 하나로만 쓴다(저장소 내부 `.c2a/` 표기는 B6에서 폐기). 상태는 **패키지별 파일** `state/<pkg>.json`이고(B12), 전역 `state.json` 하나를 쓰지 않는다.

---

## 11. P0 → P1 → P2 체크리스트

### P0 — 셸 1개 (계획서 기준 3일: P0-1~P0-5)

> 일정은 **계획서가 정본**이다. 이 문서의 "반나절~하루"는 폐기(L). 실기 `⚑` 15행과 픽스처 **6종(P0 5종 + P1 전용 1종)** 을 넣으면 3일이 현실적이다.

**선행(M5)**: P0용 픽스처 5종(01~05) + **P1 전용 1종(06)** + 불량 4종 + `expected/*.analysis.json`과 `tools/env_check.py`를 **P0-1 앞에서** 만든다. 계획서가 P0-2에서 `fixtures/01`을 쓰고 §9.8에서 `env_check.py`를 먼저 부르는데 생성 스텝이 없던 순서 오류를 바로잡은 것이다(계획서 §P0-0).

**산출**: `template.apk`(서명 없음), 샘플 HTML 5종(P0) + 1종(P1 전용) 픽스처.

- [ ] `WebViewAssetLoader`로 `https://appassets.../assets/index.html` 로드 (file:// 금지)
- [ ] `⚑` ESM 로드: `<script type="module">` + import map 동작
- [ ] `⚑` `localStorage`가 **앱 강제종료 후에도** 남는다
- [ ] `⚑` `canvas.getImageData()` 예외 없음
- [ ] `⚑` safe-area: 노치 기기에서 상단 텍스트가 안 가린다(`safe=pad`)
- [ ] `⚑` `alert/confirm/prompt` → Material 다이얼로그
- [ ] `⚑` `blob:` 다운로드 → `Downloads/c2a/`에 파일 생성 + 열기
- [ ] `⚑` `<input type=file>` → 파일 선택기
- [ ] `⚑` 뒤로가기: 모달 닫기 → 히스토리 → 두 번 종료
- [ ] `⚑` 다크모드에서 `prefers-color-scheme: dark` 반영
- [ ] `⚑` 첫 프레임 흰 깜빡임 없음(테마색 배경)
- [ ] `⚑` 텍스트 선택/터치 하이라이트 "웹 티" 없음
- [ ] `⚑` `resources.arsc`가 STORED인지 `unzip -v`로 확인
- [ ] `⚑` B4: `--zoom free`(기본)에서 **핀치 줌이 되고** 확대 버튼 티가 없다 / `--zoom lock`에서 안 된다
- [ ] `⚑` B4: `--dark off`에서 알고리즘 다크닝이 꺼지고(밝은 페이지가 다크로 반전되지 않음), `auto`에서 반전된다
- [ ] `⚑` **B1**: API 24~25 에뮬레이터에서 런처 아이콘이 **우리 레거시 PNG**다(기본 아이콘 아님) — 최신 폰만 보면 통과하는 거짓 Gate를 막는 항목
- [ ] `⚑` **B5**: **`applicationId`만** 바꾼 사본이 **실행된다(활동 클래스 해석 확인 — 부분)**. `namespace`는 절대 바꾸지 않는다(바꾸면 R 클래스·소스 패키지가 어긋나 컴파일이 깨진다 — 이게 정상 경로다). 재빌드 산출물은 패키지명이 한쪽으로 맞춰지므로 `manifest package ≠ arsc package`의 최종 판정은 **G1-4**다

**픽스처 6종 = P0 5종 + P1 전용 1종**(전부 Canvas/Artifacts 실제 산출물 유형 — M5에서 P0-1 **앞에** 생성):
1. Tailwind Play CDN + 정적 마크업
2. React + Babel standalone (JSX 인라인)
3. Chart.js + `canvas.getImageData`
4. Three.js (WebGL) 간단 씬
5. `localStorage` CRUD + `blob:` CSV 내보내기
6. **P1 전용** — React 전역(`React.createElement`/`createRoot`)만 있고 React `<script src>`가 없는 문서. P0에서 열면 흰 화면/`ReferenceError`가 **정상**이며, P1-2 UMD 주입 뒤에만 "앱처럼"이 된다(R1). P0의 Gate는 **01~05**만 본다.

### P1 — CLI 변환기

```bash
c2a doctor                       # java/apksigner/zipalign/Pillow 존재 확인
c2a inspect input.html           # 패치 리포트만
c2a build input.html --name "습관 트래커" --emoji 🧪 --bg "#111827" \
        --orientation portrait --out out/
# → out/app.c2a.k3f9x2m8q1.apk + out/report.json
c2a verify out/*.apk             # apksigner verify --print-certs
```

- [ ] **서명 포함 1.5초 이내** `[추정]` (경로 C) / 0.2초 이내(경로 D 스파이크)
- [ ] 같은 입력 2회 빌드 → **같은 키·증가된 versionCode** → 폰에서 **업데이트 설치 성공**
- [ ] 폰에 앱 3개 동시 설치, 각각 다른 아이콘/이름
- [ ] `--orientation auto`에서 회전 시 상태 유지
- [ ] JSX 픽스처(`02-react-jsx-babel.html`)가 **Babel CDN 없이** 뜬다(사전 트랜스파일)
- [ ] React 전역만 있고 React 스크립트가 없는 입력이 **UMD 주입으로 뜬다**(B9 A안, `report.transform.react.mode="inject"`)
- [ ] 같은 입력에 `--strict-runtime` → `E0205`로 **빌드 중단**(APK 미생성)
- [ ] `--selectable all`에서 결과 카드 텍스트 드래그 복사 / `auto`에서 본문만 선택
- [ ] 잘못된 입력(멀티파일, 30MB 초과, `<html>` 없음)에서 **명확한 에러**
- [ ] `⚑` 경로 D 스파이크: 무JVM 서명으로 200ms 이내 가능한지 1회 측정

### P2 — 웹 UI

- [ ] 드래그앤드롭 + 붙여넣기 탭
- [ ] **모바일 프레임 미리보기**(iframe, `sandbox` 격리, 별도 origin)
- [ ] 다운로드 버튼 + "출처를 알 수 없는 앱" 안내 카드(스크린샷 3장)
- [ ] 실패 케이스 리포트 노출(경고 리스트)
- [ ] 큐/타임아웃/동시성 (§12)
- [ ] B11: `Host`/`Origin` 위조 요청과 토큰·쿠키 없는 `POST /api/jobs`가 **거절**된다(localhost 포함)
- [ ] R6: `--port 9000`·`--host 0.0.0.0`(폰에서 LAN IP 접속)에서 UI·**SSE 진행률**·**APK 다운로드**가 모두 동작(동적 Host 허용 목록 + HttpOnly 쿠키)
- [ ] B12: 같은 패키지 2건 동시 빌드에서 `versionCode` 중복·p12 이중 생성 **없음**, 다른 패키지 2건은 각자 `state/<pkg>.json`에 쓰고 서로 덮어쓰지 않음

---

## 12. 웹 서비스(P2)의 현실 장애물

| 장애물 | 실제로 무슨 일이 나나 | 대응 |
|---|---|---|
| **사이드로드 이탈률** | Chrome이 APK를 "기기를 손상시킬 수 있음"으로 경고, 설치 시 "출처를 알 수 없는 앱 허용" 1회, Play Protect "검사받지 않은 앱" | ① 카드에 최종 APK `aapt2 dump badging` 권한 배열과 `allowBackup`을 표시 ② Android 9 이하 HTTP(S) DownloadManager 경로에서 `WRITE_EXTERNAL_STORAGE` 런타임 요청, SAF/MediaStore·공유·클립보드는 별도 런타임 저장소 권한 없음 ③ 기기별 설치 3단계와 출처가 명시된 실제 화면 예시 ④ `Content-Type: application/vnd.android.package-archive` + `Content-Disposition: attachment` ⑤ Play Protect에서 진행 여부는 사용자가 선택 |
| **OOM/타임아웃** | 동시 요청에 JVM(apksigner) 다중 기동 → 메모리 폭발, 30초 타임아웃 | 요청당 워커 1개 + **동시성 상한(CPU/2)**, 큐, 60초 하드 타임아웃, 임시 디렉터리 회수. JVM은 **워커 상주**(재기동 제거) |
| **상태 파일 경합(B12)** | 워커 `cpu//2` 병렬에서 **다른 패키지**끼리도 전역 `state.json` 하나를 읽고-쓰면 lost update가 나고, **같은 패키지** 동시 빌드는 `versionCode` 중복·`.p12` 이중 생성이 난다 | ① 상태를 **패키지별 파일** `state/<pkg>.json`으로 분리(서로 다른 패키지의 쓰기가 만나지 않음) ② 같은 패키지는 `<C2A_HOME>/locks/<pkg>.lock`(Windows `msvcrt.locking`, POSIX `fcntl.flock`)으로 `bump → p12 확인/생성 → state 저장` 구간을 직렬화. 파일 분할과 잠금은 **대체가 아니라 보완**이다. "P1의 단일 사용자 CLI 전제"가 P2에서 깨지는 지점을 명시적으로 기록 |
| **악성 HTML** | 서버가 HTML을 **실행**하면 XSS/SSRF | 변환은 **절대 실행하지 않음**(텍스트 처리). 미리보기만 iframe `sandbox="allow-scripts"` + **별도 origin** + CSP. 외부 fetch 금지 |
| **로컬 API 무방비(B11)** | `127.0.0.1` 바인딩이어도 사용자가 방문한 아무 사이트가 `POST http://127.0.0.1:8787/api/jobs`를 보낼 수 있다(CORS는 **응답 읽기만** 막는다) | ① 모든 `/api/*`에 **`Host` 허용 목록을 바인딩에서 동적 생성**(`build_allowed_hosts(host, port)` — `--port 9000`도 LAN IP도 따라간다. 8787 고정 금지, R6) + **`Origin`/`Sec-Fetch-Site` 검증**(브라우저발 cross-origin은 `E0007`로 거부, `Origin: null` 포함, 잘못된 Host는 `E0006`) ② **localhost에서도 인증 요구**: 세션은 **HttpOnly 쿠키**(`c2a_sess`, `SameSite=Lax`)이고 `?t=`는 `GET /`에서 쿠키를 심을 때만 받는다 — `EventSource`·`<a download>`가 헤더를 못 붙이기 때문(R6). 인증이 없으면 **`E0008`** ③ `--token` 미지정이면 **기동 시 자동 생성**해 콘솔에 URL을 1회 출력 ④ `--host 0.0.0.0`일 때만 토큰 필수라는 현 규칙은 폐기 |
| **자원 고갈** | 30MB HTML, zip bomb, 경로 이탈(`../../`) | 입력 30MB 상한, 엔트리명 화이트리스트, `assets/` 하위만 쓰기 |
| **남용(피싱 로더)** | 누구나 "은행 앱"을 만들어 배포 | ① 앱 이름/패키지 검수 ② **오프라인 전용(INTERNET 권한 제거)** 옵션을 기본 추천 ③ 약관·신고 채널 ④ 워터마크(설정 화면) |
| **비용** | 서명·압축 CPU | 결과 APK 캐시(같은 해시 → 재사용), CDN 엣지 저장 |

**P2-3 설치 안내 계약(2026-12-13)**

- 설치 카드의 초기 표시는 템플릿 APK의 실제 metadata이며, 빌드 완료 뒤에는 해당 작업의 서명 APK report로 권한·패키지·versionCode·서명 SHA-256·`allowBackup`을 교체한다. 권한은 최종 APK에 대해 실행한 `aapt2 dump badging` 출력 그대로다.
- Build Tools 36.0.0의 현재 APK에서 badging은 `INTERNET`, `WRITE_EXTERNAL_STORAGE(maxSdk 28)`, `app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`, `READ_EXTERNAL_STORAGE(maxSdk 28)`를 출력한다. 마지막 READ는 같은 APK의 `dump xmltree`와 `dump permissions`에는 나타나지 않는 도구 출력 차이다. UI/report에는 badging 값을 보존하고 그 차이를 명시하며, READ를 앱의 런타임 요청 권한이라고 부르지 않는다.
- 셸 코드에서 확인된 동작: API 28 이하 HTTP(S) 원격 다운로드는 DownloadManager 실행 전에 `WRITE_EXTERNAL_STORAGE`를 요청한다. API 24–28 blob 저장은 `ACTION_CREATE_DOCUMENT` SAF, API 29 이상은 Downloads MediaStore 경로다. 공유 시트·클립보드는 별도 런타임 권한을 요청하지 않는다. 매니페스트 `allowBackup=true`; 백업·기기 이전 규칙은 `app_webview/`를 포함하고 WebView 캐시 디렉터리를 제외한다.
- Samsung 공식 지원 페이지의 설치 화면은 실제 예시지만 캡처 자체에 One UI 버전이 없다. Android 14 TechBone 캡처는 AOSP 계열 예시로 라벨링하고 One UI 화면으로 제시하지 않는다. 최신 One UI 버전이 화면에서 검증되는 자료가 확보되기 전까지 최신 One UI 스크린샷 Gate는 OPEN이다.
- 서버는 같은 Wi-Fi 사용을 기본 안내한다. Tailscale 자체를 공개 서비스라 부르지는 않지만 접속 범위가 tailnet으로 넓어지고, 공개 터널은 외부 엔드포인트와 남용 표면을 추가하므로 권장 경로로 안내하지 않는다. 자동 토큰 URL은 콘솔에 한 번만 출력하고, LAN 접속 데이터는 인증된 `/api/guide`에서만 준다.

> **로드맵 원칙**: P1에서 엔진이 "결정론적으로 성공"한 뒤에만 서버로 올린다. 서버 실패는 엔진 실패가 아니라 **운영 실패**로 분리되어야 디버깅이 된다.

**B11 — 프리뷰 CSP의 의도 명시**

```
Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline' https: http://127.0.0.1:8788;
  style-src 'unsafe-inline' https:; img-src * data: blob:; font-src https: data:;
  connect-src https:; frame-ancestors http://<c2a-UI-host>:<c2a-UI-port>; base-uri 'none'
```

| 지시자 | 값 | 왜 이 값인가 |
|---|---|---|
| `connect-src https:` | **허용**(`'none'` 아님) | 입력 HTML이 CDN API(`fonts`, `esm.sh`, Supabase 등)를 fetch하는 경우가 흔하다. `'none'`이면 "원래 브라우저에서 되던 것"이 프리뷰에서만 죽어 사용자를 혼란시킨다 |
| 대신 `http:`는 **막음** | `connect-src`에 `http:` 없음 | 평문 전송·내부망 SSRF 면을 줄인다(로컬 서버 API는 `http://127.0.0.1:8787`이라 **미리보기에 노출하지 않는다**) |
| `frame-ancestors http://<c2a-UI-host>:<c2a-UI-port>` | 실행 중인 c2a UI origin만 프리뷰를 iframe할 수 있게 | 프리뷰 UI는 허용하면서 다른 사이트의 클릭재킹은 차단. 실제 Host·포트는 서버 기동 설정에서 동적으로 구성 |
| 미리보기 ↔ 본 UI | **포트 분리**(8788) + `sandbox`에 `allow-same-origin` 금지 | 미리보기 스크립트가 `localStorage`·본 API에 접근하지 못함(Artifacts와 같은 조건) |

> 정리: "외부 CDN 로드 허용"을 **의도한 것**으로 확정하고, `connect-src`는 `https:`만 연다. 프리뷰의 `frame-ancestors`는 실행 중인 c2a UI origin 하나만 허용한다. 이 결정을 바꾸면 설치 카드가 아니라 **프리뷰 배지**에 그 사실을 적는다.

---

## 13. 결정 사항 (2026-12-12 확정)

> **✅ 확정 6건**: ① 로컬 CLI(P0→P1) 우선 · ② 경로 C 완성 → 경로 D 스파이크 · ③ 앱별 HKDF 파생키(+인증서 영속, §3.6 정정) · ④ **적응형 2장 + 레거시 5장 병행**(B1 A안, `minSdk 24` 유지) · ⑤ **React 런타임 UMD 자동 주입**(B9 A안, `--strict` 계열은 오류) · ⑥ JSX 사전 트랜스파일. 세부 실행은 `notes/canvas-to-apk-execution-plan.md`(정본).

### ① 실행 형태: 로컬 CLI 먼저 vs 웹 UI 먼저
- **권장: 로컬 CLI(P0→P1) 먼저.** 이유: ① 폰에서 실제 설치·실행을 눈으로 봐야 "앱 티"가 잡힌다 ② 서버는 OOM·타임아웃·악성 HTML·서명키 관리가 한꺼번에 붙는다 ③ 엔진이 CLI로 고정되면 웹은 껍데기만 얹으면 된다.
- 반대안: 웹 먼저 → 데모는 빠르지만 디버깅이 지옥.

### ② 리패커 엔진: apksigner(안정) vs 무JVM 네이티브 서명(속도)
- **권장: C(apksigner)로 시작 → D를 P1에서 1회 스파이크.** C는 검증된 도구라 완성이 빠르고, D는 1초를 0.1초로 줄인다(제품 차별점이 "몇 초"라면 D가 필요).
- 트레이드오프: D는 의존 라이브러리(REapk)가 2026-06 공개·★17로 젊다 → **자체 서명기 경량 구현**도 선택지.

### ③ 서명 키: 앱별 결정적 파생 vs 단일 배포 키
- **권장: 앱별 결정적 파생(HKDF).** 업데이트 가능 + 유출 반경 1앱 + DB 불필요.
- 단, 마스터 시크릿 관리 규칙(백업/회전)을 정해야 한다. **회전하면 기존 앱 업데이트가 끊긴다** → 회전 정책은 "앱별 키를 영구 보존"이 답.

### ④ 아이콘: 레거시 PNG vs 적응형 2장 → **둘 다**(B1 A안 확정)
- **확정: 적응형 10장 + 레거시 5장 = 15장 교체.** 이유: `minSdk 24`를 유지하는 한 한쪽만 쓰면 다른 쪽 기기에서 기본 아이콘이 뜬다(§9.2). `minSdk`를 올리는 B/C안은 구기기 포기 또는 SAF 경로의 절반만 제거라 이득이 작다(ADR-010).
- 리스크: 런처별 마스킹 차이 → 폰 2~3종 + API 24/25 에뮬레이터에서 확인.

### ⑤ React 런타임: 자동 주입 vs 빌드 중단 → **자동 주입**(B9 A안 확정)
- **확정: `react.global` + React 스크립트 부재 → UMD React 18.3.1 + ReactDOM 주입**(`offline.needed=true` 기록). `--strict`/`--strict-runtime`에서는 `E0205`로 중단.
- 이유: B안(무조건 중단)은 **핵심 입력군(Canvas React 산출물)을 거절**한다. A안은 "거짓 성공 금지"를 **기록으로** 지킨다(리포트에 `mode:"inject"`·`offline.needed=true`).
- 한계: React 19는 UMD를 안 내므로 18.3.1 고정(§4.3) — 19 전용 API는 경고 후 실패할 수 있다. import map은 **기존 맵에 병합**하고 두 번째 맵을 만들지 않는다.

> **보류(결정 불필요, 설계에 여지만 남김)**: AI 리팩터링(L2) 기본값, CDN 오프라인 번들 범위, iOS.

---

## 14. 리스크 등록부

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| Canvas 앱이 Gemini 전용 API에 의존 → APK에서 빈 화면 | 중 | 높음 | 패처가 감지해 **경고**, L2에서 제거 옵션 |
| 미리 로드 라이브러리 가정(React 등)으로 빈 화면 | **높음** | 높음 | **B9 A안: `react.global` 감지 시 UMD 18.3.1 자동 주입** + `offline.needed=true` 기록. `--strict-runtime`은 `E0205`로 중단. bare import는 import map(기존 맵에 병합) + `BARE_IMPORT_UNMAPPED` 경고 |
| 구기기(API 24~25)에서 기본 아이콘 | 중 | 중 | **B1 A안: 레거시 PNG 5장 함께 교체**, Gate를 API 24/25 에뮬레이터로 고정 |
| AXML 부분 문자열 치환으로 클래스명까지 번짐 | 중 | **치명(조용함)** | 문자열 풀 엔트리 오프셋만 교체 + "다른 엔트리 불변" 테스트(§8.3.1) |
| WebView 구버전에서 safe-area 0 | 중 | 중 | `safe=pad`(네이티브 패딩) 기본값 |
| 어댑티브 아이콘/런처 마스킹 차이 | 중 | 낮음 | (a) 폴백 |
| `resources.arsc` 압축/정렬 실수 | 낮음 | **치명** | 템플릿 STORED 고정 + `zipalign` + 설치 테스트 |
| 서명 후 수정 | 낮음 | 치명 | 파이프라인 순서 고정 |
| 오프라인에서 CDN 미로드 | **높음** | 중 | "인터넷 필요" 배지 + V2 번들 |
| 사용자가 PC 레이아웃을 그대로 기대 | 중 | 중 | 미리보기에서 **폰 프레임**으로 먼저 보여주기 |

---

## 15. 출처 (버전·스펙 명시, 2026-12-12 확인)

| ID | 내용 | URL / 버전 |
|---|---|---|
| S1 | Apktool v3.0.0 변경표(v3.0.3, 2026-07-20 / v2.12.1, 2025-09) | https://apktool.org/blog/tags/release/page/2/ · https://github.com/iBotPeaches/Apktool/releases |
| S2 | apktool 패키지명 vs `resources.arsc` 패키지명 (maintainer 답변) | https://github.com/iBotPeaches/Apktool/pull/3874 |
| S3 | `resources.arsc` 압축 문제 / `doNotCompress` | https://github.com/iBotPeaches/Apktool/issues/2421 |
| S4 | Apktool `--no-src` 사용법 | https://hackviser.com/tactics/tools/apktool |
| S5 | REapk — 무JVM APK 툴킷(zipalign·v2/v3 서명), MIT, 2026-06 | https://github.com/JRBusiness/reapk |
| S6 | APKProxyHelper — zip surgery, "Why not apktool" | https://github.com/jayluxferro/APKProxyHelper |
| S7 | flipphoneguy/apk-editor — 매니페스트만 패치 + 고정키 재서명 | https://github.com/flipphoneguy/apk-editor |
| S8 | `WebViewAssetLoader` API/소스(기본 도메인, PathHandler, MIME 추정) | https://developer.android.com/reference/androidx/webkit/WebViewAssetLoader · https://android.googlesource.com/platform/frameworks/support/+/refs/heads/androidx-main/webkit |
| S9 | "Understand window insets in WebView" (2026-12-04 갱신: M136/M139/M144) | https://developer.android.com/develop/ui/views/layout/webapps/understand-window-insets |
| S10 | Chromium 이슈 40699457 (safe-area 0px, 상태: No update yet) | https://issues.chromium.org/issues/40699457 |
| S11 | Capacitor 이슈 #8416 (M136/M139/M140/M144 타임라인 정리) | https://github.com/ionic-team/capacitor/issues/8416 |
| S12 | Capawesome — edge-to-edge/safe-area 가이드, SDK 36 필수(2026-08-31), `var(--safe,env(...))` 패턴 | https://capawesome.io/blog/capacitor-edge-to-edge-and-safe-areas-guide/ |
| S13 | Android 15 edge-to-edge 강제 + `windowOptOutEdgeToEdgeEnforcement` (Android 16에서 무시) | https://developer.android.com/codelabs/edge-to-edge · https://medium.com/androiddevelopers/insets-handling-tips-for-android-15s-edge-to-edge-enforcement-872774e8839b |
| S14 | Android 11 동작 변경 — arsc 무압축/4바이트 정렬, v2 서명 필수 | https://developer.android.com/about/versions/11/behavior-changes-11 |
| S15 | apksigner — zipalign 후 서명, 이후 수정 금지 | https://developer.android.com/studio/command-line/apksigner |
| S16 | 최소 targetSdk 매트릭스(Android 15/16/17 = 24) | https://bayton.org/android/android-minimum-targetsdk-matrix/ |
| S17 | Android 15가 targetSdk<24 설치 차단 | https://bayton.org/android/advisories/android-15-app-install/ |
| S18 | WebViewAssetLoader Range 미지원 → 미디어 시킹 불가 | https://issuetracker.google.com/issues/283693355 · https://github.com/apache/cordova-android/issues/1494 |
| S19 | `blob:` 다운로드 브리지 + MediaStore / Web Share 미노출 | https://github.com/learningequality/kolibri-installer-android/commit/bd0a4930509cd7c7e9a809865440d37a0aaaf299 · https://github.com/MetaMask/metamask-mobile/pull/33001 |
| S20 | androidx.webkit 릴리스 노트(1.18.0 = 2026-10-21, 12-02 AssetLoader NPE 수정, AlgorithmicDarkening) | https://developer.android.com/jetpack/androidx/releases/webkit · https://mvnrepository.com/artifact/androidx.webkit/webkit |
| S21 | SplashScreen API / `core-splashscreen:1.2.0` | https://developer.android.com/develop/ui/views/launch/splash-screen |
| S22 | Tailwind Play CDN = development only, `@tailwindcss/browser@4` | https://tailwindcss.com/docs/installation/play-cdn · https://github.com/tailwindlabs/tailwindcss/pull/15558 |
| S23 | Gemini Canvas 도움말(Code 뷰, Share&export는 Docs/Slides/PDF/Colab) | https://support.google.com/gemini/answer/16047321 |
| S24 | Canvas 앱은 다운로드 버튼 없음 / Gemini 전용 기능은 밖에서 미동작 / 공유 링크 제약 | https://www.hostus.io/guides/share-gemini-canvas · https://birta.dev/deploy/gemini · https://convika.com/guides/gemini-canvas-download-export/ |
| S25 | Claude Artifacts 샌드박스(스토리지 차단, cdnjs 허용, 사전 로드 라이브러리) | https://aitoolsguidebook.com/en/articles/claude-artifact-renders-blank/ · https://fast.io/resources/claude-artifacts-guide/ · https://bloom.security/blog/claude-artifacts |
| S26 | Canvas 코드 형태(커뮤니티 캡처 지침: Tailwind/lucide/shadcn/recharts 전제) | https://github.com/Tolga1452/ai-prompts/blob/main/Gemini/Canvas.txt |
| S27 | esm.sh import map | https://esm.sh/ |
| S28 | 경쟁: Web2Apk / APK Maker / WebViewGold / PWABuilder·Bubblewrap | https://www.websitetoapk.dev/ · https://www.apkmaker.dev/compare/webview-app-vs-twa/ · https://www.webviewgold.com/vibe-coding/pwabuilder-vs-webviewgold/ · https://newly.app/website-to-apk |
| S29 | 오픈소스 셸 템플릿 선례 | https://github.com/s17labs/webshell · https://github.com/fazle-rabbi-dev/Web-View-Apk-Template |
| S30 | AXML 속성 resource-id 오름차순 정렬 함정(조용히 무시됨) | https://github.com/SPERIXLABS/frida-apk-patcher/blob/main/apk_builder.py |
| S31 | Tailwind v4 브라우저 빌드 = WASM, Artifacts 환경 제약 분석 | https://zenn.dev/gentamura/articles/8ff8b077bc29d1 |
| S32 | Samsung 공식 설치 출처 허용 경로(2026-09-22 갱신; 이미지 자체에 One UI 버전 없음) | https://www.samsung.com/ae/support/mobile-devices/how-to-enable-permission-to-install-apps-from-unknown-source-on-my-samsung-phone/ |
| S33 | Android 8 앱별 unknown-source 권한 및 런타임 권한 사용자 요청 | https://developer.android.com/about/versions/oreo/android-8.0-changes · https://developer.android.com/training/permissions/requesting |
| S34 | Samsung US 설치 안내와 설정 검색 | https://www.samsung.com/us/support/troubleshoot/TSG10001913/ |
| S35 | Android 14 설치 출처 화면 캡처(TechBone, 2026-08-11 갱신; One UI 화면 아님) | https://www.techbone.net/android/permission-to-install-unknown-apps |

---

## 부록 A. `c2a` CLI 스펙 (P1)

> **정본은 계획서 §2.1**이다(두 문서가 다른 표면을 갖지 않게). 아래는 같은 내용의 요약 + 이 문서에서만 필요한 주석.

```
c2a doctor  [--fonts] [--json]              환경 점검(종료 코드 2). --fonts = 이모지/한글 폰트 상세
c2a inspect <input.html> [--encoding <enc>] [--json]   분석+패치 리포트만(APK 없음)
c2a build   <input.html> [options]          APK 생성
c2a verify  <app.apk> [-v] [--json]         서명·매니페스트·정렬 검증
c2a serve   [--port 8787] [--host 127.0.0.1] [--token <str>] [--open]     P2
c2a state   [--forget <pkg>] [--list] [--rotate-key <pkg>]                 상태 조회/초기화/키 전환
c2a version
```

`build` 옵션(최소 세트 + 확정 2건 반영):

| 옵션 | 값 | 기본 | 비고 |
|---|---|---|---|
| `--name` | 문자열 | 필수 | label(1~40자) |
| `--slug` / `--package` | 문자열 / 18자 | 자동 | M7 규칙 아래 |
| `--fresh-package` / `--package-salt <4hex>` | flag / 4hex | off / — | **argparse 형태 확정**: 값을 받는 옵션은 `--package-salt` 하나다(`--fresh-package`는 flag). M7 규칙 아래 |
| `--encoding` | `utf-8` 등 | 자동 감지 | `E0102`의 다음 행동(M6) |
| `--icon` / `--emoji` / `--glyph` | 경로 / 1~2 grapheme / 1~2자 | — | 3소스 |
| `--icon-fit` | `fullbleed\|safe\|contain` | 소스별(M9) | `--icon-preview <png>`로 3마스크 미리보기 |
| `--bg` / `--fg` | `#RRGGBB` | 테마색 / 자동 대비 | |
| `--orientation` | `portrait\|auto\|landscape` | `auto` | |
| `--safe` | `pad\|immersive` | `pad` | |
| `--zoom` | `lock\|free` | `free` | B4 |
| `--dark` | `auto\|off` | `auto` | `force`는 V1.5(경고 후 auto) |
| `--selectable` / `--select-scope` | `auto\|all\|none` / CSS 반복 | `auto` / — | |
| `--jsx` / `--transpiler` / `--strict-jsx` | `auto\|off\|runtime` / `esbuild\|none` / flag | `auto` / `esbuild` / off | |
| `--react` / `--react-version` / `--strict-runtime` | `auto\|inject\|off\|esm` / **18.x** / flag | `auto` / `18.3.1` / off | **B9 A안**. `19`는 UMD 404 → `E0207`(R4) |
| `--strict-imports` / `--strict` | flag / flag | off | 경고→오류 승격(§6.5) |
| `--allow-multifile` | flag | off | `MULTI_FILE` error→warn |
| `--no-backup` | flag | off | `allowBackup=false` 값 패치(L) |
| `--version-name` / `--version-code` | 문자열 / int | `1.0` / state+1 | 감소 금지(`E0505`) |
| `--engine` | `c\|d1\|d2\|d3` | `c` | P1-6 판정 후 변경 가능 |
| `--refactor` | `none` | `none` | L2는 V1.5 |
| `--out` / `--dry-run` / `--keep-work` / `--json` / `--yes` | 경로 / flag / flag / flag / flag | `./out` / off / off / off / off | 작업 디렉터리는 `C2A_HOME/work/<buildId>`. `--yes` = 대화형 확인 생략(M6) |

**M7 — `slug(name)` 정규화·`--fresh-package` 유도 규칙(결정적이어야 함)**

```
slug(name):
  1) Unicode NFKC 정규화 → 앞뒤 공백 제거
  2) 한글·영문·숫자만 남기고 나머지(공백·문장부호·이모지) 제거
     · 한글은 그대로 두되 아래 해시 입력에는 **정규화된 원문**을 쓴다
  3) 소문자화(영문만), 40자 상한
  4) 비었으면 "app"
패키지:  sha256("c2a-pkg-v1|" + slug) → base32 소문자 → 앞 10자
         첫 글자가 숫자면 'k'로 치환 → "app.c2a." + 10자 = 18자
```

- 같은 이름은 같은 패키지(업데이트), **공백/대소문자 차이만 다른 이름도 같은 앱**으로 본다(정규화가 같으면 같다).
- `--fresh-package`: `sha256("c2a-pkg-v2|" + slug + "|" + salt)[:10]`. salt의 출처는 **① `--package-salt <4hex>` ② 없으면 `os.urandom(2).hex()`** 이고, **실제로 쓴 4hex를 콘솔·리포트에 출력**한다(재빌드를 재현하려면 이 값을 다시 넘긴다). 무작위로 매번 새 패키지가 되면 업데이트가 끊긴다. **`--fresh-package`는 값을 받지 않는 flag**이고, 값을 받는 옵션은 `--package-salt` 하나뿐이다(argparse에서 `nargs="?"`로 섞으면 위치 인자 `input.html`을 삼킨다).
- **덮어쓰기 경고**: `state/<pkg>.json`에 같은 패키지의 `name`이 **다른 이름**으로 있는데 `--fresh-package`가 없으면, "기존 앱 `{oldName}`을 업데이트합니다"를 **1회 출력하고 계속**한다(중단 아님). `--strict`면 확인 프롬프트(대화형) 또는 `--yes` 요구(비대화형).

**상태 파일** — 경로는 **`C2A_HOME` > `~/.c2a`** 하나로 통일(B6: 저장소 내부 `.c2a/` 표기는 폐기)
```
$C2A_HOME/master.key             # 32B, 0600 (Windows: icacls ACL 또는 DPAPI — `icacls <f> /inheritance:r /grant:r "%USERNAME%:(R,W)"`)
$C2A_HOME/state/_meta.json        # 전역 메타(schemaVersion, createdAt)만
$C2A_HOME/state/<pkg>.json        # ★ 패키지별 상태 파일(B12) — {"versionCode": 7, "certSha256": "..", "name": "..", "lastBuild": ".."}
$C2A_HOME/state/<pkg>.json.bak    # 원자적 교체 전 백업
$C2A_HOME/keys/<pkg>.p12          # 0600, 패키지별 인증서+키 영속(§3.6 정정) — 비밀번호/alias는 P1-5 단일 출처
$C2A_HOME/locks/<pkg>.lock        # P2 병렬 워커용 패키지 단위 잠금(B12)
$C2A_HOME/cache/icons/<sha>/    # 생성 아이콘 캐시(15장)
$C2A_HOME/work/<buildId>/       # --keep-work일 때만
$C2A_HOME/web/jobs/<id>/        # P2 작업 디렉터리(TTL 60분)
```

## 부록 B. 패처 의사코드

```python
def patch(html: str, opts) -> tuple[str, dict]:
    report = {"patches": [], "warnings": [], "offline": {"needed": False, "hosts": []}}

    html, n = upsert_viewport(html, "width=device-width, initial-scale=1" + (", viewport-fit=cover" if opts.safe == "immersive" else ""))
    report["patches"].append(f"viewport ({n})")

    block = render_patch_block(opts)              # §6.2 (id로 멱등 교체)
    html = insert_before_head_end(html, block)
    report["patches"].append("c2a block injected")

    # M8: 외부/상대 참조 탐지는 .js/.css 만 보면 사각지대가 생긴다.
    #   수집 대상 = src, href, srcset(각 후보), <style>/style 속성의 url(), fetch('...'),
    #            new Worker('...'), import('...'), <link rel=preload>, <object data>, <source src>
    #   상대 경로 판정 = scheme도 //도 data:도 #도 아닌 것 전부(확장자 무관)
    for src, kind in find_refs(html):
        if is_relative(src):            report["warnings"].append(warn("MULTI_FILE", f"{kind}:{src}"))
        elif src.startswith("http://"): report["warnings"].append(warn("CLEARTEXT_CDN", src))
        else:                           report["offline"]["hosts"].append(host_of(src))
    if report["offline"]["hosts"]:
        report["offline"]["needed"] = True

    if re.search(r"\bwindow\.gemini\b|generativelanguage\.googleapis", html):
        report["warnings"].append(warn("CANVAS_ONLY_API", "Canvas 밖에서 동작하지 않는 호출 감지"))

    # 1) JSX 먼저 — 트랜스파일이 import 문을 만들 수 있으므로 import map보다 앞
    jsx = detect_jsx(html)                        # type=text/babel, Babel CDN, 휴리스틱
    if jsx.found:
        if opts.jsx == "auto" and shutil.which("esbuild"):
            html, n = transpile_jsx(html, jsx)    # esbuild --loader=jsx --jsx=transform
            report["transform"]["jsx"] = {"tool": "esbuild", "blocks": n, "mode": "pre"}
            html = drop_babel_runtime(html)       # Babel CDN(2.9MB)+eval 제거
        else:
            report["warnings"].append(warn("JSX_RUNTIME_REQUIRED",
                "사전 트랜스파일 미적용 — Babel 런타임 필요(오프라인 불가)", "warn"))
            html = ensure_babel_runtime(html)     # cdnjs Babel 주입/유지

    # 1-b) B9 A안: React 전역만 있고 React 스크립트가 없으면 UMD 주입
    #      R4: 위치는 (1) 첫 <meta charset> 직후 (2) 첫 <script> 앞 (3) <head> 시작 — head 끝이 아니다.
    #          제거는 id="c2a-react"와 id="c2a-react-dom" **둘 다**. 버전은 18.x만(E0207).
    if analysis.react.global and not has_react_script(html):
        if opts.react in ("auto", "inject"):
            html = inject_react_umd(html, version=opts.react_version)   # 18.3.1 기본, 18.x만
            report["transform"]["react"] = {"mode": "inject", "version": opts.react_version}
            report["offline"]["needed"] = True
            report["warnings"].append(warn("REACT_RUNTIME_INJECTED", "UMD React 주입", "info"))
        elif opts.strict_runtime:
            raise C2AError("E0205", "React 전역을 쓰는데 React 스크립트가 없습니다", "--react inject")
        else:                                  # --react off
            report["warnings"].append(warn("NEEDS_RUNTIME", "React 런타임 없음 — 흰 화면 위험"))

    # 2) bare import: 기존 import map이 있으면 **병합**하고, 없으면 하나만 새로 넣는다(모듈 스크립트보다 앞)
    if needs_importmap(html):
        html, how = upsert_importmap(html, mode="esm.sh", only_if_absent=False)  # merge|created|skipped_invalid
        report["transform"]["importmap"] = {"mode": how, "sources": ["esm.sh"]}
        if how == "merge": report["offline"]["needed"] = True

    report["theme"] = extract_theme(html)         # meta[name=theme-color] → 없으면 body 배경색
    # M8: max-width:1200px 같은 **상한**은 넘침 원인이 아니다 → 오탐 많음.
    #     고정폭으로 보는 것은 ① width/min-width px ② Tailwind w-[Npx]/min-w-[Npx] ③ .container max-width≥1024 **뿐**.
    #     max-width는 "넓은 컨테이너 정보(info)"로만 기록하고 WIDE_LAYOUT 경고에서 뺀다.
    report["width_violations"] = find_wide_elements(html)   # 고정폭 원인 top5
    return html, report
```

## 부록 C. 벤치마크 재현

- 스크립트: `handoffs/📐-canvas-apk-통합-설계-문서-조사-작성/bench_repack.py`
- 환경: 이 문서 작성 샌드박스, **4 vCPU / Python 3.12.16**, 2026-12-12.
- 결과: AXML 풀 재작성 **0.38ms(UTF-8, 676문자열)** / ZIP 재작성 **25.3ms(1.47MB·64엔트리)** / DEFLATE 1.39MB → lv1 2.9ms·lv6 6.0ms·lv9 13.3ms.
- **JVM 구간(apksigner)은 이 환경에 `java`가 없어 측정하지 못했다** → P1에서 `time apksigner sign`으로 실측할 것. `⚑`

---

## 부록 D. 2026-12-12 검토 반영 대장 (B1~B12 · M1~M12 · L)

> 검토 상세본의 항목이 **이 문서 어디에 반영됐는지**의 색인이다. 항목이 문서에 없으면 누락이므로 이 표로 검사한다. (실행 계획서 쪽 색인은 계획서 부록 F.)

| 항목 | 결정/수정 내용 | 반영 위치 |
|---|---|---|
| B1 | `minSdk 24` 유지 + 레거시 `ic_launcher.png` 5장 추가, 교체 15장, `iconLegacy` 계약, P1-3 합성 | §3.3, §5.1 불변식4, §8.2, §9.1, **§9.2**, §11 P0, §13④ |
| B2 | AGP·의존성 고정 + `libs.versions.toml`, wrapper 최초 생성 3경로. AGP 9.5 내장 Kotlin 기준으로 KGP 적용·버전 카탈로그 항목 제거 | **§7.0** |
| B3 | `openCustomTab`(의존성+스펙, `ACTION_VIEW` 폴백), `Downloads.saf()`(API 24~28), 파일 선택기 launcher 등록 위치, `onPageFinished`는 `WebViewClient` 메서드 | §7.3, **§7.3.1**, **§7.3.2**, §7.4 |
| B4 | `c2a_config.json`의 `zoom`/`dark`로 WebView 설정 분기 + P0 Gate | **§7.2**, §11 P0 |
| B5 | P0 Gate 문구를 "활동 클래스 해석(부분)"으로 낮추고 최종 판정은 G1-4, `namespace` vs `applicationId` 분리 | §7.1, §11 P0 |
| B6 | `pyproject.toml` 패키징, `template.apk`·`fonts/` 탐색, `C2A_HOME` 통일, `make template` 폐기 | §8.1, §10, **부록 A** |
| B7 | AXML: 부분 문자열 치환 금지(엔트리 오프셋), 풀 공유/참조 카운트, `SORTED_FLAG`, UTF-8 이중 길이, `rawValue=NO_INDEX` | **§8.3.1** |
| B8 | arsc 규칙 충돌 해소("재생성 금지, 4바이트 패치본은 STORED+정렬 교체"), 정렬 패딩 우선 | §5.1 불변식1, **§8.5** |
| B9 | React UMD 자동 주입(A안) + `--strict` 오류, 기존 import map 병합, bare import 매핑/경고 | **§4.3 하위절**, §6.5, §13⑤, 부록 A, 부록 B |
| B10 | `--max-sdk-version` 제거, p12 비밀번호/alias는 P1-5 단일 출처, Windows `icacls`/DPAPI | §3.6, **§10** |
| B11 | localhost에서도 `Host`/`Origin` 검증 + 토큰, 프리뷰 CSP `connect-src` 의도 명시 | **§12** |
| B12 | 패키지 단위 잠금(`locks/<pkg>.lock`)으로 versionCode/p12 경합 방지 | **§12**, 부록 A |
| M1 | `@JavascriptInterface`의 실제 경계(서브프레임·CDN도 경계 안), `WebMessageListener` 교체 옵션 | **§7.4** |
| M2 | `transferId`, 100MB 상한, 60초 미완료 정리, `abortSave` | §6.2, **§7.7** |
| M3 | `acceptTypes`·`isMultiple`·`capture`·취소 시 `onReceiveValue(null)` | **§7.4** |
| M4 | immersive CSS 변수 `onPageFinished` 재주입, IME 인셋, `safe=pad` 이중 축소 판정 규칙 | §7.3, **§7.5** |
| M5 | 픽스처·`env_check.py`를 P0-1/P0-2 **선행**으로 이동 | §11 P0 선행 (계획서 §P0-0) |
| M6 | CLI 누락 옵션, `report.build.engine`, 경고/에러·종료 코드 일치 | §6.4, §6.5, **부록 A** |
| M7 | `slug(name)` 정규화, `--fresh-package` 4hex 유도·출력, 덮어쓰기 경고 | **부록 A** |
| M8 | 상대 참조 탐지 확장(이미지/`srcset`/CSS `url()`/`fetch`), `max-width` 오탐 제거 | 부록 B, §6.5 |
| M9 | 업로드 PNG `fullbleed` vs 글리프 `safe`(66.7%) 분리, `--icon-fit` | §9.1, **§9.2** |
| M10 | esbuild Windows 패키지 `@esbuild/win32-x64` | §4.3 |
| M11 | `/res/` `PathHandler` 제거 | §5.2, **§7.3** |
| M12 | 설치 안내 카드가 최종 APK `aapt2 dump badging` 권한 배열과 `allowBackup`을 표시하고, Android 9 이하 원격 다운로드 런타임 권한 및 SAF/MediaStore·공유/클립보드 동작을 설명. Build Tools 36.0.0의 READ badging 차이와 미검증 최신 One UI 화면을 숨기지 않음 | **§12 P2-3 설치 안내 계약** |
| L | 경고 코드 대장, `allowBackup`/데이터 추출 규칙, 일정 정합, `enableResourceOptimizations` deprecated 경고 및 Gate 7 미측정 기록, 버전 `+` 금지 | §6.5, §7.1, §7.0, §11 P0 |
| **R1** | 픽스처 `06`은 **P1 전용**(P0에서 흰 화면/`ReferenceError`가 정상). P0 Gate는 **01~05**만, 빌드·스냅샷은 6종 | **§11 P0**(선행·산출·목록6), 부록 |
| **R2** | SAF에서 임시 파일을 **콜백 안에서만** 삭제(소유권 이전), `pendingSaf` **1건 제한**, **`Intent(ACTION_CREATE_DOCUMENT)` 직접 생성**으로 확정 | **§7.3.2**, **§7.7** |
| **R3** | 백업 규칙을 `domain="root" path="app_webview/"`로 정정(전문은 계획서 P0-1), `--no-backup`은 **`android:allowBackup` 값 패치 + 속성 존재 Gate** | **§7.1**, **§8.3**, §10 |
| **R4** | React 주입 멱등성(`c2a-react` + **`c2a-react-dom`** 둘 다 제거), 위치를 **charset 직후/첫 `<script>` 앞**, `--react-version` **18.x만**(`E0207`) | **§4.3 하위절**, 부록 A, 부록 B |
| **R5** | `icacls ... /grant:r "%USERNAME%:(R,W)"` 한 줄로 수정(분리 시 쓰기 전용이 됨) | **§10 B10-3** |
| **R6** | Host 허용 목록을 **바인딩에서 동적 생성**, SSE·다운로드는 **HttpOnly 쿠키**로 인증(`?t=`는 `GET /`만), `E0006~0008` 대장 등록 | **§12**, §11 P2 |
| 소소 | `transferId` 정규식, abort 플래그 선행, `publish`/`saf` 예외 토스트, `report` 권한 배열, `--package-salt` 단일 형태, 분석기 함정2 정정 | §7.4, §7.7, 부록 A, 계획서 |
