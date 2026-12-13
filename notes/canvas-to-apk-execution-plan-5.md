# `c2a` — Canvas → APK 변환기 P0~P2 세부 실행 계획서

> **한 줄**: `notes/canvas-to-apk-design-v2.md`(이하 **설계 v2**)를 "바로 손이 움직이는 작업 단위"까지 자른 문서. §13 확정 4건 + 대화 보완 3건 + 집필 중 발견한 **정정 2건**을 전부 반영했다.
>
> **작성**: 2026-12-12 (KST) · **정합성 기준**: `canvas-to-apk-design-v2.md`(정정 13건 패치 반영 후 판본, 부록 D에 이력)
> **개정 4차(2026-12-12)**: G0-0 콘솔 판정을 알려진 라이브러리 경고 허용으로 정정하고 근거에 따라 닫았다. AGP 9.5 내장 Kotlin 실측에 맞춰 KGP 적용·버전 카탈로그를 제거했으며, 재시도는 SDK 위치 오류로 G0-1에서 중단됐다. 부록 E #10·#11에 실제 경고와 미완료 범위를 기록했다.
> **개정 5차(2026-12-12)**: P0-4 구현 검토에서 카메라 캡처 임시 파일을 URI 전달 직후 삭제하면 WebView의 실제 읽기 완료를 알 수 없어 실패할 수 있음을 확인했다. 소유자 승인에 따라 P0-4/설계 §7.3.3을 최대 24시간 lease, FileProvider 읽기 시 갱신, 만료 회수 규칙으로 맞췄다. Gate G0-4에는 해당 실기 확인을 추가했으며 기기 부재로 미실행이다.
> **개정 6차(2026-12-13)**: P2-3 안내 카드·설치 문서를 현재 산출 APK와 대조했다. report 권한은 최종 APK의 `aapt2 dump badging` 출력 그대로 기록하고, Android 9 이하 원격 다운로드의 런타임 권한 요청과 `allowBackup`을 명시한다. Build Tools 36.0.0 badging의 `READ_EXTERNAL_STORAGE`와 xmltree/`dump permissions` 간 차이를 숨기지 않는다. 최신 One UI 버전이 확인되는 실화면 자료는 미확보이므로 G2-3 스크린샷 항목은 OPEN이다.
> **읽는 순서**: §0 계약 → §1 뼈대 → P0(§3) → P1(§4) → P2(§5) → 마지막 §9 환경 체크리스트
> **표기**: `[확인]` 설계 v2에서 근거와 함께 검증된 사실 / `[추정]` 근거는 있으나 미측정 / `⚑` 실기(폰) 검증 필수 / **Gate** = 통과 못 하면 다음 스텝으로 넘어가지 않는다.
> **원칙**: 이 문서의 어떤 스텝도 "코드 작성 완료"를 완료로 치지 않는다. 완료는 항상 **명령 출력 또는 폰 화면**이다.

---

## 0. 계약 (먼저 합의할 것)

### 0.1 확정 사항 10건 — 무엇이 정해졌고 어디에 박히는가

| # | 항목 | 확정 내용 | 근거 | 구현 위치 | 판정 게이트 |
|---|---|---|---|---|---|
| ① | 실행 형태 | **로컬 CLI(P0→P1) 우선**, 웹 UI는 그 뒤 껍데기 | 설계 §13① | P1 전체, P2는 P1-4 이후 | P1-6 Gate |
| ② | 리패커 엔진 | **경로 C**(ZIP 외과수술 + AXML 값 패치 + 정렬 + apksigner) 먼저 완성 → **경로 D**(무JVM 서명) 스파이크 | 설계 §4.1, §8.2 | P1-4(C), P1-6(D) | P1-4 Gate → P1-6 벤치 |
| ③ | 서명 키 | **앱별 HKDF 파생키**. 단, **인증서는 1회 생성 후 영속**(정정) | 설계 §3.6 + 정정 | P1-5 | 두 번 빌드 → `--print-certs` 동일 + `install -r` 성공 |
| ④ | 아이콘 | **적응형 10장 + 레거시 5장 = 15장 교체**(B1 A안). `ic_launcher.xml` 템플릿 고정 + fg/bg PNG + `mipmap-*/ic_launcher.png`(48/72/96/144/192) | 설계 §9.2, 검토 B1 | P0-1(리소스), P1-3(생성) | 런처 2종 **+ API 24/25 에뮬레이터**에서 마스킹/아이콘 확인 |
| ⑤ | JSX | **빌드 시 esbuild 사전 트랜스파일**(기본), 불가 시 Babel 런타임 폴백 + 경고 | 대화 보완 1 | P1-1(탐지), P1-2(변환) | `02-react-jsx-babel` 픽스처가 **CDN 없이** 뜸 |
| ⑥ | 파일 저장 | **`IS_PENDING=1` insert → 복사·close → `IS_PENDING=0` update**, 실패 시 delete | 대화 보완 2 | P0-4 | Downloads/c2a에 정상 파일 + 다운로드 앱에 0바이트 항목 없음 |
| ⑦ | 텍스트 선택 | **`--selectable auto\|all\|none`** + `--select-scope` | 대화 보완 3 | P1-2 | `all`에서 결과 카드 드래그 복사 |
| ⑧ | 액티비티 이름 | **절대 클래스명**(`.MainActivity` 금지) — 패키지 패치 시 `ClassNotFoundException` 방지 | **정정 1** | P0-1 | 패키지 바꾼 APK가 실행됨 |
| ⑨ | 매니페스트 값 | `versionCode`/`versionName`은 **`<manifest>` 속성**이며 AGP가 주입 → 산출물에 존재해야 패치 가능 | **정정 2** | P0-1, P1-4 | `aapt2 dump xmltree`에 두 속성 존재 |
| ⑩ | React 런타임 | **B9 A안**: `react.global=true` + React 스크립트 부재 → **UMD React 18.3.1 + ReactDOM 주입**(`offline.needed=true`). 기존 import map은 **병합**, bare import는 매핑/경고. `--strict`·`--strict-runtime`은 **`E0205`로 중단** | 검토 B9(확정) | P1-1(탐지), P1-2(주입) | 주입 픽스처가 흰 화면 아님 + `report.transform.react.mode="inject"` + `--strict-runtime`에서 APK 미생성 |

### 0.2 범위 경계 (이 문서가 하지 않는 것)

| 구분 | 항목 | 판정 |
|---|---|---|
| 포함 | P0 셸 1개 → 템플릿 APK, P1 CLI(`build`/`inspect`/`verify`/`doctor`), P2 로컬 웹 UI | 이 문서 |
| 포함 | **6종 픽스처** = P0용 5종(01~05) + **P1 전용 1종**(`06-react-global-no-runtime`, R1) + 불량 입력 4종 + 실기 검증 대장 | 이 문서 |
| 제외 (V1.5) | L2 AI 리팩터링 기본화, CDN 오프라인 인라인 번들, arsc 다국어/리소스 신규 추가, iOS | 설계 §12·§13 보류 |
| 제외 (V2) | 서버 멀티테넌시, 계정·과금, Play 출시 대응, 네이티브 권한(카메라/블루투스) | 설계 §1.1 비목표 |
| 제외 (영구) | 매 요청 Gradle 빌드, 매 요청 `apktool` | 설계 §5.1 불변식 |
| 분리됨 | **P0-0**(P0용 픽스처 5종(01~05) + P1 전용 `06`·불량 4종·`tools/env_check.py`)은 P0-1/P0-2의 **선행**(M5). 없으면 P0-2가 `fixtures/01`을 찾다 멈춘다 | 이 문서 §3 P0-0 |

### 0.3 스텝 공통 형식 (6칸)

모든 서브스텝은 같은 6칸으로 쓴다. 이 순서를 지키면 "완료 문구만 추가"하는 사고가 안 난다.

1. **목적** — 이 스텝이 끝나면 무엇이 *관찰 가능*해지는가
2. **선행** — 먼저 통과해야 하는 Gate
3. **파일** — 생성/수정 경로 (정확한 상대 경로)
4. **스펙** — 구현 계약(코드/표/상수). 애매어 금지
5. **검증** — 복붙 가능한 명령과 기대 출력
6. **Gate** — 통과 조건(체크리스트) + **함정**(이 단계에서 실제로 사람을 잡는 것)

### 0.4 의존 그래프

```
P0-0 ── P0-1 ─┬─ P0-2 ─┐
              ├─ P0-3 ─┼─ P0-5 ══▶ template/template.apk  (P1의 입력)
              └─ P0-4 ─┘

G0-5 ── P1-0 ── P1-1 ── P1-2 ─┐
                        P1-3 ─┼─ P1-4 ── P1-5 ── P1-6
                              ┘

G1-4 ── P2-1 ── P2-2 ── P2-3     (P1-5/P1-6와 병렬 가능)
```

- **P0-0(픽스처·env_check)이 맨 앞**이다(M5). P0-2가 `fixtures/01`을 쓰고 §9.8이 `env_check.py`를 부르는데 생성 스텝이 없었다.

- P0-2/P0-3/P0-4는 **서로 독립**이라 병렬 가능. 단 P0-5(베이킹)는 셋 다 끝나야 한다.
- P1-1/P1-2는 템플릿 없이도 개발 가능(순수 텍스트 변환). P1-4부터 `template.apk` 필요.
- **P1-4가 전체 일정의 크리티컬 패스**다(패키지·라벨·정렬·서명이 한꺼번에 걸린다).

---

## 1. 저장소 뼈대

### 1.1 트리

```
c2a/
├─ README.md
├─ pyproject.toml                    # [build-system]+package-dir+package-data(B6). console_scripts: c2a
├─ .gitignore
├─ shell/                            # ① Android 셸 (1회 빌드, 이후 거의 안 건드림)
│  ├─ settings.gradle.kts
│  ├─ build.gradle.kts
│  ├─ gradle.properties
│  ├─ gradle/libs.versions.toml      # ★ 고정 버전 단일 출처(B2)
│  ├─ gradlew / gradlew.bat
│  ├─ gradle/wrapper/{gradle-wrapper.jar,gradle-wrapper.properties}
│  └─ app/
│     ├─ build.gradle.kts
│     ├─ proguard-rules.pro
│     └─ src/main/
│        ├─ AndroidManifest.xml
│        ├─ assets/
│        │  ├─ index.html            # 더미(빌드마다 교체됨)
│        │  └─ c2a_config.json       # 더미 설정(빌드마다 교체됨)
│        ├─ java/app/c2a/k3f9x2m8q1/
│        │  ├─ MainActivity.kt
│        │  ├─ AssetClient.kt
│        │  ├─ MimeHandler.kt
│        │  ├─ ShellChromeClient.kt   # alert/confirm/prompt, file chooser
│        │  ├─ C2ABridge.kt           # @JavascriptInterface
│        │  ├─ Downloads.kt           # IS_PENDING 3단계 + SAF 폴백
│        │  ├─ Insets.kt              # safe=pad | immersive
│        │  ├─ Theme.kt               # 3중 테마색, 시스템바 명암
│        │  └─ PatchMeta.kt           # assets/c2a_config.json 리더
│        └─ res/
│           ├─ mipmap-anydpi-v26/ic_launcher.xml
│           ├─ mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher_foreground.png
│           ├─ mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher_background.png
│           ├─ mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher.png            # 레거시 5장(B1)
│           ├─ xml/{backup_rules.xml,data_extraction_rules.xml,file_paths.xml}   # allowBackup(L) + FileProvider(M3)
│           ├─ values/{colors.xml,themes.xml}
│           └─ values-v31/themes.xml
├─ template/
│  ├─ template.apk                   # 서명 없는 베이킹 산출물(커밋함)
│  └─ manifest.json                  # sha256·엔트리 표·contract(iconLegacy 포함)·빌드 메타(커밋함)
├─ cli/c2a/
│  ├─ __main__.py  cli.py  errors.py  state.py  report.py
│  ├─ doctor.py  analyze.py  patch.py  build.py  inspect.py  verify.py
│  ├─ patch/{__init__,html,assets,jsx,importmap,react,theme}.py
│  ├─ icon/{__init__,render,emoji_font,glyph,legacy}.py
│  ├─ apk/{__init__,axml,pool,manifest,zipops,arsc,align,sign,verify}.py
│  ├─ paths.py                       # template/fonts 탐색 단일 출처(B6)
│  ├─ templates/                     # (P1.5) wheel 배포용 template.apk 사본 — P1에서는 비어 있음
│  ├─ keys/{__init__,hkdf}.py
│  └─ web/{__init__,server,jobs,preview}.py     # P2
├─ fixtures/
│  ├─ 01-tailwind-static.html
│  ├─ 02-react-jsx-babel.html
│  ├─ 03-chartjs-canvas.html
│  ├─ 04-threejs-scene.html
│  ├─ 05-localstorage-csv.html
│  ├─ 06-react-global-no-runtime.html   # P1 전용(R1): React 전역만, 스크립트 없음 → P0의 Gate에서 제외
│  ├─ bad/{01-no-html.html,02-multifile.html,03-huge.html,04-mojibake.html}
│  └─ expected/{01..06}.analysis.json
├─ tests/
│  ├─ test_axml.py  test_zipops.py  test_patch_html.py  test_jsx.py
│  ├─ test_icon.py  test_keys.py  test_state.py  test_e2e.py
├─ tools/
│  ├─ env_check.py                   # ★ P0-0에서 먼저 생성(M5)
│  ├─ bake_template.py  verify_template.py  apk_entrytool.py
│  ├─ make_placeholder_icons.py  bench_signer.py
│  └─ set_asset.py  device_smoke.sh
└─ docs/
   ├─ device-test-log.md            # ⚑ 결과 대장
   └─ adr.md                        # 결정 기록(§부록 C)
```

> **Makefile은 없다**(B6). Windows 기본 환경에 make가 없고, 두 벌 관리만 늘어난다. 모든 명령은 `python tools/*.py` 또는 `c2a ...`다.
> `fixtures/`·`tools/env_check.py`는 **P0-0에서 먼저** 만든다(M5).

### 1.2 파일 역할 (누가 무엇을 소유하는가)

| 경로 | 책임 | 바뀌는 빈도 |
|---|---|---|
| `shell/**` | 앱이 뜨는 방식(로딩·인셋·브리지·다운로드). **리패커가 절대 건드리지 않는 영역** | P0에서 1회, 이후 드물게 |
| `template/template.apk` | 위 셸의 산출물. ZIP 엔트리 이름·정렬·매니페스트가 **계약** | 셸 바뀔 때만 재베이킹 |
| `cli/c2a/patch/**` | HTML 텍스트 변환(순수 함수, 부작용 없음) | 자주 |
| `cli/c2a/apk/**` | 바이너리 패치(ZIP·AXML·arsc·서명) | P1 집중 |
| `cli/c2a/build.py` | 위를 순서대로 호출하는 **유일한 오케스트레이터** | 자주 |
| `fixtures/**` | 회귀 방지. 픽스처가 곧 요구사항 | 추가만 |
| `.c2a/` → **`$C2A_HOME/`**(기본 `~/.c2a`) | master.key, **`state/<pkg>.json`(패키지별 상태 파일, B12)**, keys/<pkg>.p12, locks/, cache, work, web/jobs | 런타임 |

### 1.3 네이밍 규칙 (고정)

| 대상 | 규칙 | 예 | 근거 |
|---|---|---|---|
| 패키지 | `app.c2a.` + **10자** = **18자 고정**, 첫 글자 `[a-z]`, 나머지 `[a-z0-9]` | `app.c2a.k3f9x2m8q1` | 설계 §8.3 (같은 길이 치환 = 문자열 풀 재작성 회피) |
| 패키지 유도 | `slug(name)`: NFKC → 앞뒤 공백 제거 → **한글·영문·숫자만** 남김 → 영문 소문자화 → 40자 상한 → 비면 `app`; `sha256("c2a-pkg-v1\|"+slug)` → base32 소문자 앞 10자, 첫 글자가 숫자면 `k` | `습관 트래커`/`습관트래커`/`Habit Tracker` → 각각 결정적 10자 | ① 같은 이름 = **같은 앱 = 업데이트**, ② 공백·대소문자 차이는 같은 앱(M7) |
| 새 앱 분리 | **`--fresh-package`(값 없는 flag) + `--package-salt <4hex>`(선택)**: `sha256("c2a-pkg-v2\|"+slug+"\|"+salt)`. salt가 없으면 `os.urandom(2).hex()` — **실제 쓴 값을 콘솔·리포트에 출력**(argv 형태는 이것 하나뿐) | 두 번째 앱 | 재현하려면 출력된 4hex를 `--package-salt`로 다시 넘긴다. 무작위 재생성은 업데이트를 끊는다(M7) |
| 덮어쓰기 경고 | 같은 패키지의 `state.name`이 다른 이름인데 `--fresh-package`가 없으면 "기존 앱 `{old}`을 업데이트합니다"를 **1회 출력 후 계속**(`--strict`는 `--yes` 요구) | — | 조용한 덮어쓰기 금지(M7) |
| 빌드 ID | `b_<YYYYMMDD>T<HHMMSS>_<4hex>` | `b_20261212T131000_ab12` | 작업 디렉터리·로그 상관 |
| 산출물 | `out/<pkg>-v<versionCode>.apk` + `out/<pkg>-v<code>.report.json` + `out/latest.apk` | ASCII만(한글 파일명 금지) | Windows 콘솔·경로 사고 방지 |
| 앱 이름(label) | UTF-8, 1~40자, 줄바꿈 금지 | `습관 트래커` | AXML 문자열 풀 |
| 리소스 파일명 | 템플릿과 **완전 동일**해야 함(적응형 10 + **레거시 5**) | `res/mipmap-xxhdpi-v4/ic_launcher_foreground.png`, `…/ic_launcher.png` 주의 | APK 안 이름은 빌드 시 `-v4` 접미가 붙을 수 있다 → **P0-5에서 실제 이름을 채집해 `template/manifest.json`에 고정** |

> **주의(중요)**: APK 안의 리소스 경로는 aapt2가 밀도 접미(`-v4`)를 붙이는 등 소스 경로와 다를 수 있다. 리패커는 **추측하지 않고** `template/manifest.json`의 엔트리 표를 진실로 쓴다. 이 표가 없으면 P1-4는 시작할 수 없다.

### 1.4 `.gitignore`

```
# 상태·키는 $C2A_HOME(기본 ~/.c2a)에 둔다. 저장소에 .c2a/가 생기면 실수이므로 ignore는 유지
.c2a/
out/
shell/.gradle/
shell/build/
shell/app/build/
shell/local.properties
*.iml
.idea/
*.pyc
__pycache__/
.venv/
fixtures/bad/03-huge.html   # 31MB 생성물 — make_bad_fixtures.py가 만든다
notes/            # 설계·계획 문서는 vault에 있고 저장소에는 링크만
```

---

## 2. 공통 계약 (P1~P2가 공유하는 것)

### 2.1 CLI 표면 (최종형)

```
c2a doctor   [--fonts] [--json]                   환경 점검. 실패 시 exit 2. --fonts=이모지/한글 글꼴 상세
c2a inspect  <input.html> [--encoding <enc>] [--json]   분석+패치 리포트만 (APK 없음)
c2a build    <input.html> [options]              APK 생성
c2a verify   <app.apk> [-v] [--json]             서명·매니페스트·정렬 검증 (-v=상세)
c2a serve    [--port 8787] [--host 127.0.0.1] [--token <str>] [--open]     P2
c2a state    [--forget <pkg>] [--list] [--rotate-key <pkg>]   조회/초기화/키 전환(M6)
c2a version
```

`build` 옵션(설계 부록 A + 확정 3건 반영):

| 옵션 | 값 | 기본 | 비고 |
|---|---|---|---|
| `--name` | 문자열 | (필수) | label |
| `--slug` | 문자열 | 이름 정규화 | 패키지 유도 입력 |
| `--package` | 18자 | (자동) | 직접 지정 시 형식 검증 |
| `--fresh-package` | flag | off | 새 앱으로 분리(R1 정합: **값을 받지 않는다**) |
| `--package-salt` | 4hex | — | `--fresh-package`와 함께 쓸 때만 유효. 없으면 `os.urandom(2).hex()`. 실제 사용값을 콘솔·리포트에 출력 |
| `--icon` | PNG 경로 | — | 1024px 권장 |
| `--emoji` | 1~2 grapheme | 🧪 | `--icon` 없을 때 |
| `--glyph` | 1~2자 | — | 이모지 대신 글자 |
| `--bg` | `#RRGGBB` | 테마색 | 배경/아이콘 |
| `--fg` | `#RRGGBB` | 자동 대비 | 글자색 |
| `--orientation` | `portrait\|auto\|landscape` | `auto` | 매니페스트 값 패치 |
| `--safe` | `pad\|immersive` | `pad` | 셸 인셋 정책 |
| `--zoom` | `lock\|free` | `free` | viewport |
| `--dark` | `auto\|off` | `auto` | (`force`는 V1.5, 지정 시 경고 후 auto) |
| `--selectable` | `auto\|all\|none` | `auto` | 확정 ⑦ |
| `--select-scope` | CSS 셀렉터 (반복) | — | 확정 ⑦ |
| `--jsx` | `auto\|off\|runtime` | `auto` | 확정 ⑤ |
| `--transpiler` | `esbuild\|none` | `esbuild` | PATH 탐색 |
| `--strict-jsx` | flag | off | JSX 실패 시 폴백 없이 중단(`E0201`) |
| `--allow-multifile` | flag | off | 상대 파일 참조를 오류→경고로 |
| `--version-name` | 문자열 | `1.0` | 매니페스트 versionName |
| `--engine` | `c\|d1\|d2\|d3` | `c` | 서명 엔진(P1-6 판정 후 기본값 변경 가능) |
| `--refactor` | `none` | `none` | L2는 V1.5 |
| `--out` | 디렉터리 | `./out` | |
| `--version-code` | int | state+1 | 감소 금지 |
| `--dry-run` | flag | off | 패치/리포트만 |
| `--keep-work` | flag | off | `$C2A_HOME/work/<buildId>` 보존 |
| `--yes` | flag | off | 대화형 확인 생략(비대화형·CI). `--strict`의 덮어쓰기 확인, `state --forget/--rotate-key` 경고 확인에 쓰인다(M6) |
| `--json` | flag | off | NDJSON 이벤트 |
| `--encoding` | `utf-8`, `cp949` 등 | 자동 감지 | `E0102`의 다음 행동(M6) |
| `--react` | `auto\|inject\|off\|esm` | `auto` | **B9 A안**. `auto`=`inject` |
| `--react-version` | `18.x` (`^18\.\d+\.\d+$`) | `18.3.1` | **18.x만 허용**. `19` 등은 UMD 404이므로 `E0207`로 즉시 실패(설계 §4.3) |
| `--icon-fit` | `fullbleed\|safe\|contain` | 소스별(글리프 `safe`, 업로드 `fullbleed`) | M9 |
| `--icon-preview` | PNG 경로 | — | 원형·스퀘어클·스퀴클 3장 합성 |
| `--no-backup` | flag | off | `allowBackup=false` 값 패치(L) |
| `--strict` | flag | off | 모든 `warn`을 `error`로 승격(§2.8) |
| `--strict-runtime` | flag | off | `NEEDS_RUNTIME`/`REACT_19_API_ON_18` → `E0205` |
| `--strict-imports` | flag | off | `BARE_IMPORT_UNMAPPED`/`IMPORTMAP_INVALID` → `E0206` |

### 2.2 산출물 레이아웃

```
out/
├─ app.c2a.k3f9x2m8q1-v7.apk
├─ app.c2a.k3f9x2m8q1-v7.report.json
└─ latest.apk                      # 마지막 성공본 복사(편의)
$C2A_HOME/                         # C2A_HOME 환경변수 > ~/.c2a (B6: 저장소 내부 .c2a/ 표기 폐기)
├─ master.key                      # 32B, 0600 / Windows는 icacls ACL 또는 DPAPI
├─ state/_meta.json                # 전역 메타(schemaVersion, createdAt) — 앱 상태는 여기 없다
├─ state/<pkg>.json · <pkg>.json.bak  # ★ 패키지별 상태 파일(B12: lost update 제거)
├─ keys/<pkg>.p12                  # 0600, 인증서+키 영속(정정 ③)
├─ locks/<pkg>.lock                # 같은 패키지 동시 빌드 직렬화(B12)
├─ cache/icons/<sha>/              # 15장
├─ work/<buildId>/                 # --keep-work일 때만
└─ web/jobs/<id>/                  # P2, TTL 60분
```

### 2.3 `report.json` — 설계 §6.4의 **상위호환 확장**(schema 2)

```json
{
  "schema": 2,
  "build": {
    "id": "b_20261212T131000_ab12",
    "engine": "c",
    "startedAt": "2026-12-12T13:10:00+09:00",
    "durMs": { "analyze": 3, "patch": 6, "jsx": 0, "icon": 21, "axml": 1,
               "zip": 27, "align": 0, "sign": 900, "total": 958 }
  },
  "input": { "path": "in.html", "bytes": 412331, "sha256": "…", "title": "습관 트래커" },
  "analysis": {
    "jsx": { "found": true, "confidence": "high", "blocks": 2, "babelCdn": true },
    "react": { "global": true, "bareImport": false },
    "canvasOnlyApi": ["window.gemini"],
    "media": false, "fileInput": true, "serviceWorker": false
  },
  "transform": {
    "jsx": { "mode": "pre", "tool": "esbuild 0.2x", "blocks": 2, "removedBabelBytes": 0 },
    "react": { "mode": "inject", "version": "18.3.1" },
    "importmap": { "mode": "merged", "sources": ["esm.sh"] },
    "selectable": "auto",
    "viewport": "width=device-width, initial-scale=1",
    "blockHash": "sha256:…"
  },
  "patches": ["viewport upserted", "c2a-base injected", "c2a-prelude injected"],
  "offline": { "needed": true, "hosts": ["cdn.tailwindcss.com"] },
  "warnings": [
    { "code": "CLEARTEXT_CDN", "severity": "warn", "detail": "http://cdn.example/x.js" }
  ],
  "theme": { "color": "#0f172a", "scheme": "dark", "source": "meta[name=theme-color]" },
  "icon": { "source": "emoji", "glyph": "🧪", "bg": "#111827", "fg": "#ffffff" },
  "apk": {
    "file": "app.c2a.k3f9x2m8q1-v7.apk", "bytes": 1523401, "sha256": "…",
    "package": "app.c2a.k3f9x2m8q1", "versionCode": 7, "versionName": "1.0",
    "certSha256": "4227b2…", "minSdk": 24, "targetSdk": 36,
    "permissions": [
      { "name": "android.permission.INTERNET", "maxSdkVersion": null },
      { "name": "android.permission.WRITE_EXTERNAL_STORAGE", "maxSdkVersion": 28 },
      { "name": "app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION", "maxSdkVersion": null },
      { "name": "android.permission.READ_EXTERNAL_STORAGE", "maxSdkVersion": 28 }
    ],
    "permissionsSource": "aapt2 dump badging", "allowBackup": true,
    "entries": { "manifest": true, "arsc": "stored", "icons": 15, "aligned": true }
  }
}
```

- `durMs.sign`가 `null`이면 `--dry-run`. `build.engine`(`c|d1|d2|d3`)은 **필수**(G1-6이 이 필드를 검사한다, M6).
- `apk.permissions[]`는 최종 서명 APK에 대한 **`aapt2 dump badging` 출력의 `{name, maxSdkVersion}` 객체 배열**이다. Build Tools 36.0.0에서 `INTERNET`, `WRITE_EXTERNAL_STORAGE(maxSdk 28)`, `app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`, `READ_EXTERNAL_STORAGE(maxSdk 28)`가 보고된다. 마지막 READ 항목은 같은 APK의 `dump xmltree`와 `dump permissions`에는 선언이 보이지 않는 badging 출력 차이이므로 제거·추정하지 않고, UI에서 그 차이와 비(非)런타임 요청임을 설명한다. `allowBackup`은 최종 바이너리 매니페스트에서 읽어 함께 기록한다. 설치 카드(P2-3)는 빌드 후 해당 산출 APK 리포트 값을 사용한다.
- `transform.react.mode`는 `present|inject|off|esm` 중 하나, `transform.importmap.mode`는 `none|created|merged|skipped_invalid` 중 하나.
- `warnings[].severity`는 `info | warn | error`. `error`가 하나라도 있으면 **빌드 산출물을 내보내지 않는다**.

### 2.4 `assets/c2a_config.json` — 셸이 읽는 유일한 런타임 설정

설계 §7.2.1과 동일 스키마 + 아래 두 키를 추가한다(둘 다 선택, 없으면 기본값).

| 키 | 추가 이유 | 기본 |
|---|---|---|
| `selectable` | 디버그 화면에서 현재 정책 표시 | `auto` |
| `channel` | `local` / `web`(P2) 구분, 워터마크 문구 결정 | `local` |

규칙: **UTF-8(BOM 없음)**, 4KB 이하, 실패 시 셸은 기본값으로 폴백(크래시 금지). CLI는 `json.dumps(ensure_ascii=False, separators=(",",":"))`로 쓴다.

### 2.5 에러 코드 대장 (전부 구현 대상)

형식: `C2A-E<분류><2자리><2자리>` → 사람용으로는 짧게 `E0104`처럼 보여준다.

| 코드 | 이름 | 발생 지점 | 사용자 메시지 | 다음 행동(hint) |
|---|---|---|---|---|
| E0001 | TOOL_MISSING | doctor/build | `{tool} 을(를) 찾을 수 없습니다` | 설치 명령 출력 |
| E0002 | TOOL_TOO_OLD | doctor | `{tool} {ver} — 최소 {min} 필요` | 업그레이드 명령 |
| E0003 | TEMPLATE_MISSING | build | 템플릿 APK가 없습니다 | `python tools/bake_template.py` |
| E0004 | TEMPLATE_DRIFT | build | 템플릿 엔트리가 계약과 다릅니다: `{entry}` | `python tools/bake_template.py` 재베이킹 |
| E0005 | PY_DEPS_MISSING | 시작 | Pillow/cryptography 미설치 | `pip install -e .` |
| E0006 | HOST_REJECTED | serve `/api/*` | 허용되지 않은 Host 헤더 | `--host`/`--port`로 만든 동적 허용 목록만 통과(§P2-1) |
| E0007 | ORIGIN_REJECTED | serve `/api/*` | cross-origin 요청(403) | UI를 `c2a serve`가 알려준 주소로 연다 |
| E0008 | TOKEN_REQUIRED | serve `/api/*` | 세션 쿠키·Bearer 토큰 없음(401) | 콘솔에 1회 출력된 토큰으로 `/?t=<token>` 접속 |
| E0101 | INPUT_NOT_FOUND | analyze | 파일이 없습니다 | 경로 확인 |
| E0102 | INPUT_ENCODING | analyze | UTF-8로 읽을 수 없습니다(감지: `{enc}`) | `--encoding`으로 지정 |
| E0103 | INPUT_EMPTY | analyze | 입력이 비었습니다 | — |
| E0104 | INPUT_NO_HTML | analyze | `<html>`/`<body>`가 없습니다 | Canvas `Code` 뷰 전체 복사 |
| E0105 | INPUT_TOO_LARGE | analyze | 30MB 초과(`{mb}`MB) | 데이터 URI 분리 |
| E0106 | INPUT_MULTI_FILE | analyze | 상대 경로 외부 파일 참조 `{src}` | 단일 파일로 합치기 |
| E0107 | INPUT_BINARY | analyze | NUL 바이트 포함(바이너리) | HTML 재확인 |
| E0108 | INPUT_NAME_INVALID | build | 앱 이름은 1~40자, 줄바꿈 금지 | — |
| E0109 | INPUT_PACKAGE_INVALID | build | 패키지는 `app.c2a.` + 10자(`[a-z][a-z0-9]*`) | 예: `app.c2a.k3f9x2m8q1` |
| E0110 | INPUT_ICON_INVALID | build | 아이콘을 해석할 수 없습니다 | PNG/JPEG 1024px |
| E0201 | JSX_TRANSPILE_FAILED | patch | JSX 변환 실패 `{file}:{line}` | `--jsx runtime` 또는 코드 수정 |
| E0202 | JSX_TRANSPILER_MISSING | patch | esbuild 없음 → Babel 폴백 | esbuild 설치(경고로 강등) |
| E0203 | PATCH_NO_HEAD | patch | `<head>` 없음 → 합성 | (자동 복구, info) |
| E0204 | PATCH_IMPORTMAP_ORDER | patch | import map이 모듈 스크립트 뒤에 있음 | (자동 이동) |
| E0205 | REACT_RUNTIME_MISSING | patch | React 전역을 쓰는데 React 스크립트가 없음(`--strict-runtime`) | `--react inject` 또는 번들 포함 |
| E0206 | IMPORTMAP_UNRESOLVED | patch | bare import를 매핑할 수 없음(`--strict-imports`) | import map에 수동 추가 |
| E0207 | REACT_VERSION_UNSUPPORTED | build | `--react-version {v}` — UMD는 18.x만 존재(19는 404) | `--react-version 18.3.1` |
| E0301 | ICON_DECODE | icon | 이미지 디코드 실패 | 다른 파일 |
| E0302 | FONT_MISSING | icon | 글꼴 없음 `{name}` | `c2a doctor --fonts` 안내 |
| E0303 | EMOJI_RENDER | icon | 이모지 렌더 실패 | `--glyph`로 대체 |
| E0401 | AXML_PARSE | axml | 매니페스트 바이너리 XML 파싱 실패 | 템플릿 재베이킹 |
| E0402 | AXML_ATTR_NOT_FOUND | axml | `{attr}` 속성이 템플릿에 없음 | 템플릿에 속성 추가 |
| E0403 | AXML_LENGTH_MISMATCH | axml | 고정 길이 값 불일치(`{got}` != 18) | 패키지 생성 로직 |
| E0404 | ARSC_NOT_STORED | zipops | `resources.arsc`가 압축됨 | 템플릿 재베이킹 |
| E0405 | ZIP_ENTRY_MISSING | zipops | 엔트리 없음 `{name}` | 템플릿 드리프트 |
| E0406 | ZIP_WRITE | zipops | ZIP 재작성 실패 | `--keep-work` 후 확인 |
| E0407 | ALIGN_FAILED | align | `zipalign -c` 실패 | 정렬 writer 확인 |
| E0501 | KEY_CREATE | keys | 키 생성 실패 | `$C2A_HOME/keys` 권한 |
| E0502 | SIGN_FAILED | sign | apksigner 실패: `{tail}` | `--keep-work` |
| E0503 | CERT_NOT_STABLE | keys | 인증서가 재현되지 않음(재생성 감지) | §P1-5b 결정론 키 |
| E0504 | CERT_DRIFT | keys | state의 `certSha256`과 p12 불일치 | `c2a state --forget` 또는 키 복구 |
| E0505 | VERSIONCODE_NOT_INCREMENTED | build | versionCode가 이전({old}) 이하 | `--version-code` |
| E0506 | VERIFY_FAILED | verify | 서명/매니페스트 검증 실패 | `c2a verify -v` |
| E0601 | ADB_MISSING | device | adb 없음(선택 기능) | platform-tools |
| E0602 | DEVICE_UNAUTHORIZED | device | 기기 미승인 | 폰에서 USB 디버깅 허용 |
| E0603 | INSTALL_FAILED | device | 설치 실패 `{reason}` | reason→원인 표 |
| E0701 | QUEUE_FULL | web | 대기열 초과(8) | 잠시 후 |
| E0702 | JOB_TIMEOUT | web | 120초 초과 | 입력 축소 |
| E0703 | UPLOAD_TOO_LARGE | web | HTML 30MB 초과 | — |

> **`E0006`~`E0008`은 프로세스를 종료하지 않는다.** `serve`가 살아 있는 채로 HTTP 상태(403/403/401)와 같은 코드를 JSON 본문에 담아 돌려준다. `errors.py`의 접두 규칙(`E00`→exit 2)은 CLI 경로에만 적용되고, HTTP 경로는 상태 코드가 정본이다(P2-1 미들웨어).

### 2.6 로그·종료 코드

| exit | 의미 | 사용자 화면 |
|---|---|---|
| 0 | 성공 | `✔ out/app.c2a.….apk (1.5MB, v7, 0.96s)` |
| 1 | 입력/패치 오류(E01/E02) | `✖ E0104 …` + hint |
| 2 | 환경 오류(E00) | `✖ E0001 …` + 설치 명령 |
| 3 | 패키징/서명 오류(E04/E05) | `✖ E0404 …` + `--keep-work` 안내 |
| 4 | 검증 실패(E0506) | 실패 항목만 표 |

- 사람용: 한 줄에 `✖ 코드 메시지` + 다음 줄 `  → hint`. 스택트레이스는 `--verbose`에서만.
- 기계용(`--json`): NDJSON 한 줄 = `{"t":"step|warn|error|done","...":...}`. 마지막 줄에 `report` 경로.

### 2.7 "결정론"의 정확한 뜻 (게이트를 잘못 세우지 않기 위해)

| 대상 | 보장 | 근거 |
|---|---|---|
| 패키지명·라벨·versionCode·방향·아이콘 | 같은 입력+같은 state → **같은 값** | 순수 함수 + state |
| 패치된 `index.html` 바이트 | 같은 입력+같은 옵션 → **완전 동일** | `blockHash`로 게이트 |
| APK **바이트** | **다름(정상)** | v2 서명의 ECDSA 난수 + ZIP 타임스탬프 |
| 서명자 인증서 | **완전 동일해야 함** | 정정 ③, `certSha256` 게이트 |

→ 게이트는 "APK 바이트 해시 동일"이 아니라 **"엔트리 목록 + 매니페스트 값 + certSha256 동일"**로 건다.

### 2.8 경고 코드 대장 (L — 설계 §6.5가 정본)

경고는 **종료 코드 0을 유지**하고 `report.warnings[]`에만 적는다. 새 코드는 설계 §6.5 표에 먼저 추가한다. 이 문서에서 새로 쓰는 코드만 다시 적는다.

| 코드 | severity | 어디서 |
|---|---|---|
| `VERSION_UNPINNED` | warn | doctor( `+` 버전 표기 발견) |
| `NEEDS_RUNTIME` / `REACT_RUNTIME_INJECTED` / `REACT_19_API_ON_18` | warn / info / warn | P1-1·P1-2(B9) |
| `BARE_IMPORT_UNMAPPED` / `IMPORTMAP_INVALID` | warn | P1-2 |
| `JSX_RUNTIME_REQUIRED` / `JSX_TRANSPILE_PARTIAL` | warn | P1-2 |
| `WIDE_LAYOUT` / `MEDIA_NO_SEEK` / `SERVICE_WORKER` | warn/warn/warn | P1-1 |
| `ICON_UPSCALED` / `ICON_FULLBLEED_CROP_RISK` | info / info | P1-3(M9) |
| `SPLASH_COLOR_STATIC` | warn | P1-4b |
| `DUPLICATE_SAVE` | info | 앱 런타임(M2) |
| `TEMPLATE_DRIFT` | error(E0004) | P1-0/P1-4 |

| 플래그 | 승격 |
|---|---|
| `--strict` | 모든 `warn` → `error`(exit 1, APK 미생성) |
| `--strict-jsx` | `JSX_*` → `E0201` |
| `--strict-runtime` | `NEEDS_RUNTIME`, `REACT_19_API_ON_18` → `E0205` |
| `--strict-imports` | `BARE_IMPORT_UNMAPPED`, `IMPORTMAP_INVALID` → `E0206` |

---

## 3. P0 — 셸 APK 하나를 폰에서 완벽하게

**P0가 끝났다는 뜻**: 서명 없이 손으로 서명한 `template-signed.apk`가 폰에 설치되고, **P0용 픽스처 5종(01~05)** 이 전부 "앱처럼" 동작하며, 설계 §11의 `⚑` 항목이 하나도 빠짐없이 체크되어 `docs/device-test-log.md`에 기록되어 있다. **`fixtures/06`은 P1 전용이라 P0의 Gate가 아니다**(R1 — React가 없어 흰 화면이 정상이고, P1-2 주입 뒤 G1-2/G1-4에서 검증한다).
**P0 산출물**: `template/template.apk`, `template/manifest.json`, `docs/device-test-log.md`(15행 이상).
**P0-0 산출물**: `fixtures/01~05`(P0용) + `fixtures/06`(P1 전용) + `bad/01~04` + `expected/01~06.analysis.json`, `tools/env_check.py`.

> P0에서는 **CLI가 없다.** 그래서 픽스처 주입은 `tools/set_asset.py`(파일 복사) + `./gradlew :app:installDebug`로 한다. 이 반복이 P1의 `c2a build`가 자동화할 일과 **정확히 같아야** 한다(그래야 P1이 "다른 일"을 하지 않는다).

---

### P0-0 · P0용 픽스처 5종 + P1 전용 1종·불량 4종·`env_check.py` (M5 — 다른 모든 스텝의 선행)

**목적**: 이후 모든 Gate가 참조하는 **입력 데이터**와 환경 점검기를 먼저 만든다. 이게 없으면 P0-2는 `fixtures/01`을 찾다 멈추고, §9.8은 없는 스크립트를 부른다.

**선행**: 없음(JDK/SDK 설치 전에도 만들 수 있다)

**파일**
```
fixtures/01-tailwind-static.html
fixtures/02-react-jsx-babel.html
fixtures/03-chartjs-canvas.html
fixtures/04-threejs-scene.html
fixtures/05-localstorage-csv.html
fixtures/06-react-global-no-runtime.html      # ★P1 전용(R1) — P0의 Gate에 넣지 않는다
fixtures/bad/01-no-html.html
fixtures/bad/02-multifile.html
fixtures/bad/04-mojibake.html
fixtures/expected/{01..06}.analysis.json      # 손으로 쓴 기대값(초안)
tools/make_bad_fixtures.py                    # bad/03-huge.html 생성(30MB 초과, gitignore)
tools/env_check.py
```

**스펙** — 픽스처는 **예쁜 샘플이 아니라 Canvas/Artifacts 실제 산출물 모양**이어야 한다(아니면 탐지기가 거짓 통과한다).

| 픽스처 | 반드시 들어가야 하는 요소 | 검증 대상 |
|---|---|---|
| `01-tailwind-static` | `cdn.tailwindcss.com` + 정적 마크업 + `min-w-[1200px]` 사이드바 | CDN 호스트 탐지, `WIDE_LAYOUT`, safe=pad |
| `02-react-jsx-babel` | `<script type="text/babel" data-presets="react">` + 인라인 JSX + `babel.min.js` CDN + `ReactDOM.createRoot` | JSX 사전 트랜스파일, Babel 제거 |
| `03-chartjs-canvas` | Chart.js CDN + `canvas.getImageData()` + `blob:` PNG 내보내기 앵커 | 캔버스 픽셀·blob 저장 |
| `04-threejs-scene` | three.js CDN + WebGL 씬 + 회전 | WebGL, 회전 상태 |
| `05-localstorage-csv` | localStorage CRUD + CSV 생성 → `a[download]` | 영속성·업데이트 보존 |
| `06-react-global-no-runtime` | `React.createElement`/`ReactDOM.createRoot` 를 쓰는데 **React `<script src>`가 없음** | **P1 전용**(R1). P1-2 주입 후에만 "앱처럼"이 된다 → P0에서 열면 `ReferenceError`/흰 화면이 **정상**. 검증은 G1-2/G1-4 + `--strict-runtime` `E0205` |
| `bad/01-no-html` | `<div>`만 있음 | `E0104` |
| `bad/02-multifile` | `<script src="./app.js">` | `E0106` (메시지에 `./app.js`) |
| `bad/03-huge` | HTML 30MB 초과(생성물) | `E0105` |
| `bad/04-mojibake` | CP949 바이트 + `meta charset=euc-kr` 오류 | `E0102`/`E0107` |

- `expected/*.analysis.json`는 P0-0에서 **초안을 손으로 쓰고**, P1-1에서 스냅샷 도구로 확정한다(완전히 새로 생성하지 않는다 — 기대값을 먼저 정하고 코드를 맞춘다).
- `env_check.py`: `java -version`, `adb version`, `apksigner --version`, `zipalign -h`, `aapt2 version`, `python -V`, `PIL`, `cryptography`, `esbuild --version`, `template.apk` 존재 → `[OK]/[--]/[NG]` 출력. `[NG]`가 하나라도 있으면 exit 2.
- `make_bad_fixtures.py`는 `fixtures/bad/03-huge.html`을 **31MB**로 생성한다(30MB 한도를 넘는지 확인하고 저장소에 큰 파일을 커밋하지 않는다 — `.gitignore`).

**검증**
```bash
python tools/make_bad_fixtures.py
python tools/env_check.py            # [NG] 0개(없는 선택 도구는 [--])
ls fixtures fixtures/bad fixtures/expected
# 01~05를 PC 브라우저로 열어 콘솔 에러 0 확인(02는 Babel 경고만)
# 06은 React가 없으므로 콘솔에 ReferenceError가 뜨는 것이 정상 — P0에서는 판정하지 않는다(R1)
```

**Gate G0-0**
- [x] `fixtures/01~05` 존재, 각각 브라우저에서 열리고 콘솔 에러 0 (Babel·Tailwind·Three.js 등 알려진 라이브러리 경고 허용)
- [x] `fixtures/06-react-global-no-runtime` 존재하되 **P0 Gate에서 제외**됨을 확인(파일·expected만 있고, 콘솔 에러 0 요구 없음 — R1)
- [x] `bad/01·02·04` 존재, `bad/03`은 생성 스크립트로 만들어진다
- [x] `expected/01~06.analysis.json` 초안 존재(필드 이름이 설계 §6.4와 일치)
- [x] `python tools/env_check.py`가 실행되고 `[OK]/[--]/[NG]`를 구분 출력
- [x] `.gitignore`에 `fixtures/bad/03-huge.html` 포함

**함정**
1. 픽스처를 "내가 보기 좋은 페이지"로 만들면 탐지기가 **거짓 통과**한다 — 실제 Canvas 코드처럼 Tailwind 클래스 난립 + 인라인 스타일 + 고정폭을 넣는다.
2. `06`은 `02`를 복제해 **React 스크립트만 지우면** 된다. 단 `babel.min.js`도 지워야 주입 경로가 검증된다. 이 픽스처는 **P1 전용**이므로 P0의 "콘솔 에러 0" Gate에 넣지 않는다(R1).
3. `bad/03`을 커밋하지 않는다(리포가 31MB씩 불어난다). Gate는 "생성된다"만 확인.
4. `env_check.py`는 `doctor`(P1-0)와 **다른 파일**이다. P1-0 이후엔 doctor가 정본이고 env_check는 "SDK 설치 전 점검기"로 남긴다.

---

### P0-1 · 프로젝트·Gradle·18자 패키지·아이콘 15장 리소스

**목적**: `./gradlew :app:assembleRelease`가 **서명 없는 APK**를 내고, 그 안에 리패커가 계약으로 삼을 엔트리(매니페스트·arsc·dex·**아이콘 15장**·anydpi XML)가 **정확한 이름으로** 존재한다.

**선행**: G0-0, §9 환경 체크리스트의 1~6번(JDK·SDK·build-tools·Python).

**파일**
```
shell/settings.gradle.kts            (신규)
shell/build.gradle.kts               (신규)
shell/gradle.properties              (신규)
shell/gradle/libs.versions.toml      (신규: 고정 버전 단일 출처 — B2)
shell/gradle/wrapper/*               (신규: §7.0의 3경로 중 하나로 생성)
shell/app/build.gradle.kts           (신규)
shell/app/proguard-rules.pro         (신규)
shell/app/src/main/AndroidManifest.xml              (신규)
shell/app/src/main/java/app/c2a/k3f9x2m8q1/*.kt     (스텁 9개)
shell/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml  (신규)
shell/app/src/main/res/mipmap-*/ic_launcher_{foreground,background}.png (10장, placeholder)
shell/app/src/main/res/mipmap-*/ic_launcher.png                        (5장, 레거시 placeholder — B1)
shell/app/src/main/res/xml/{backup_rules.xml,data_extraction_rules.xml} (신규, L)
shell/app/src/main/res/xml/file_paths.xml        (신규: FileProvider 경로 — 카메라 캡처/M3)
shell/app/src/main/res/values/{colors.xml,themes.xml}       (신규)
shell/app/src/main/res/values-v31/themes.xml                (신규)
shell/app/src/main/assets/{index.html,c2a_config.json}      (더미)
tools/make_placeholder_icons.py      (신규)
tools/apk_entrytool.py               (신규: APK 엔트리 목록·STORED 확인·dex 문자열 검색)
```

**0단계 — Gradle wrapper 생성(닭-달걀 해소, B2)**

§9.3은 `.\gradlew.bat`을 부르는데, wrapper 자체는 전역 Gradle/Studio가 있어야 생긴다. 순서대로 하나:
1. **Android Studio**에서 `shell/`을 열고 *New Project → Empty Views Activity*를 한 번 생성(그 뒤 소스를 우리 것으로 교체).
2. 전역 Gradle: `cd shell && gradle wrapper --gradle-version 9.6.0 --distribution-type bin`
3. 다른 프로젝트의 `gradlew`·`gradlew.bat`·`gradle/wrapper/*` 복사 후 `distributionUrl`만 9.6.0으로 수정.

**버전 고정 계약(B2)** — `+`/`latest`/범위 표기 **금지**. 아래 표와 `libs.versions.toml`이 유일 출처다(설계 §7.0과 같은 값).

| 항목 | 고정값 | 근거 |
|---|---|---|
| AGP | **9.5.0** | `[확인]` 2026-12 안정, 최대 API 37, build-tools 36.0.0, JDK 17. **표기 고정**: 문서·스크립트 어디에도 `9.5.1`을 쓰지 않는다. 9.5.x 패치가 확인되면 **이 표와 `libs.versions.toml`만** 올린다(B2) |
| Gradle | **9.6.0** | `[확인]` AGP 9.5 최소·기본 |
| Kotlin | AGP 9.5 내장 Kotlin 사용; 별도 KGP 적용·버전 없음 | `[확인: 구성 실측]` KGP 2.2.10 적용 시 `kotlin` 확장 충돌. KGP 적용 제거 후 `kotlin { compilerOptions { ... } }` 구성 단계 통과. SDK 누락으로 Kotlin 컴파일은 미도달 |
| JDK | **17** | `[확인]` |
| build-tools | **36.0.0** | `[확인]` |
| webkit / splashscreen / core-ktx / activity / browser / material | **1.18.0 / 1.2.0 / 1.17.0 / 1.11.0 / 1.9.0 / 1.13.0** | webkit·splash는 `[확인]`, 네 직접 의존성은 `[확인: G0-1 releaseRuntimeClasspath]` |

**스펙**

`gradle.properties`
```properties
org.gradle.jvmargs=-Xmx2g -Dfile.encoding=UTF-8
org.gradle.parallel=true
org.gradle.caching=true
android.useAndroidX=true
android.nonTransitiveRClass=true
# 리패커가 경로로 리소스를 찾으므로 이름/경로 축약 금지 (P0-5에서 실측 확인)
android.enableResourceOptimizations=false
# AGP 9.5 실측: deprecated 경고, current default=true, AGP 9.0에서 제거 예정 안내.
# SDK 위치 오류로 APK 생성 전 중단되어 Gate 7 엔트리 이름 보존 여부는 미확인.
```

`settings.gradle.kts` — **저장소·플러그인 해석의 단일 지점**(B2: 카탈로그와 함께 이 파일이 없으면 `alias(libs.plugins...)`가 해석되지 않는다)
```kotlin
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)   // 모듈별 repositories 선언 금지
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "c2a-shell"
include(":app")
```

`build.gradle.kts` (루트 — 플러그인은 **선언만** 하고 적용은 모듈에서)
```kotlin
plugins {
    alias(libs.plugins.android.application) apply false
}
```

`app/build.gradle.kts` (핵심만) — **`id("...")` 하드코딩 금지, 카탈로그 alias만**
```kotlin
plugins {
    alias(libs.plugins.android.application)
}

android {
    namespace = "app.c2a.k3f9x2m8q1"           // ★ 18자 고정. 소스/R 클래스 위치(절대 안 바꿈)
    compileSdk = 36

    defaultConfig {
        applicationId = "app.c2a.k3f9x2m8q1"   // ★ 18자. 리패커가 바꾸는 것은 이쪽(산출물 package)
        minSdk = 24
        targetSdk = 36
        versionCode = 1                         // AGP가 병합 매니페스트에 주입
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = false           // ★ 리소스 파일 자체는 남긴다
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // signingConfig 없음 → app-release-unsigned.apk
        }
        debug { }                               // applicationIdSuffix="" 같은 빈 값은 쓰지 않는다
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    // AGP 9.5 내장 Kotlin이 제공하는 확장. KGP plugin alias/apply 없음.
    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }
}

dependencies {
    implementation(libs.core.ktx)        // androidx.core:core-ktx:1.17.0      [확인: G0-1]
    implementation(libs.activity.ktx)    // androidx.activity:activity-ktx:1.11.0 [확인: G0-1]
    implementation(libs.webkit)          // androidx.webkit:webkit:1.18.0       [확인]
    implementation(libs.core.splash)     // androidx.core:core-splashscreen:1.2.0 [확인]
    implementation(libs.browser)         // androidx.browser:browser:1.9.0     [확인: G0-1] ★ openCustomTab(B3)
    implementation(libs.material)        // material:1.13.0                   [확인: G0-1]
}
```

`proguard-rules.pro`
```
# @JavascriptInterface 메서드 이름이 바뀌면 브리지가 조용히 죽는다
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
# 매니페스트가 절대 클래스명으로 참조하는 진입점
-keep class app.c2a.k3f9x2m8q1.MainActivity { *; }
-keep class app.c2a.k3f9x2m8q1.C2ABridge { *; }
-keep class app.c2a.k3f9x2m8q1.AssetClient { *; }
-keep class app.c2a.k3f9x2m8q1.ShellChromeClient { *; }
-dontwarn org.chromium.**
```

`AndroidManifest.xml` — **소스에는 `package`·`versionCode`를 쓰지 않는다**(AGP 8+ 규칙)
```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">

    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE"
        android:maxSdkVersion="28" />

    <application
        android:label="C2A App"
        android:icon="@mipmap/ic_launcher"
        android:allowBackup="true"                                   <!-- --no-backup이면 false로 값 패치(L) -->
        android:dataExtractionRules="@xml/data_extraction_rules"      <!-- API 31+ -->
        android:fullBackupContent="@xml/backup_rules"                 <!-- API 23~30 -->
        android:supportsRtl="true"
        android:usesCleartextTraffic="false"
        android:hardwareAccelerated="true"
        android:enableOnBackInvokedCallback="true"
        android:theme="@style/Theme.C2A.Splash">

        <activity
            android:name="app.c2a.k3f9x2m8q1.MainActivity"
            android:exported="true"
            android:launchMode="singleTask"
            android:screenOrientation="unspecified"
            android:configChanges="orientation|screenSize|smallestScreenSize|screenLayout|keyboardHidden|uiMode|density|fontScale"
            android:windowSoftInputMode="adjustResize">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>

        <!-- M3: 카메라 캡처용. API 24+는 file:// 를 카메라 앱에 넘길 수 없다(FileUriExposedException)
             authorities는 **패키지명 + 고정 접미**라 리패커가 같은 길이로 같이 패치한다(P1-4 값 표) -->
        <provider
            android:name="androidx.core.content.FileProvider"
            android:authorities="app.c2a.k3f9x2m8q1.c2a.fileprovider"
            android:exported="false"
            android:grantUriPermissions="true">
            <meta-data
                android:name="android.support.FILE_PROVIDER_PATHS"
                android:resource="@xml/file_paths" />
        </provider>
    </application>
</manifest>
```

> ⚠️ **정정 1(절대 클래스명)**: `android:name=".MainActivity"`로 쓰면 병합 매니페스트의 `package`가 바뀔 때 클래스 해석도 따라 바뀐다. dex 안 경로는 옛 패키지 그대로이므로 **실행 즉시 `ClassNotFoundException`**.
> ⚠️ **정정 2(속성 위치)**: `versionCode`/`versionName`은 `<manifest>` 속성이며 **AGP가 `defaultConfig`에서 주입**한다. 소스에 중복 기재하지 않고, **산출물에 존재하는지**를 P0-1 Gate에서 확인한다(없으면 P1-4가 패치할 대상이 없다).

`res/mipmap-anydpi-v26/ic_launcher.xml` (고정, 매 요청 변경 없음)
```xml
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@mipmap/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_foreground" />
</adaptive-icon>
```

아이콘 크기 계약(설계 §9.2, B1):

| 밀도 | 배율 | 적응형 캔버스(108dp) | 안전영역(72dp) | **레거시(48dp)** |
|---|---|---|---|---|
| mdpi | 1x | 108 | 72 | **48** |
| hdpi | 1.5x | 162 | 108 | **72** |
| xhdpi | 2x | 216 | 144 | **96** |
| xxhdpi | 3x | 324 | 216 | **144** |
| xxxhdpi | 4x | 432 | 288 | **192** |

`res/xml/file_paths.xml` (M3 — 카메라 캡처 임시 파일만 노출)
```xml
<paths xmlns:android="http://schemas.android.com/apk/res/android">
  <cache-path name="c2a_capture" path="capture/" />
</paths>
```
> **M3 — FileProvider가 왜 필요한가**: `MediaStore.ACTION_IMAGE_CAPTURE`에 `EXTRA_OUTPUT`으로 `file://` URI를 주면 API 24+에서 **`FileUriExposedException`** 으로 죽는다. 반드시 `FileProvider.getUriForFile(act, act.packageName + ".c2a.fileprovider", f)`로 `content://`를 주고 `FLAG_GRANT_WRITE_URI_PERMISSION`을 준다. 셸은 `androidx.core.content.FileProvider`(core-ktx에 포함)를 쓴다 — **별도 의존성 없음**.

`res/xml/backup_rules.xml` / `data_extraction_rules.xml`(L·R3) — **템플릿에 고정**, 요청별로 바뀌지 않는다(ZIP 복사 대상). **WebView의 localStorage/IndexedDB는 `app_webview/`에 있고, 이는 `file`(`files/`)이 아니라 `root` 도메인**이다. `domain="file" path="."`는 `files/`만 백업하므로 WebView 데이터를 하나도 담지 못한다. 제외 경로는 `app_webview/` 내부의 `Cache/`, `Code Cache/`, `GPUCache/`, `DawnCache/`, `GrShaderCache/`로 한정한다.
```xml
<!-- res/xml/backup_rules.xml — API 23~30 (fullBackupContent) -->
<full-backup-content>
  <!-- ★ WebView 상태(localStorage·IndexedDB·쿠키)는 앱 데이터 루트의 app_webview/ -->
  <include domain="root" path="app_webview/" />
  <exclude domain="root" path="app_webview/Default/Cache/" />
  <exclude domain="root" path="app_webview/Default/Code Cache/" />
  <exclude domain="root" path="app_webview/Default/GPUCache/" />
  <exclude domain="root" path="app_webview/Default/DawnCache/" />
  <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
</full-backup-content>
```
```xml
<!-- res/xml/data_extraction_rules.xml — API 31+ (dataExtractionRules) -->
<data-extraction-rules>
  <cloud-backup>
    <include domain="root" path="app_webview/" />
    <exclude domain="root" path="app_webview/Default/Cache/" />
    <exclude domain="root" path="app_webview/Default/Code Cache/" />
    <exclude domain="root" path="app_webview/Default/GPUCache/" />
    <exclude domain="root" path="app_webview/Default/DawnCache/" />
    <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
  </cloud-backup>
  <device-transfer>
    <include domain="root" path="app_webview/" />
    <exclude domain="root" path="app_webview/Default/Cache/" />
    <exclude domain="root" path="app_webview/Default/Code Cache/" />
    <exclude domain="root" path="app_webview/Default/GPUCache/" />
    <exclude domain="root" path="app_webview/Default/DawnCache/" />
    <exclude domain="root" path="app_webview/Default/GrShaderCache/" />
  </device-transfer>
</data-extraction-rules>
```
> `⚑P0` **실측 확인 항목(태그 유지)**: ① API 29/30 에뮬레이터 — `adb shell run-as app.c2a.k3f9x2m8q1 ls -R app_webview | head`로 `app_webview/Default/Local Storage/leveldb`가 존재함을 먼저 확인하고, `adb shell bmgr backupnow app.c2a.k3f9x2m8q1` + `adb shell dumpsys backup | grep -A3 app.c2a`로 이 패키지가 백업 대상에 잡히는지 본다. ② API 33+ 에뮬레이터 — `adb shell bmgr backupnow`의 출력에 `data_extraction_rules`가 적용됐다는 오류가 없어야 한다. **`allowBackup=true`는 "localStorage가 기기이전·클라우드 백업에 살아남는다"와 "앱 데이터가 사용자 Drive로 올라간다"를 함께 뜻한다** → 설치 카드(P2-3)에 한 줄 적는다.
> **`--no-backup`은 별도 파일이 아니라 `android:allowBackup` 값 패치다**(P1-4 `manifest.py` 표 + Gate). `res/xml/` 두 파일은 항상 템플릿에 그대로 남는다(그래야 리패커가 ZIP을 "교체"만 하면 된다).

`values/themes.xml`
```xml
<resources>
    <style name="Theme.C2A.Splash" parent="Theme.SplashScreen">
        <item name="windowSplashScreenBackground">@color/c2a_splash</item>
        <item name="windowSplashScreenAnimatedIcon">@mipmap/ic_launcher_foreground</item>
        <item name="postSplashScreenTheme">@style/Theme.C2A</item>
    </style>

    <style name="Theme.C2A" parent="Theme.Material3.DayNight.NoActionBar">
        <item name="android:windowBackground">@color/c2a_splash</item>
        <item name="android:statusBarColor">@android:color/transparent</item>
        <item name="android:navigationBarColor">@android:color/transparent</item>
        <item name="android:windowLayoutInDisplayCutoutMode">shortEdges</item>
    </style>
</resources>
```
`values-v31/themes.xml`은 동일 내용 + `windowSplashScreenBehavior`(선택). `@color/c2a_splash`는 **placeholder**이며 `values/colors.xml`에 다른 `@color/...` 참조가 아닌 **직접 ARGB 리터럴**(`<color name="c2a_splash">#FF1F2937</color>`)로 박아야 P1-4b `arsc.py`가 `0x1c~0x1f` 타입으로 바로 4바이트 덮어쓸 수 있다(아래 Gate 참조).

`tools/make_placeholder_icons.py`: 전경=회색 원, 배경=`#1F2937` 단색으로 **적응형 10장 + 레거시 5장 = 15장** 생성. **P1-3이 만드는 것과 같은 파일명·같은 크기**여야 한다(계약 검증용). 레거시는 배경을 꽉 채우고 전경을 올린 합성본(모서리 반지름 0.2×size).

**검증**

```bash
# 저장소 루트에서 실행
cd shell && ./gradlew --version && ./gradlew :app:assembleRelease && cd ..
APK=shell/app/build/outputs/apk/release/app-release-unsigned.apk

# 1) 패키지/버전/라벨
$ANDROID_HOME/build-tools/36.0.0/aapt2 dump badging "$APK" | head -3
# 2) arsc 압축 여부
python tools/apk_entrytool.py info "$APK" | grep resources.arsc      # method=STORED
# 3) 엔트리 이름 채집
python tools/apk_entrytool.py list "$APK"
# 4) dex에 클래스 경로 존재
python tools/apk_entrytool.py grep-dex "$APK" 'app/c2a/k3f9x2m8q1/MainActivity'
# 5) 매니페스트 값
$ANDROID_HOME/build-tools/36.0.0/aapt2 dump xmltree "$APK" --file AndroidManifest.xml | \
  grep -E 'versionCode|versionName|screenOrientation|allowBackup|MainActivity|theme'
```

**Gate G0-1**
- [x] `assembleRelease` 성공, 산출물 존재
- [x] badging: `package: name='app.c2a.k3f9x2m8q1' versionCode='1' versionName='1.0'`
- [x] `resources.arsc` **STORED**
- [x] 엔트리에 `AndroidManifest.xml`, `classes.dex`, `resources.arsc`, `assets/index.html`, `assets/c2a_config.json`, `res/mipmap-anydpi-v26/ic_launcher.xml`, `ic_launcher_foreground/background` × 5밀도, **`ic_launcher` × 5밀도(레거시)** **전부** 존재
- [x] xmltree에 `versionCode`/`versionName` **존재**(패치 대상 존재 증명)
- [x] dex에 `app/c2a/k3f9x2m8q1/MainActivity` 존재
- [x] xmltree에 `allowBackup` **존재**(`--no-backup` 값 패치 대상 — R3/L)
- [x] xmltree에 `provider`와 `android:authorities="app.c2a.k3f9x2m8q1.c2a.fileprovider"`가 보이고, `res/xml/file_paths.xml`이 엔트리에 있다(M3)
- [x] `res/xml/backup_rules.xml`·`data_extraction_rules.xml`이 엔트리에 있고, `root/app_webview/`를 포함하며 제외 경로도 모두 `root/app_webview/` 아래 캐시 경로다(R3)
- [x] `./gradlew :app:dependencies --configuration releaseRuntimeClasspath` 실제 출력의 네 선택 버전(`core-ktx 1.17.0`/`activity-ktx 1.11.0`/`browser 1.9.0`/`material 1.13.0`)을 `libs.versions.toml`과 정본 표에 확정했다(B2; `evidence/g0-1-releaseRuntimeClasspath.txt`)
- [x] 엔트리 이름을 APK에서 실측했다. 밀도별 아이콘의 실제 경로에는 `-v4` 접미가 있으며, 정확한 15개 경로를 증거로 보존해 `template/manifest.json` 작성 시 그대로 옮길 준비를 마쳤다(추측 금지).

**2026-12-12 이전 재시도 결과 — G0-1 BLOCKED (SDK 위치 오류)**
- KGP alias/apply 제거 뒤 이전 `kotlin` 확장 충돌은 재현되지 않았고, AGP 9.5 내장 `kotlin { compilerOptions { ... } }` 블록은 Gradle 구성 단계에서 평가됐다. SDK 위치 오류로 Kotlin 컴파일과 APK 패키징에는 도달하지 못했다.
- `:app:minifyReleaseWithR8` 작업 의존성 구성 오류: `SDK location not found` (`ANDROID_HOME` 또는 `shell/local.properties`의 `sdk.dir` 필요). APK 및 badging, `resources.arsc`, 엔트리 목록, dex 문자열, xmltree 증거는 수집되지 않았다.
- 의존성 4개는 실제 해석되지 않아 `[추정]` 유지. 전체 로그: `evidence/g0-1-assembleRelease.log`.

**2026-12-12 재시도 결과 — G0-1 CLOSED (릴리즈 APK 검증 통과)**
- `./gradlew :app:assembleRelease --stacktrace`: `:app:lintVitalRelease`, `:app:minifyReleaseWithR8`, `:app:assembleRelease` 완료, `BUILD SUCCESSFUL in 6s`(41 actionable tasks). 로그: `evidence/g0-1-retry-assembleRelease.log`.
- APK: `/workspace/c2a/shell/app/build/outputs/apk/release/app-release-unsigned.apk`, 2,144,010 bytes. Badging: package `app.c2a.k3f9x2m8q1`, versionCode `1`, versionName `1.0`, minSdk `24`, targetSdk `36`.
- 실제 해석 버전: core-ktx `1.17.0`, activity-ktx `1.11.0`, browser `1.9.0`, material `1.13.0`. `libs.versions.toml`과 설계·실행 정본의 표기를 `[확인: G0-1 releaseRuntimeClasspath]`로 확정했다.
- APK에서 `resources.arsc`가 `Stored`; `assets/index.html`, `assets/c2a_config.json`, 적응형 launcher XML, file_paths 및 두 백업 XML을 확인했다. 절대 MainActivity, versionCode/versionName, `allowBackup=true`, FileProvider authority와 dex descriptor도 통과했다.
- 적응형 foreground/background × 5밀도 + 레거시 launcher PNG × 5밀도, 총 15개 아이콘을 실측했다. ZIP 경로의 실제 qualifier는 `-v4`; 정확한 이름은 `evidence/g0-1-unzip-lv-selected.txt`에 보존했고 추측 없이 template manifest에 반영할 수 있도록 준비했다.
- 전체 APK 검사: `evidence/g0-1-apk-validation.txt`; 간결한 assertion 출력: `evidence/g0-1-gate-checks.txt`; 실제 Gradle 의존성 출력: `evidence/g0-1-releaseRuntimeClasspath.txt`; 설계·실행 정본의 XML 규칙 비교: `evidence/g0-1-doc-snippet-match.txt`. 백업 XML APK 트리에서 `root/app_webview/` 포함과 그 아래 캐시 경로 제외를 확인했다.
- G0-1 11개 체크박스를 모두 닫았다. 이 재시도에서 P0-2 이후는 진행하지 않았고 커밋도 만들지 않았다.

**함정**
1. **AGP 8+는 소스 매니페스트의 `package="..."`를 에러로 막는다** → `namespace`/`applicationId`만 쓴다.
2. **R8이 `MainActivity`를 리네임**하면 절대 클래스명 참조가 깨진다 → keep 룰 필수.
3. **`android.enableResourceOptimizations=false`는 AGP 9.5에서 deprecated 경고를 낸다.** SDK 위치 오류가 난 이전 재시도에서는 APK 생성 전에 멈췄지만, 2026-12-12 성공 재시도에서는 절대 `MainActivity` 클래스명이 APK 매니페스트와 dex에서 확인됐다.
4. `isShrinkResources = true`면 안 쓰는 아이콘이 제거된다 → **false 고정**.
5. `compileSdk 36`은 AGP/JDK와 빌드 환경을 탄다. 표의 값(AGP **9.5.0** / Gradle 9.6.0 / JDK 17)을 맞추고, Kotlin은 AGP 9.5 내장 경로를 쓴다(KGP plugin을 적용하거나 별도 KGP 버전을 catalog에 두지 않는다). JDK 17 미만이면 즉시 실패한다(B2). 표기 불일치(`9.5.1`)를 발견하면 AGP 표·`libs.versions.toml` 한 곳만 고친다.
6. `WRITE_EXTERNAL_STORAGE`는 **maxSdkVersion=28**. 이게 없으면 API 24~28 실기에서 `DownloadManager` 경로가 조용히 실패한다(blob 저장은 SAF라 권한 불필요 — 그래도 선언은 유지한다, M12).
7. **wrapper가 없으면** `./gradlew`가 아예 없다. 0단계를 먼저 한다.
8. `debug { applicationIdSuffix = "" }` 같은 빈 값은 의미가 없고, 일부 AGP에서 오히려 에러가 난다 → 쓰지 않는다.
9. `plugins { id("com.android.application") }`처럼 하드코딩하면 `libs.versions.toml`의 버전이 **무시되고** 오류 없이 다른 버전을 쓸 수 있다 → **alias만** 쓴다(B2). 그리고 `settings.gradle.kts`의 `pluginManagement.repositories`를 빼면 `google()`이 없어 AGP 자체를 못 찾는다.

---

### P0-2 · `WebViewAssetLoader` + 커스텀 MIME `PathHandler`

**목적**: `https://appassets.androidplatform.net/assets/index.html`로 로드되고, ESM(`type=module`)·import map·`localStorage`·`canvas.getImageData()`가 **전부 정상**이다. (`file://`의 Origin `null` 문제를 구조적으로 제거 — 설계 §3.1)

**선행**: G0-1

**파일**
```
shell/app/src/main/java/app/c2a/k3f9x2m8q1/AssetClient.kt      (신규)
shell/app/src/main/java/app/c2a/k3f9x2m8q1/MimeHandler.kt      (신규)
shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt     (수정: webViewClient 연결)
tools/set_asset.py                                            (신규: 픽스처 → assets 복사)
```

**스펙**

`MimeHandler.kt`
```kotlin
internal class MimeHandler(private val ctx: Context) : WebViewAssetLoader.PathHandler {
    private val assets = WebViewAssetLoader.AssetsPathHandler(ctx)

    override fun handle(path: String): WebResourceResponse? {
        val r = assets.handle(path) ?: return WebResourceResponse(
            "text/plain", "utf-8", 404, "Not Found",
            mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(ByteArray(0))
        )
        val ext = path.substringAfterLast('.', "").lowercase()
        val mime = MIME[ext] ?: return r
        return WebResourceResponse(mime, if (mime.startsWith("text/") || mime.contains("json") || mime.contains("javascript")) "utf-8" else null, r.data)
    }

    private companion object {
        val MIME = mapOf(
            "html" to "text/html", "htm" to "text/html",
            "js" to "text/javascript", "mjs" to "text/javascript",
            "css" to "text/css",
            "json" to "application/json", "map" to "application/json",
            "wasm" to "application/wasm",
            "svg" to "image/svg+xml",
            "png" to MIME_PNG, "jpg" to "image/jpeg", "jpeg" to "image/jpeg",
            "gif" to "image/gif", "webp" to "image/webp", "ico" to "image/x-icon",
            "woff2" to "font/woff2", "woff" to "font/woff", "ttf" to "font/ttf", "otf" to "font/otf",
            "mp4" to "video/mp4", "webm" to "video/webm", "mp3" to "audio/mpeg",
            "txt" to "text/plain", "csv" to "text/csv", "pdf" to "application/pdf"
        )
        const val MIME_PNG = "image/png"
    }
}
```

`AssetClient.kt`
```kotlin
internal class AssetClient(
    private val act: MainActivity,
    private val bridge: C2ABridge,
    private val onTrustedChanged: (Boolean) -> Unit
) : WebViewClient() {
    /** 첫 로드 완료 후 1회만 clearHistory — `about:blank` 히스토리를 남기지 않는다(B3) */
    private var historyCleared = false

    private val loader = WebViewAssetLoader.Builder()
        .addPathHandler("/assets/", MimeHandler(act))
        // M11: "/res/"(ResourcesPathHandler) 제거 — 페이지가 앱 리소스를 읽을 이유가 없고 노출면만 넓힌다.
        .build()

    // @WorkerThread — 여기서 View/토스트 접근 금지
    override fun shouldInterceptRequest(v: WebView, req: WebResourceRequest): WebResourceResponse? =
        loader.shouldInterceptRequest(req.url)

    override fun onPageStarted(v: WebView, url: String?, favicon: Bitmap?) {
        super.onPageStarted(v, url, favicon)
        val ok = (url?.let { Uri.parse(it).host } == "appassets.androidplatform.net")
        onTrustedChanged(ok)
        bridge.trusted = ok   // P0-4 C2ABridge.trusted와 동일 상태 공유(최상위 문서 기준)
    }

    // B3 정정: onPageFinished는 Activity가 아니라 WebViewClient의 메서드다.
    // 이 절이 onPageFinished의 **유일한 위치**다(P0-4의 MainActivity 절에 복사하지 않는다).
    override fun onPageFinished(v: WebView, url: String?) {
        super.onPageFinished(v, url)
        if (!historyCleared) { v.clearHistory(); historyCleared = true }   // "첫 화면에서 뒤로가기 1회 = 종료 토스트"
        act.applyInsetsNow(v)          // immersive CSS 변수 재주입(M4)
    }

    override fun shouldOverrideUrlLoading(v: WebView, req: WebResourceRequest): Boolean {
        val u = req.url
        return when (u.scheme) {
            "http", "https" ->
                if (u.host == "appassets.androidplatform.net") false
                else { openCustomTab(u); true }
            "intent" -> { tryStartIntent(u); true }
            "tel", "mailto", "sms" -> { runCatching { startActivity(Intent(Intent.ACTION_VIEW, u)) }; true }
            else -> false
        }
    }
}
```

`set_asset.py`(개발용)
```python
# usage: python tools/set_asset.py fixtures/02-react-jsx-babel.html
# assets/index.html 을 덮어쓰고 ./gradlew :app:installDebug 를 안내
```

**검증**
```bash
python tools/set_asset.py fixtures/01-tailwind-static.html
cd shell && ./gradlew :app:installDebug
adb logcat -c && adb shell am start -n app.c2a.k3f9x2m8q1/app.c2a.k3f9x2m8q1.MainActivity
adb logcat -d | grep -Ei 'chromium|MIME|module script|SecurityError'
adb shell dumpsys webviewupdate | grep -i 'Current WebView package'
```
페이지 안에 임시 진단 블록을 넣어 확인(P0 한정 픽스처 사용):
```html
<script>
document.title = JSON.stringify({
  secure: window.isSecureContext, origin: location.origin,
  ls: (()=>{try{localStorage.setItem('t','1');return localStorage.getItem('t')}catch(e){return 'ERR:'+e.name}})(),
  px: (()=>{ try{ const c=document.createElement('canvas'); c.width=c.height=2;
       const x=c.getContext('2d'); x.fillRect(0,0,2,2);
       return x.getImageData(0,0,1,1).data[0]; }catch(e){ return 'ERR:'+e.name } })()
});
</script>
```

**Gate G0-2**
- [ ] `location.origin === "https://appassets.androidplatform.net"`, `isSecureContext === true`
- [ ] `localStorage` 쓰기/읽기 성공(`ERR:` 없음)
- [ ] `getImageData` 예외 없음(값 반환)
- [ ] logcat에 `Failed to load module script … MIME type` **없음**
- [ ] `type="module"` + `<script type="importmap">` 조합이 동작(콘솔 에러 0)
- [ ] 존재하지 않는 경로 요청 시 404 응답(네트워크로 새지 않음)

**함정**
1. `handle()`에서 `null`을 돌려주면 **실제 DNS 요청**이 나간다(불필요한 지연·로그) → 404 `WebResourceResponse`를 직접 만든다.
2. `AssetsPathHandler`는 확장자 추정이 틀리면 ESM이 **MIME 오류로 죽는다** → 표를 직접 준다(위 코드).
3. `handle()`은 **워커 스레드**다. 여기서 `runOnUiThread`/`Toast` 금지.
4. `.mjs`, `.wasm`은 특히 자주 틀린다. `.wasm`은 `application/wasm`이어야 `instantiateStreaming`이 된다. `⚑`
5. `<video>` 시킹은 `AssetHelper`가 Range를 지원하지 않아 **불가**(설계 §4.2). P0에서 고치지 않고 **리포트에 `MEDIA_NO_SEEK` 경고**로 남긴다.
6. **`/res/` 핸들러를 다시 추가하지 않는다**(M11). 아이콘은 `@mipmap` 네이티브 리소스이고 페이지가 읽을 일이 없다.

---

### P0-3 · 인셋(`safe=pad|immersive`) · 테마색 3중 · 스플래시 · 화면 방향

**목적**: 노치 기기에도 글자가 안 가리고, 첫 프레임이 **흰색으로 번쩍이지 않으며**, 상태바 아이콘 명암이 배경에 맞고, 회전해도 상태가 유지된다.

**선행**: G0-1 (P0-2와 병렬 가능)

**파일**
```
.../Insets.kt        (신규)
.../Theme.kt         (신규)
.../PatchMeta.kt     (신규)
.../MainActivity.kt  (수정)
res/values/themes.xml, values-v31/themes.xml (수정: 색)
```

**스펙**

`PatchMeta.kt` — `assets/c2a_config.json`을 읽되 **절대 크래시하지 않는다**
```kotlin
object PatchMeta {
    private fun json(ctx: Context): JSONObject = runCatching {
        JSONObject(ctx.assets.open("c2a_config.json").bufferedReader().use { it.readText() })
    }.getOrElse { JSONObject() }

    fun themeColor(ctx: Context): Int = runCatching {
        Color.parseColor(json(ctx).optJSONObject("theme")?.optString("color"))
    }.getOrDefault(Color.WHITE)

    fun immersive(ctx: Context): Boolean = json(ctx).optString("safe", "pad") == "immersive"
    fun darkAllowed(ctx: Context): Boolean = json(ctx).optString("dark", "auto") != "off"
    /** B4: zoom=lock이면 핀치 줌 금지(기본 free) */
    fun zoomLocked(ctx: Context): Boolean = json(ctx).optString("zoom", "free") == "lock"
}
```

`Theme.kt`
```kotlin
object Theme {
    fun luminance(c: Int): Double {
        fun ch(v: Int) = (v / 255.0).let { if (it <= 0.03928) it / 12.92 else Math.pow((it + 0.055) / 1.055, 2.4) }
        return 0.2126 * ch(Color.red(c)) + 0.7152 * ch(Color.green(c)) + 0.0722 * ch(Color.blue(c))
    }

    /** 3중 동기화: window 배경 / WebView 배경 / (가능하면) 스플래시 색 */
    fun apply(act: Activity, web: WebView?, color: Int) {
        act.window.setBackgroundDrawable(ColorDrawable(color))
        web?.setBackgroundColor(color)
        val bars = WindowInsetsControllerCompat(act.window, act.window.decorView)
        val light = luminance(color) > 0.5
        bars.isAppearanceLightStatusBars = light
        bars.isAppearanceLightNavigationBars = light
    }
}
```

`Insets.kt` — **M4**: IME 분기·재주입 포함(전문은 설계 §7.5)
```kotlin
private val TYPE_BARS = WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
private var lastInsets: WindowInsetsCompat? = null

/** WebView가 스스로 IME를 처리하는가(M139+) — 이중 축소 판정의 기준 */
fun webHandlesIme(): Boolean {
    val v = WebView.getCurrentWebViewPackage()?.versionName ?: return false
    return (v.substringBefore('.').toIntOrNull() ?: 0) >= 139
}

fun applyInsetsPolicy(act: Activity, web: WebView) {
    val immersive = PatchMeta.immersive(act)
    ViewCompat.setOnApplyWindowInsetsListener(web) { v, insets ->
        lastInsets = insets
        if (!immersive) {
            // safe=pad: bars+cutout 항상, IME는 "WebView가 스스로 줄이는 버전"에서 제외(이중 축소 방지)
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

fun injectInsets(web: WebView, b: androidx.core.graphics.Insets, imeBottom: Int) {
    web.evaluateJavascript(
        "(function(s){s.setProperty('--c2a-inset-top','${b.top}px');" +
        "s.setProperty('--c2a-inset-right','${b.right}px');" +
        "s.setProperty('--c2a-inset-bottom','${b.bottom}px');" +
        "s.setProperty('--c2a-inset-left','${b.left}px');" +
        "s.setProperty('--c2a-inset-ime','${imeBottom}px');})(document.documentElement.style);",
        null)
}

/** AssetClient.onPageFinished에서 호출 — 로드 전 주입은 사라진다(M4) */
fun MainActivity.applyInsetsNow(web: WebView) {
    if (!PatchMeta.immersive(this)) return
    val insets = lastInsets ?: return
    val b = insets.getInsets(TYPE_BARS)
    val ime = if (webHandlesIme()) 0 else insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
    injectInsets(web, b, ime)
}
```

`MainActivity.onCreate` 순서(순서가 곧 스펙)
```kotlin
installSplashScreen()                       // super.onCreate 이전
enableEdgeToEdge()
super.onCreate(savedInstanceState)
val themeColor = PatchMeta.themeColor(this)
Theme.apply(this, null, themeColor)
// WebView 생성 → 설정 → setBackgroundColor(themeColor) → addJavascriptInterface
setContentView(web)
applyInsetsPolicy(this, web)
web.loadUrl(ENTRY)
```

**검증**
```bash
# 회전·상태 유지
adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 1   # 가로
adb shell settings put system user_rotation 0
# 첫 프레임 깜빡임: 30fps 화면녹화 후 첫 5프레임 확인
adb shell screenrecord --time-limit 5 /sdcard/splash.mp4 && adb pull /sdcard/splash.mp4
# 인셋 실측값(주입된 CSS 변수) — 개발 빌드에서 setProperty 직후 Log.d("c2a-inset", …) 한 줄 추가
adb logcat -s c2a-inset
```

**Gate G0-3**
- [ ] `safe=pad`: 노치 기기에서 **상단 제목이 잘리지 않고**, 하단 내비바 위에 버튼이 붙지 않는다(스크린샷 2장 첨부)
- [ ] `safe=immersive`: `--c2a-inset-top`이 실제 px(노치 기기에서 0이 아님)로 주입된다
- [ ] **키보드**: `<input>` 포커스 시 입력창이 가려지지 않고, **이중 축소(하단 빈 공간)** 도 없다 `⚑` — 판정 규칙(설계 §7.5): ① 줄고 빈 공간 → IME 인셋 제외 ② 가려짐 → IME 인셋 포함
- [ ] `safe=immersive`: 페이지를 **재로드**해도 `--c2a-inset-top`이 0으로 돌아가지 않는다(`onPageFinished` 재주입, M4)
- [ ] 첫 프레임 흰 깜빡임 **없음**(녹화 0.2초 프레임에 흰 화면 없음)
- [ ] 상태바 아이콘이 밝은/어두운 배경 각각에서 보인다
- [ ] `--orientation portrait`: 가로로 돌려도 세로 유지 / `auto`: 회전해도 **입력값·스크롤 위치 유지**(Activity 재생성 없음)
- [ ] 다크 모드에서 `prefers-color-scheme: dark`가 `true`(시스템 다크일 때) `⚑`

**함정**
1. **decor padding과 WebView inset 전달은 택일**(설계 §3.2). `enableEdgeToEdge()`를 쓰면서 `fitsSystemWindows=true`를 같이 켜면 인셋이 0으로 보인다.
2. edge-to-edge에서는 `adjustResize`가 **먹지 않는다**. IME 인셋을 직접 처리하지 않으면 키보드가 입력창을 덮는다(위 코드가 `Type.ime()`를 포함하는 이유).
3. `setStatusBarColor`는 API 35+에서 **무의미**하다. 색은 루트 배경으로만 표현된다.
4. 스플래시 배경색은 **정적 리소스**라 빌드마다 못 바꾼다 → P1-4b(arsc 단색 값 패치) 또는 고정값. P0에서는 `#1F2937` 고정으로 두고 **깜빡임만** 본다(색 일치 검증은 P1-4b Gate).
5. `windowSplashScreenAnimatedIcon`에 어댑티브 전경 PNG를 쓰면 안전영역(72/108) 때문에 **작게 보인다**. 스플래시는 "작게 보이는 게 정상"임을 감안하고, 필요하면 P1-3에서 전용 스플래시 PNG를 따로 만든다(V1.5).

---

### P0-4 · 네이티브 브리지 (`alert/confirm/prompt` · `blob:` 저장 · 뒤로가기 · 파일 선택)

**목적**: "웹뷰 티"의 최대 원인 4개를 없앤다. 이 스텝이 제품 인상을 사실상 결정한다.

**선행**: G0-2

**파일**
```
.../C2ABridge.kt          (신규)
.../Downloads.kt          (신규)
.../ShellChromeClient.kt  (신규)
.../MainActivity.kt       (수정: 브리지 등록, 뒤로가기 콜백, clearHistory)
.../CaptureFileLease.kt   (신규: 카메라 캡처 임시 파일 24시간 lease·회수)
.../AndroidManifest.xml  (수정: FileProvider를 C2ACaptureFileProvider로 연결)
```

**스펙**

`C2ABridge.kt` — **모든 메서드에 host 가드**, UI 접근은 `runOnUiThread`
```kotlin
class C2ABridge(
    private val act: MainActivity,
    private val web: WebView,
    @Volatile var trusted: Boolean = true   // AssetClient.onPageStarted에서 bridge.trusted로 실시간 갱신
) {
    private inline fun guard(block: () -> Unit) { if (trusted) act.runOnUiThread(block) }

    /** 전송 ID: 임시 파일명(`dl_<nano>_<id>.bin`)에 그대로 들어가므로 **문자셋을 제한**한다(R: `../` 경로 주입 차단) */
    private val TX_ID = Regex("^[A-Za-z0-9_-]{1,32}$")

    @JavascriptInterface fun toast(msg: String) = guard { Toast.makeText(act, msg.take(200), Toast.LENGTH_SHORT).show() }

    @JavascriptInterface fun copy(text: String) = guard {
        act.getSystemService(ClipboardManager::class.java)
            .setPrimaryClip(ClipData.newPlainText("c2a", text))
        Toast.makeText(act, "복사됨", Toast.LENGTH_SHORT).show()
    }

    @JavascriptInterface fun share(text: String, url: String?) = guard {
        val i = Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, listOfNotNull(text, url).joinToString("\n"))
        act.startActivity(Intent.createChooser(i, null))
    }

    @JavascriptInterface fun openExternal(url: String) {
        if (!trusted) return
        val u = Uri.parse(url)
        if (u.scheme !in setOf("http", "https")) return
        if (u.host == "appassets.androidplatform.net") return
        act.runOnUiThread { act.openCustomTab(u) }
    }

    @JavascriptInterface fun setThemeColor(hex: String) = guard {
        runCatching { Color.parseColor(hex) }.onSuccess { Theme.apply(act, web, it) }
    }

    @JavascriptInterface fun exit() = guard { act.finish() }

    /* 확정 ⑥ + M2: 조각 전송. 키=transferId, 상한·중단 포함 */
    @JavascriptInterface fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, transferId: String) {
        if (!trusted) return
        if (name.length > 128 || name.any { it in "/\\:*?\"<>|\u0000" }) return
        if (mime.length > 128) return
        if (!TX_ID.matches(transferId)) return               // 길이만 보면 `../`가 통과한다(R)
        act.downloads.saveChunk(name, mime, b64, isLast, transferId)
    }

    @JavascriptInterface fun abortSave(transferId: String) {
        if (!trusted) return
        act.downloads.abort(transferId)
    }
}
```

> **M1 — 이 브리지의 실제 보안 경계(과장 금지)**: `@JavascriptInterface`는 **모든 프레임**에 노출되고 **호출 프레임을 알 수 없다**(`web.url` = 최상위 URL). 그래서 `trusted`는 "최상위 문서가 우리 자산인가"만 말해 주고, **CDN 스크립트·원격 iframe은 신뢰 경계 안**이다. 완화는 ① 메서드 7개 고정 ② 인자 검증(위) ③ 저장 100MB·transferId ④ `openExternal` http(s)만. 실제로 닫으려면 `WebViewCompat.addWebMessageListener` + origin 규칙으로 교체해야 하며, 그건 **ADR-012(V1.5)** 로 미룬다.

`Downloads.kt` (핵심부만 — M2 적용, 전체는 설계 §7.7)
```kotlin
class Downloads(private val act: Activity) {
    private class Tx(val name: String, val mime: String, val file: File, val out: OutputStream) {
        var written = 0L; var lastAt = SystemClock.elapsedRealtime()
    }
    private val txs = ConcurrentHashMap<String, Tx>()      // key = transferId(M2)
    /** R: 취소 플래그. **큐에 넣기 전(호출 스레드)에 먼저 선다** — 큐에 남은 마지막 조각이 publish하지 못한다 */
    private val aborted = ConcurrentHashMap<String, Long>()   // transferId → 취소 시각(스위퍼가 회수)
    private val io = HandlerThread("c2a-io").apply { start() }
    private val h = Handler(io.looper)
    private val MAX = 100L * 1024 * 1024                    // JS __c2a.MAX_SAVE_BYTES와 동일
    private val IDLE = 60_000L

    fun start() { h.post(sweeper) }
    private val sweeper = object : Runnable {
        override fun run() {
            val now = SystemClock.elapsedRealtime()
            txs.entries.filter { now - it.value.lastAt > IDLE }.map { it.key }.forEach { abort(it) }
            // 취소 플래그는 IDLE 뒤에 회수한다(남겨 두면 같은 id가 재사용될 때 조각이 버려진다)
            aborted.filterValues { now - it > IDLE }.keys.forEach { aborted.remove(it) }
            h.postDelayed(this, 15_000)
        }
    }

    fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, id: String) {
        val bytes = if (b64.isEmpty()) ByteArray(0) else Base64.decode(b64, Base64.DEFAULT)
        h.post {
            // ① 큐에 들어온 뒤에도 취소를 다시 확인한다 — abort()가 먼저 플래그를 세워 두었다(R)
            if (aborted.containsKey(id)) return@post
            val tx = txs.getOrPut(id) {
                val f = File(act.cacheDir, "dl_${System.nanoTime()}_$id.bin"); Tx(name, mime, f, f.outputStream())
            }
            tx.lastAt = SystemClock.elapsedRealtime(); tx.written += bytes.size
            if (tx.written > MAX) { abort(id); return@post }              // 네이티브 상한
            try { tx.out.write(bytes) } catch (e: IOException) { abort(id); return@post }
            if (!isLast) return@post
            runCatching { tx.out.flush(); tx.out.close() }
            txs.remove(id)
            if (Build.VERSION.SDK_INT >= 29) {
                // publish는 자기 임시 파일을 finally에서 회수한다. 실패는 io 스레드에서 **삼켜 토스트**한다
                try { publish(tx.file, tx.name, tx.mime) }
                catch (e: Exception) { tx.file.delete(); toast("저장 실패: ${e.message}") }
            } else {
                // ★ API 24~28: 파일 소유권을 SAF 콜백으로 **넘긴다**. 여기서 delete하면 대화상자 전에 원본이 사라진다(R2)
                saf(tx.file, tx.name, tx.mime)
            }
        }
    }

    /** JS abortSave / 60초 미완료 정리: **플래그를 먼저(호출 스레드)**, 정리는 큐에서 */
    fun abort(id: String) {
        aborted[id] = SystemClock.elapsedRealtime()          // ① 이 줄이 publish보다 앞서야 한다(R)
        h.post {
            val tx = txs.remove(id) ?: return@post
            runCatching { tx.out.close() }
            tx.file.delete()
        }
    }

    @RequiresApi(29)
    private fun publish(file: File, name: String, mime: String) {
        val res = act.contentResolver
        val uri = res.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name)
            put(MediaStore.Downloads.MIME_TYPE, mime)
            put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/c2a")
            put(MediaStore.Downloads.IS_PENDING, 1)          // ① pending insert
        }) ?: throw IOException("insert 실패")
        try {
            res.openOutputStream(uri, "w")!!.use { out -> file.inputStream().use { it.copyTo(out) } } // ② 복사+close
            res.update(uri, ContentValues().apply {
                put(MediaStore.Downloads.IS_PENDING, 0)      // ③ 공개
            }, null, null)
        } catch (e: Exception) {
            res.delete(uri, null, null); throw e             // ④ 회수
        }
        act.runOnUiThread { Toast.makeText(act, "저장됨: Downloads/c2a/$name", Toast.LENGTH_LONG).show() }
    }

    /** API 24~28: SAF. 여기서는 **삭제하지 않는다** — 소유권이 Activity의 콜백으로 넘어간다(R2) */
    private fun saf(file: File, name: String, mime: String) {
        val accepted = act.requestSafSave(file, name, mime)   // false = 이미 1건 진행 중(pendingSaf 제한)
        if (!accepted) {
            file.delete()                                     // 받아주지 않았으므로 우리가 회수한다
            toast("저장 중입니다 — 대화상자를 닫은 뒤 다시 시도하세요")
        }
    }

    /** io 스레드에서 UI 접근 금지 — 토스트는 main으로 */
    private fun toast(msg: String) =
        act.runOnUiThread { Toast.makeText(act, msg.take(200), Toast.LENGTH_LONG).show() }
}
```

> `MainActivity.onCreate`에서 **`downloads.start()`를 한 번** 부른다(스위퍼 가동). API 24~28은 `saf()`로 넘어가고, 실제 삭제는 **SAF 콜백 안에서** 한다(§R2 · 설계 §7.3.2).
>
> **R2 — SAF 3규칙(코드로 강제)**: ① SAF 경로에서는 `finally { tx.file.delete() }`를 **쓰지 않는다**(대화상자 전에 원본이 사라지는 버그). ② `pendingSaf`는 **1건만** 유지하고 두 번째는 토스트로 거절(덮어쓰면 첫 파일이 샌다). ③ 파일마다 MIME이 다르므로 `ActivityResultContracts.CreateDocument(mime)`(MIME 고정) 대신 **`Intent(ACTION_CREATE_DOCUMENT)`를 직접 만들어 `StartActivityForResult` 계약으로 실행**한다 — **둘 중 하나만** 쓰고 문서·코드가 같은 쪽을 가리킨다.

`MainActivity`의 SAF 수신부(위 `saf()`가 부르는 쪽 — **소유권을 받는 곳**)
```kotlin
private data class PendingSaf(val file: File, val name: String, val mime: String)
private var pendingSaf: PendingSaf? = null
private var safBusy = false

/* Intent(ACTION_CREATE_DOCUMENT) 직접 생성 — CreateDocument(mime)는 MIME을 생성자에서 고정하므로 쓰지 않는다(R2) */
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
        toast("저장 실패: ${e.message}")                 // 절대 밖으로 던지지 않는다
    } finally {
        p.file.delete()                               // ★ 성공·취소·실패 **콜백 안에서** 회수(대화상자 전 삭제 금지)
    }
}

fun requestSafSave(file: File, name: String, mime: String): Boolean {
    if (safBusy) return false                         // pendingSaf 1건 제한(R2)
    safBusy = true; pendingSaf = PendingSaf(file, name, mime)
    val i = Intent(Intent.ACTION_CREATE_DOCUMENT)
        .addCategory(Intent.CATEGORY_OPENABLE)
        .setType(mime.ifBlank { "application/octet-stream" })
        .putExtra(Intent.EXTRA_TITLE, name)
    runOnUiThread {                                   // launcher는 UI 스레드에서 launch한다
        try { createDoc.launch(i) }
        catch (e: Exception) {                        // ActivityNotFound 등 — 여기서 임시 파일을 회수
            pendingSaf = null; safBusy = false; file.delete()
            Toast.makeText(this, "저장 대화상자를 열 수 없습니다", Toast.LENGTH_LONG).show()
        }
    }
    return true
}

/* 대화상자가 열린 상태로 Activity가 죽으면 임시 파일이 남는다 */
override fun onDestroy() { pendingSaf?.file?.delete(); pendingSaf = null; super.onDestroy() }
```

`ShellChromeClient.kt`
```kotlin
override fun onJsAlert(v: WebView, url: String?, msg: String?, result: JsResult): Boolean {
    MaterialAlertDialogBuilder(act).setMessage(msg).setPositiveButton("확인") { _, _ -> result.confirm() }
        .setCancelable(false).setOnCancelListener { result.cancel() }.show()
    return true
}
override fun onJsConfirm(...) = ... setNegativeButton("취소") { _,_-> result.cancel() } ...
override fun onJsPrompt(v, url, msg, default, result): Boolean {
    val input = EditText(act).apply { setText(default ?: ""); setSelectAllOnFocus(true) }
    MaterialAlertDialogBuilder(act).setMessage(msg).setView(input)
        .setPositiveButton("확인") { _, _ -> result.confirm(input.text.toString()) }
        .setNegativeButton("취소") { _, _ -> result.cancel() }.show()
    return true
}
override fun onShowFileChooser(v: WebView, cb: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
    fileCb = cb
    return launchFileChooser(params)     // M3: acceptTypes·isMultiple·capture·취소 처리(설계 §7.4)
}
```

**M3 — 파일 선택기 규칙(취소 처리를 빼먹으면 input이 영구히 죽는다)**

| 항목 | 규칙 |
|---|---|
| `acceptTypes` | MIME 배열만 쓴다(`.pdf` 같은 확장자 항목은 거른다). 전부 걸려지면 `*/*` |
| 다중 선택 | `params.mode == MODE_OPEN_MULTIPLE` → `OpenMultipleDocuments`, 아니면 `OpenDocument` |
| `capture` | `isCaptureEnabled` + `image/*` → `cacheDir/capture/cap_<nano>.jpg` 파일을 만들고 **`FileProvider.getUriForFile(act, act.packageName + ".c2a.fileprovider", f)`** 로 `content://` URI를 `EXTRA_OUTPUT`에 넣는다 + `FLAG_GRANT_WRITE_URI_PERMISSION`(읽기 필요하면 READ도). 카메라 앱이 없으면 **파일 선택기로 폴백**. 성공 전달 파일은 즉시 삭제하지 않고 최대 24시간 lease로 보존하며, WebView가 FileProvider URI를 읽을 때 갱신한다. 취소·빈 파일·전달 실패는 즉시 삭제하고, 앱 진입·다음 촬영·lease 만료 시 관리 파일만 회수한다(소유자 승인, 설계 §7.3.3) |
| 취소 | **`filePathCallback?.onReceiveValue(null)` 필수** — 반드시 호출하고 `fileCb = null`. 안 하면 그 input이 죽는다 |
| launcher 등록 | `MainActivity`의 프로퍼티 초기화(ActivityResult는 Activity만 등록 가능). `ShellChromeClient`는 람다만 호출 |
| 반환 | `arrayOf(uri)`(content://). 영속 URI 권한은 주지 않는다. URI 읽기 완료 콜백이 없으므로 앱 캐시에 최대 24시간 lease를 두고 FileProvider가 실제로 읽을 때 만료를 갱신한다(설계 §7.3.3) |

`MainActivity` 뒤로가기
```kotlin
onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
    override fun handleOnBackPressed() {
        web.evaluateJavascript("(window.__c2a && window.__c2a._back()) === true") { res ->
            if (res == "true") return@evaluateJavascript
            if (web.canGoBack()) { web.goBack(); return@evaluateJavascript }
            val now = SystemClock.uptimeMillis()
            if (now - lastBackAt < 2000) finish()
            else { lastBackAt = now; Toast.makeText(this@MainActivity, "한 번 더 누르면 종료됩니다", Toast.LENGTH_SHORT).show() }
        }
    }
})
// 최초 로드 완료 후 clearHistory 1회는 **AssetClient.onPageFinished**(P0-2)에서 한다 — 여기 MainActivity에 쓰지 않는다
```

**검증**
```bash
adb shell rm -rf /sdcard/Download/c2a
# 05 픽스처에서 CSV 내보내기 버튼 실행 후
adb shell ls -l /sdcard/Download/c2a
adb shell content query --uri content://media/external/downloads --projection _display_name:is_pending:mime_type \
  | grep -i c2a
adb shell am start -a android.intent.action.VIEW -d "content://media/external/downloads" # 파일 앱 열림
```

**Gate G0-4**
- [ ] `alert` → Material 다이얼로그, 확인 시 페이지의 콜백이 **한 번만** 실행(중복 호출 없음)
- [ ] `confirm` → 확인/취소가 각각 `true`/`false`로 전달
- [ ] `prompt` → 입력값이 반환되고 취소 시 `null`
- [ ] `blob:` CSV 저장 → `Downloads/c2a/<name>` 생성, **크기 일치**, 파일 앱에서 열림
- [ ] `content query`에서 `is_pending=0` (**0바이트/pending 항목 없음**)
- [ ] 5MB blob(합성) 저장 성공(조각 전송 경계 확인)
- [ ] 같은 이름 2건을 **동시에** 저장해도 파일이 섞이지 않는다(transferId, M2)
- [ ] 100MB 초과 blob → "100MB 초과" 토스트로 거절되고 임시 파일이 남지 않는다
- [ ] `isLast` 없는 전송을 60초 뒤 abort하면 cacheDir에 `dl_*` 파일이 남지 않는다(M2)
- [ ] **취소 순서(R)**: 전송 중 `abortSave`를 부르면 **큐에 이미 들어간 조각이 publish하지 않는다**(부분 파일이 Downloads에 나타나지 않음)
- [ ] **transferId 문자셋(R)**: `transferId`에 `../x`·`a/b`·64자 등을 넣으면 브리지가 **조용히 거절**(cacheDir 밖에 파일이 생기지 않음)
- [ ] **SAF(R2)**: API 24~28 에뮬레이터에서 저장 → **대화상자가 뜬 뒤에도 cacheDir에 `dl_*`가 남아 있고**, 폴더를 고르면 저장되고 **콜백 뒤에는 사라진다**. 취소해도 사라진다
- [ ] **SAF(R2)**: 대화상자를 열어 둔 채 두 번째 저장을 요청하면 "저장 중입니다" 토스트로 **거절**되고 첫 번째 파일은 그대로 저장된다
- [ ] **publish 실패(R)**: 저장 공간을 인위적으로 채운 뒤(또는 권한 오류) 저장 → **앱이 죽지 않고** 토스트로 실패를 알린다
- [ ] `<input type=file>` → 시스템 파일 선택기 → 선택 결과가 페이지에 전달
- [ ] `<input type=file accept="image/*">`에서 **이미지 위주 선택기**가 뜨고, 취소 후 **다시 누르면 또 열린다**(M3 — `onReceiveValue(null)` 누락 여부)
- [ ] 카메라 capture 성공 파일은 WebView URI 소비 전에 삭제되지 않고, 실제 FileProvider 읽기 때 24시간 lease가 갱신된다. 만료·앱 재진입·다음 촬영 회수는 `cap_<숫자>.jpg` 관리 파일만 대상으로 하며, 취소·빈 파일·전달 실패는 즉시 삭제된다(소유자 승인, 설계 §7.3.3)
- [ ] `multiple` input에서 여러 파일이 전달된다(M3)
- [ ] `<a download>`(blob) 가로채기 동작, 원격 http 링크는 시스템 다운로드로
- [ ] 뒤로가기: 모달 열림 → 모달 닫힘 / 히스토리 → 뒤로 / 루트 → 토스트 → 2초 내 두 번 → 종료
- [ ] `about:blank` 히스토리 없음(첫 화면에서 뒤로가기 1회에 바로 토스트)
- [ ] 텍스트 선택/터치 하이라이트로 파랗게 잡히지 않음(단, `<p>`·`<pre>`는 선택 가능)
- [ ] 복사 버튼 → 클립보드에 실제로 들어감(`adb shell cmd clipboard` 또는 붙여넣기로 확인)

**함정**
1. `@JavascriptInterface`는 **모든 프레임**에 노출된다(설계 §7.4). `web.url`을 브리지 스레드에서 읽지 말고 `onPageStarted`에서 `@Volatile` 플래그로 유지한다.
2. `IS_PENDING` 순서를 뒤집으면 다운로드 앱에 **0바이트 항목**이 남는다(확정 ⑥의 이유).
3. 같은 파일을 이름별로 구분하지 않고 단일 스트림을 쓰면 **동시 저장 시 섞인다**.
4. base64 조각은 48KB(raw)→64KB(문자열)로 유지. 키우면 바인더 한도에서 조용히 실패한다.
5. `Base64.decode`는 개행을 허용하지만 `DEFAULT` 플래그 동작을 바꾸지 말 것(`NO_WRAP` 혼용 금지).
6. `result.confirm()`을 두 번 부르면 `IllegalStateException` — 다이얼로그 dismiss 리스너와 버튼 리스너가 겹치지 않게 한 곳에서만.
7. `evaluateJavascript`의 결과는 **JSON 문자열**이다(`"true"`, `true` 아님). 비교를 문자열로 한다.
8. **SAF 대화상자는 비동기**다. `finally { file.delete() }`를 저장 요청 **바로 뒤**에 두면 사용자가 폴더를 고를 때 원본이 없다 — 삭제는 **콜백 안**에서만(R2).
9. `pendingSaf`를 확인 없이 덮어쓰면 첫 번째 파일이 영원히 사라진다(콜백이 두 번째만 본다) — 1건 제한 필수(R2).

---

### P0-5 · 템플릿 베이킹 + 실기 APK 검증 (`⚑` 전부)

**목적**: 위 4개 스텝의 결과를 **서명 없는 `template/template.apk` + 계약 파일 `template/manifest.json`**으로 고정하고, 설계 §11의 `⚑` 항목을 폰에서 전부 확인한다.

**선행**: G0-2, G0-3, G0-4

**파일**
```
tools/bake_template.py     (신규)
tools/verify_template.py   (신규)
template/template.apk      (산출, 커밋)
template/manifest.json     (산출, 커밋)
docs/device-test-log.md    (신규)
tools/device_smoke.sh      (신규: 설치/실행/로그 수집 자동화)
```

**스펙** — `bake_template.py` 단계(순서 고정)
1. `./shell/gradlew -p shell :app:assembleRelease` (실패 시 exit 3, stderr 그대로)
2. `app-release-unsigned.apk` 복사
3. **서명 잔재 제거**: `META-INF/MANIFEST.MF`, `META-INF/*.SF`, `*.RSA`, `*.DSA`, `*.EC` 삭제
4. `resources.arsc` **STORED** 확인(아니면 exit 3 / `E0404`)
5. 엔트리 레이아웃 검증(아래 목록) → 불일치 시 `E0405`
6. `template/manifest.json` 작성:
```json
{
  "schema": 1,
  "builtAt": "2026-12-12T13:00:00+09:00",
  "sha256": "…",
  "bytes": 1512345,
  "packageTemplate": "app.c2a.k3f9x2m8q1",
  "entries": [
    { "name": "AndroidManifest.xml", "method": "deflate", "size": 5120, "csize": 2100, "offset": 0 },
    { "name": "resources.arsc", "method": "stored", "align4": true, "size": 812345, "offset": 0 }
  ],
  "contract": {
    "manifest": "AndroidManifest.xml",
    "assetsEntry": "assets/index.html",
    "configEntry": "assets/c2a_config.json",
    "adaptiveXml": "res/mipmap-anydpi-v26/ic_launcher.xml",
    "iconForeground": ["res/mipmap-mdpi-v4/ic_launcher_foreground.png", "…"],
    "iconBackground": ["…"],
    "iconLegacy": ["res/mipmap-mdpi-v4/ic_launcher.png", "… 5장(48/72/96/144/192에 해당하는 밀도)"],
    "dexContains": ["app/c2a/k3f9x2m8q1/MainActivity"]
  }
}
```
> **`contract`의 실제 문자열은 소스 경로가 아니라 "APK 안에서 관찰된 이름"**이다(P0-1 Gate 7번). 리패커는 이 값만 믿는다.

**실기 검증 절차**
```bash
python tools/bake_template.py
python tools/verify_template.py template/template.apk          # OK/FAIL 표 (apk_entrytool은 P0-1에서 생성됨)

# P0 단독 검증용 임시 서명(개발 키) — P1-5의 HKDF 키와 무관
keytool -genkeypair -keystore dev.p12 -storetype PKCS12 -alias dev \
  -keyalg EC -groupname secp256r1 -validity 36500 -storepass devpass -keypass devpass \
  -dname "CN=c2a-dev"
$ANDROID_HOME/build-tools/36.0.0/apksigner sign --ks dev.p12 --ks-type PKCS12 \
  --ks-pass pass:devpass --key-pass pass:devpass \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --min-sdk-version 24 --out /tmp/template-signed.apk template/template.apk
adb install -r /tmp/template-signed.apk

# 패키지 값을 바꾼 사본이 실행되는지 — **활동 클래스 해석 확인(부분)**, B5
#   ★ 정상 경로: **`applicationId`만** 임시로 app.c2a.zz9zz9zz9z 로 바꿔 빌드 → 서명 → 기존 앱과 나란히 설치
#     (`namespace`는 18자 그대로 둔다 — 바꾸면 소스 패키지·R 클래스 위치가 어긋나 컴파일이 깨진다)
#   ※ 이건 재빌드 산출물이라 패키지명이 한쪽으로 맞춰지므로 `manifest package ≠ arsc package`의 증거가 아니다.
#     그 판정은 G1-4(리패킹 산출물)에서만 한다. 여기선 클래스 해석만 본다.
adb shell pm list packages | grep app.c2a
```

**`docs/device-test-log.md` 형식**(빈칸 채우기)
| # | 기기/Android/WebView | `⚑` 항목 | 결과 | 증적(파일/링크) | 비고 |
|---|---|---|---|---|---|
| 1 | Galaxy S24 / 16 / 150.x | ESM+import map | PASS | logcat.txt | |
| … | | | | | |

**Gate G0-5** — 설계 §11 P0의 **13개 `⚑` 전부** + 추가 2개
- [ ] `WebViewAssetLoader` 로드(file:// 아님)
- [ ] ESM + import map 동작
- [ ] `localStorage` **앱 강제종료 후에도** 남음(`adb shell am force-stop` → 재실행)
- [ ] `canvas.getImageData()` 예외 없음
- [ ] 노치 기기에서 상단 미가림(`safe=pad`)
- [ ] `alert/confirm/prompt` → Material 다이얼로그
- [ ] `blob:` → `Downloads/c2a/` 생성 + 열기
- [ ] `<input type=file>` → 선택기
- [ ] 뒤로가기 3단(모달→히스토리→2회 종료)
- [ ] 다크 모드 반영
- [ ] **B4 — `--zoom free`(기본)**: 픽스처 03/04에서 **핀치 줌이 실제로 되고**, 확대/축소 **버튼 티가 없다**(`setDisplayZoomControls(false)`). `--zoom lock`으로 다시 빌드하면 핀치 줌이 **안 된다**(viewport `maximum-scale=1` + `setSupportZoom(false)` 이중 방어)
- [ ] **B4 — `--dark off`**: 밝은 배경 페이지를 시스템 다크에서 열었을 때 **알고리즘 다크닝이 꺼져** 반전되지 않는다(`auto`로 다시 빌드하면 반전된다). 두 빌드의 `c2a_config.json` `dark` 값도 대조
- [ ] 첫 프레임 흰 깜빡임 없음
- [ ] 텍스트 선택/터치 하이라이트 "웹 티" 없음
- [ ] `resources.arsc` STORED
- [ ] **패키지 값을 바꾼 사본이 실행된다 — 활동 클래스 해석 확인(부분)** (정정 1의 부분 증거, **applicationId만** 변경)
  > **B5 정정**: "패키지 2개 동시 설치"는 **재빌드 산출물**이라 패키지명이 한쪽으로 맞춰져 `manifest package ≠ arsc package` 상태를 재현하지 못한다. **`applicationId`만 바꾸는 것이 정상 경로**이고(그래야 R 클래스·소스 패키지가 살아 있다), `namespace`를 바꾸면 컴파일이 깨진다. **그 상태의 최종 판정은 G1-4**(리패킹 산출물)다. 여기서는 "applicationId를 바꾼 APK가 실행된다"만 본다.
- [ ] **B1**: API 24/25 에뮬레이터에서 런처 아이콘이 **우리 레거시 PNG**(기본 아이콘 아님), API 26+ 폰에서는 적응형 아이콘
- [ ] `verify_template.py` OK(`contract` 채집 완료)

**함정**
1. 템플릿을 **서명하면 안 된다**. 서명된 템플릿에 `apksigner sign`을 다시 하면 v2 블록이 중복되어 실패한다.
2. APK 안 `assets/index.html`은 **더미라도 반드시 존재**해야 한다(리패커가 "교체"로 동작하지 "추가"로 동작하지 않게).
3. `bake`는 `shell/`만 건드리고 `cli/`를 건드리지 않는다. 반대도 마찬가지 — 이 경계가 무너지면 P1 디버깅이 지옥이 된다.
4. 패키지 사본을 만들 때는 **`applicationId`만** 바꾸는 것이 정상 경로다(필요한 것은 "설치 식별자·매니페스트 `package`"뿐이고, 그것이 리패커가 바꾸는 값이다). 반대로 **`namespace`를 바꾸면** 소스 패키지(`app/c2a/k3f9x2m8q1/**`)·R 클래스 생성 위치가 어긋나 **컴파일이 깨진다** → namespace는 템플릿에서 한 번 정하고 절대 건드리지 않는다. 단 이 검증은 "클래스 해석(부분)"까지이고, `manifest package ≠ arsc package`의 판정은 G1-4다(B5).
5. `template.apk`는 커밋한다. 대신 `sha256`을 `--dry-run`/`doctor`에서 검사해 **드리프트를 조용히 넘기지 않는다**(`E0004`).

---

## 4. P1 — CLI 변환기 `c2a build`

**P1이 끝났다는 뜻**: `c2a build fixtures/01-tailwind-static.html --name "습관 트래커" --emoji 🧪` 한 줄로 폰에 설치 가능한 APK가 나오고, 같은 이름으로 다시 빌드하면 **업데이트 설치(데이터 유지)**가 되며, 잘못된 입력 4종이 각각 **명확한 코드**로 실패한다.
**P1 예산 목표**: 서명 포함 **1.5초 이내**(경로 C). 경로 D 스파이크 결과가 좋으면 0.4초 이하.

---

### P1-0 · CLI 뼈대 · `doctor` · 상태 파일 (모든 스텝의 토대)

**목적**: 어떤 실패든 **에러 코드 + 다음 행동**으로 끝나는 실행 골격. 이후 모든 스텝은 이 골격에 함수 하나씩 끼우는 일이 된다.

**선행**: G0-5

**입출력**: (입력) 서브커맨드 인자·환경변수 → (출력) stdout 사람용/NDJSON, `$C2A_HOME/state/<pkg>.json`, 종료 코드

**파일**
```
pyproject.toml            (신규)
cli/c2a/__init__.py       (신규, __version__)
cli/c2a/__main__.py       (신규)
cli/c2a/cli.py            (신규)
cli/c2a/errors.py         (신규)
cli/c2a/state.py          (신규)
cli/c2a/doctor.py         (신규)
cli/c2a/report.py         (신규)
cli/c2a/paths.py          (신규 — **B6**: template/fonts/manifest 탐색 단일 출처)
tools/env_check.py        (신규, doctor의 SDK 이전 버전)
tests/test_state.py       (신규)
```

**스펙**

`pyproject.toml` — **패키징이 실제로 깨지지 않게(B6)**
```toml
[build-system]
requires = ["setuptools>=69", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "c2a"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["Pillow>=10", "cryptography>=42"]

[project.optional-dependencies]
dev = ["pytest>=8", "ruff"]
web = ["fastapi>=0.110", "uvicorn>=0.29", "python-multipart"]

[project.scripts]
c2a = "c2a.cli:main"

# ★ 소스 레이아웃: cli/c2a/ → import c2a
[tool.setuptools]
package-dir = { "" = "cli" }
include-package-data = true

[tool.setuptools.packages.find]
where = ["cli"]
include = ["c2a*"]

# ★ 패키지에 딸리는 비-Python 자산 (없으면 pip 설치 후 글꼴/템플릿을 못 찾는다)
[tool.setuptools.package-data]
"c2a" = ["icon/fonts/*.ttf", "icon/fonts/LICENSE*", "templates/*.apk", "templates/*.json", "web/static/*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = ["device: 실기 필요(기본 skip)"]
```

`cli/c2a/paths.py` — **자산 탐색은 이 파일 하나** (B6: "저장소 루트에서만 동작하는 구조"를 없앤다)
```python
from importlib.resources import files as _files

def pkg_root() -> Path:
    return Path(_files("c2a"))

def repo_root() -> Path:
    # cli/c2a/paths.py → cli → <repo>
    return Path(__file__).resolve().parents[2]

def resource(*parts: str) -> Path:
    """패키지 동봉 자산. editable 설치면 소스 경로가 그대로 나온다."""
    return pkg_root().joinpath(*parts)

def template_apk() -> Path:
    """우선순위 고정: C2A_TEMPLATE > repo template/ > 패키지 동봉. 없으면 E0003."""
    env = os.environ.get("C2A_TEMPLATE")
    for cand in filter(None, [
        Path(env) if env else None,
        repo_root() / "template" / "template.apk",
        resource("templates", "template.apk"),
    ]):
        if cand.is_file():
            return cand
    raise C2AError("E0003", "템플릿 APK가 없습니다", "python tools/bake_template.py")

def template_manifest() -> Path:
    """★ 템플릿 **계약 파일**(manifest.json) 탐색 — APK의 **형제**가 정본이다.
    우선순위: C2A_TEMPLATE_MANIFEST > template_apk()와 같은 디렉터리의 manifest.json > 패키지 동봉 templates/manifest.json.
    APK와 manifest가 서로 다른 곳에서 오면 엔트리 표가 어긋나므로, 반드시 **APK를 찾은 디렉터리**를 먼저 본다(E0003).
    """
    env = os.environ.get("C2A_TEMPLATE_MANIFEST")
    cands = filter(None, [
        Path(env) if env else None,
        template_apk().parent / "manifest.json",
        resource("templates", "manifest.json"),
    ])
    for cand in cands:
        if cand.is_file():
            return cand
    raise C2AError("E0003", "템플릿 manifest.json이 없습니다", "python tools/bake_template.py")
```

- **P1의 지원 범위는 `pip install -e .`(리포 체크아웃)이다.** wheel 배포는 P1.5다. 그래도 탐색 순서를 코드로 고정해 둔다 — P1.5에서는 `cli/c2a/templates/`에 파일을 넣고 `package-data`로 끝난다.
- 글꼴은 **패키지 내부**(`cli/c2a/icon/fonts/`)에 두고 항상 `resource("icon", "fonts", ...)`로만 잡는다. `cwd` 기준 상대경로 금지.

`errors.py` — **종료 코드는 표가 결정한다**(스니펫과 표의 불일치를 없앤다, M6)
```python
EXIT_BY_PREFIX = {"E00": 2, "E01": 1, "E02": 1, "E03": 1, "E04": 3, "E05": 3, "E06": 3, "E07": 1}
EXIT_OVERRIDE  = {"E0506": 4}      # verify 실패만 4

class C2AError(Exception):
    def __init__(self, code: str, msg: str, hint: str = "", exit_code: int | None = None):
        super().__init__(msg)
        self.code, self.msg, self.hint = code, msg, hint
        base = EXIT_OVERRIDE.get(code) or EXIT_BY_PREFIX.get(code[:3], 1)
        self.exit_code = exit_code if exit_code is not None else base
```

> 테스트로 고정: 모든 에러 코드를 표에서 하나씩 생성해 `E00→2, E01/E02/E03→1, E04/E05→3, E0506→4`를 확인한다(`tests/test_errors.py`).

`state.py` — 규칙 5개 (경로 단일화: B6, Windows 보호: B10, lost update: **B12**)
1. `C2A_HOME` 환경변수 > `~/.c2a`. 경로는 `Path.resolve()`. **저장소 내부 `.c2a/`는 만들지 않는다.**
2. `master.key`: 없으면 `os.urandom(32)` 생성. POSIX는 `os.open(..., 0o600)`, **Windows는 `icacls <file> /inheritance:r /grant:r "%USERNAME%:(R,W)"`** (실패하면 경고만 — 빌드는 막지 않는다). `p12`도 같은 함수로 보호한다. **`(R,W)`를 한 인자로 준다** — `:R`·`:W`를 따로 주면 두 번째 `grant:r`이 첫 ACE를 **교체해 쓰기 전용** ACE만 남김(R5).
3. **상태는 패키지별 파일**(`$C2A_HOME/state/<pkg>.json`)이다(B12 확정). 전역 `state.json` 하나를 읽고-쓰면 **다른 패키지** 동시 빌드끼리도 lost update가 난다. 각 파일은 **원자적 교체**(`tmp` → `os.replace`) + `.bak` 백업, 잘린 파일은 `load(pkg)`에서 복구한다. 전역 값은 `state/_meta.json`(schemaVersion, createdAt)뿐이다.
   - 마이그레이션: 예전 `$C2A_HOME/state.json`이 있으면 첫 실행에 항목을 `state/<pkg>.json`으로 **나누어 쓴 뒤** 원본을 `state.json.migrated`로 이름 바꾼다(삭제하지 않는다).
   - `c2a state --list`는 `state/*.json`을 스캔해 표를 만든다(전역 인덱스를 두지 않는다 — 인덱스도 결국 경합 지점이다).
4. 같은 패키지의 **동시 쓰기**는 P2에서 `locks/<pkg>.lock`으로 직렬화한다(P1은 단일 사용자 CLI 전제). 파일 분할과 잠금은 **대체가 아니라 보완**이다.
5. `keys/<pkg>.p12`는 **지우면 업데이트 불가**(E0503). `state --rotate-key <pkg>`만 명시적 회전이고, 그때도 경고 2회. `state --forget <pkg>`도 경고 2회(그 패키지 파일만 지운다).

```python
def load(pkg: str) -> dict: ...                  # state/<pkg>.json, 없으면 {}
def save(pkg: str, st: dict) -> None: ...        # 원자적 교체 + .bak
def bump(pkg: str, name: str) -> int:            # versionCode +1 반환(그 패키지 파일만 잡금)
def cert_sha(pkg: str) -> str | None: ...
def list_pkgs() -> list[str]: ...                # state/*.json 스캔
```

`doctor.py` 점검표(전부 검사, 실패는 모아서 출력)
| 점검 | 방법 | 실패 코드 |
|---|---|---|
| Python ≥ 3.11 | `sys.version_info` | E0002 |
| Pillow / cryptography | import | E0005 |
| `java -version` ≥ 17 | 정규식 파싱 | E0001/E0002 |
| `apksigner` | `--version` | E0001 |
| `zipalign` | `-h` | E0001 |
| `aapt2`(선택) | `version` | 경고 |
| `adb`(선택) | `version` | 경고 |
| `esbuild`(선택) | `--version` | 경고(E0202로 강등) |
| `template/template.apk` | 존재 + sha256 == manifest (탐색 순서는 `paths.template_apk()`) | E0003/E0004 |
| `template/manifest.json` | `paths.template_manifest()`로 찾힘 + `schema`/`contract` 키 존재(B6) | E0003/E0004 |
| 글꼴 | `resource("icon","fonts",...)` 존재 (`--fonts`로 상세) | E0302 |
| `ANDROID_HOME` | 경로 존재 | 경고 |

**검증**
```bash
pip install -e ".[dev]"
c2a --version
c2a doctor                 # 표 형태
c2a doctor --json          # NDJSON
python -m pytest -q
```

**Gate G1-0**
- [ ] `c2a doctor` exit 0(이 PC 기준), 없는 항목은 **경고/오류가 구분**되어 출력
- [ ] `c2a doctor`가 `template.apk` sha256 불일치를 `E0004`로 잡는다(파일 1바이트 변조로 시험)
- [ ] `state/<pkg>.json` 원자성: 쓰기 도중 SIGKILL 시뮬레이션(`state/<pkg>.json`을 잘라 놓고 `load(pkg)`) → `.bak` 복구
- [ ] **B12**: 서로 다른 두 패키지의 상태 파일이 **별개 파일**로 생기고, 한쪽 `bump`가 다른 쪽 파일을 건드리지 않는다(파일 mtime 비교)
- [ ] 예전 `state.json`을 놓으면 `state/<pkg>.json`들이 생기고 원본은 `state.json.migrated`로 남는다(삭제 아님)
- [ ] `paths.template_manifest()`가 `template.apk`의 **형제** manifest.json을 고른다(APK를 다른 디렉터리로 옮겨도 동일)
- [ ] `master.key`가 0600(리눅스/mac)이며 두 번째 실행에서 **재생성되지 않는다**

**함정**: Windows에는 `fcntl`이 없다. 파일 잠금 없이 **원자적 교체**만으로 간다(단일 사용자 CLI 전제). 동시 실행이 필요해지면 그때 `msvcrt.locking`을 붙인다.

---

### P1-1 · HTML 분석기 (`c2a inspect`)

**목적**: 빌드 전에 "이 HTML이 무엇인지"를 **데이터로** 만든다. 패처는 이 데이터만 보고 분기하며, 추측하지 않는다.

**선행**: G1-0

**파일**: `cli/c2a/analyze.py`, `tests/test_analyze.py`, `fixtures/expected/*.analysis.json`

**입출력**
- 입력: HTML 바이트(+ `--encoding`), 옵션
- 출력: `Analysis` dataclass → `analysis.json` + `report.warnings`

```python
@dataclass
class Analysis:
    bytes: int; sha256: str; title: str | None
    has_html: bool; has_body: bool
    jsx: JsxInfo; react: ReactInfo
    hosts: list[str]; cleartext: list[str]; relative_refs: list[str]
    canvas_only: list[str]; fixed_width: list[str]
    media: bool; file_input: bool; service_worker: bool
    storage: bool; downloads: bool; alerts: bool
    big_data_uri: bool; module_script: bool; importmap: bool
```

**탐지 규칙(구현 계약)**

| 키 | 방법 | 임계/조건 | 결과 |
|---|---|---|---|
| `has_html` | `re.search(r"<html[\s>]", s, re.I)` 또는 `<body` | 없으면 | **E0104** |
| 인코딩 | `bytes.decode("utf-8")` 실패 시 `charset-normalizer` 없이 BOM/`meta charset` 추정 | 실패 | **E0102** |
| 바이너리 | `b"\x00" in raw` | | **E0107** |
| 크기 | `len(raw)` | > 30MB | **E0105** |
| `relative_refs` | **M8**: `src`/`href`/`srcset`/`<source src>`/`<object data>`/CSS `url()`/`fetch('…')`/`new Worker('…')`/`import('…')`의 상대 참조 → 아래 **(1)**. 확장자는 **가리지 않는다**(이미지·json 포함) | 1개 이상 | **E0106**(기본) / `--allow-multifile`이면 경고 |
| `hosts` | `https?://([^/"'\s>]+)` | 화이트리스트 제외 | `offline.hosts` |
| `cleartext` | `http://` | | 경고 `CLEARTEXT_CDN` |
| `jsx.found` | ① `<script[^>]+type=["']text/(babel\|jsx)` ② `babel(\.min)?\.js` ③ 인라인 스크립트에 `/<[A-Z][\w.]*[\s/>]/` **그리고** (`React`\|`return\s*\(`) | ①/②=high, ③=medium | `jsx` |
| `react.global` | `React.createElement\|ReactDOM.createRoot` 있고 `<script src=`로 react를 안 불러옴 | | **B9 A안**: 기본은 주입(`REACT_RUNTIME_INJECTED`), `--react off`면 `NEEDS_RUNTIME`, `--strict-runtime`이면 `E0205` |
| `react.version_declared` | `react@19`/`react-dom@19` 문자열 또는 React 19 전용 API(`use(`·`useOptimistic`) | | `REACT_19_API_ON_18` 경고(UMD 18과 불일치) |
| `react.bare` | `from\s+["'](react\|react-dom)` | | import map 필요 |
| `canvas_only` | `window\.gemini\|generativelanguage\.googleapis\|ai\.google\.dev` | | 경고 `CANVAS_ONLY_API` |
| `fixed_width` | **M8**: `(min-)?width:\s*(\d{3,})px` · Tailwind `w-\[(\d{3,})px\]`/`min-w-\[(\d{3,})px\]` · `.container{max-width:Npx}`에서 **N≥1024px인 경우만**. **일반 `max-width`와 `.container` 100–1023px은 제외**(상한은 넘침 원인이 아니다 — 오탐) | 값 큰 순 top5 | 경고 `WIDE_LAYOUT` |
| `media` | `<video\|<audio` | | 경고 `MEDIA_NO_SEEK` |
| `file_input` | `type=["']file` | | info |
| `storage` | `localStorage\|indexedDB\|sessionStorage` | | info(Artifacts면 오히려 증가) |
| `service_worker` | `serviceWorker\|new\s+Worker\(` | | 경고(자산 도메인 SW 동작 확인 필요) |
| `downloads` | `<a download>` 속성 → 아래 **(2)** | | info |
| `alerts` | `\b(alert\|confirm\|prompt)\s*\(` | | info |
| `big_data_uri` | `data:[^"']{100000,}` | | 경고 `BIG_DATA_URI` |
| `module_script` | `<script[^>]+type=["']module` | | info |
| `importmap` | `type=["']importmap` | | info |

```python
# (1) M8: 상대 참조 — 스킴/프로토콜상대/data:/# 이 아닌 것 전부, 확장자 무관
REF = re.compile(r'''(?:\b(?:src|href|data)=|\bsrcset=|url\(|fetch\(|Worker\(|import\()\s*["']?([^"')\s,]+)''', re.I)
REL = lambda s: not re.match(r'^([a-z][a-z0-9+.-]*:|//|#|data:)', s, re.I)
# (2) download 속성 앵커
DL  = re.compile(r'''<a\b[^>]*\bdownload(?:\s*=|\s|>)''', re.I)
```

**테스트 케이스**
| 입력 | 기대 |
|---|---|
| `fixtures/01…06` | `expected/*.analysis.json`과 **정확히 일치**(스냅샷) |
| `bad/01-no-html` | `E0104`, exit 1 |
| `bad/02-multifile` | `E0106`, 메시지에 `./app.js` 포함 |
| `bad/03-huge` | `E0105` |
| `bad/04-mojibake` | `E0102` 또는 `E0107` |

**Gate G1-1**
- [ ] `c2a inspect fixtures/02-react-jsx-babel.html --json`에서 `jsx.found=true, confidence=high, babelCdn=true`, `react.bare` 여부가 실제 코드와 일치
- [ ] `c2a inspect fixtures/06-react-global-no-runtime.html --json`에서 `react.global=true`이고 "React 스크립트 있음"이 **false**
- [ ] **M8**: 상대 **이미지**(`<img src="./logo.png">`), `srcset`, CSS `url(./bg.png)`, `fetch('./data.json')`가 `relative_refs`에 잡힌다
- [ ] **M8**: 일반 `max-width:1200px`와 `.container` `max-width:100–1023px`에서는 `WIDE_LAYOUT`이 나오지 않고, `.container max-width:1024px`부터 검출된다
- [ ] 6종 스냅샷 테스트 통과(P0용 01~05 + P1 전용 06 — `06`은 `react.global=true`만 확인)
- [ ] 불량 4종이 각각 다른 코드로 실패(모두 같은 코드면 규칙이 죽은 것)
- [ ] 분석 시간 < 50ms(1.4MB 기준)

**함정**
1. 정규식으로 HTML을 "파싱"하면 `<script>` 안의 문자열에 속는다 → **`html.parser`로 태그 경계를 먼저 얻고**, 스크립트 본문만 따로 정규식 처리.
2. `<script type=module>` **본문의 정적 `import './x.js'`**는 브라우저가 로드하는 ESM 그래프이므로 `E0106`(빌드 중단)이 아니라 **`relative_refs`에 기록 + 경고**로 남긴다(M8과 충돌하지 않게). 반면 `src=`/`href=`/`srcset=`/`url()`/`fetch()`/`import()`/`Worker()`로 걸린 상대 참조는 **확장자와 무관하게** `relative_refs`이며 기본이 `E0106`이다. **"상대 `.js`는 `src=`만 본다"는 옛 문장은 폐기**(M8 위반).
3. 픽스처 6종은 **실제 Canvas/Artifacts 산출물 형태**를 흉내 내야 한다(React 전역, Tailwind CDN, 인라인 JSX). 예쁜 샘플 페이지를 넣으면 탐지기가 거짓 통과한다.

---

### P1-2 · HTML 패처 (`patch_html`) — viewport · 블록 주입 · `--selectable` · JSX 사전 트랜스파일 · import map · `c2a_config.json`

**목적**: 원본을 **삭제·재작성하지 않고** `<head>` 끝에 "우리 블록" 하나를 넣고, JSX를 미리 JS로 바꿔 넣는다. 같은 입력은 **바이트 동일**하게 나온다(멱등).

**선행**: G1-1

**파일**: `cli/c2a/patch.py`, `cli/c2a/patch/{html,assets,jsx,importmap,theme}.py`, `tests/test_patch_html.py`, `tests/test_jsx.py`

**처리 순서(이 순서가 계약)**
```
1  디코드·검증(BOM 제거, <html> 보장)                      → E0102/E0104
2  기존 c2a 블록 제거(id 기준: c2a-base/c2a-prelude/c2a-select/c2a-importmap/**c2a-react/c2a-react-dom**)
3  JSX 사전 트랜스파일(블록별)                              → E0201/E0202
4  React 런타임 주입/검사(B9 A안)                           → E0205 / REACT_RUNTIME_INJECTED
5  viewport upsert(중복 제거 → 1개)
6  import map **upsert(기존 맵 병합)** — 모듈 스크립트보다 "앞"
7  c2a 기본 블록 주입(<head> 끝)
8  --selectable/--select-scope → #c2a-select 주입
9  theme 추출(meta → body 배경 → #FFFFFF)
10 c2a_config.json 생성
11 report.json 작성
```

**3단계: JSX 사전 트랜스파일 (확정 ⑤)**

- 대상: `<script type="text/babel">…</script>`, `<script type="text/jsx">…</script>`
- 원칙: **원본 JSX는 폰에 내려보내지 않는다.** 폰에서는 이미 JS다.
- 명령(블록 1개당 1회, stdin 사용)
```bash
esbuild --loader=jsx --jsx=transform --jsx-factory=React.createElement \
        --jsx-fragment=React.Fragment --target=es2020 \
        --format=<esm|iife> --sourcefile=block1.jsx \
        --log-level=warning --log-limit=5
```
  - `--format=module`은 원본에 `import/export` 또는 `data-type="module"`이 있을 때, 아니면 `iife`(전역 오염 없음).
  - `--jsx=automatic`은 쓰지 않는다(`react/jsx-runtime` import를 만들어 import map 의존을 늘린다).
- 결과 치환 규칙
  - `<script type="text/babel" data-presets="react">` → `<script id="c2a-jsx-1" type="module">` (또는 `type` 없음)
  - `data-presets`, `data-type`, `data-plugins` 속성 제거
- 쿨다운: 블록 1개 5초, 전체 15초 초과 시 `E0201`
- 실패 분기 (**"불가 시 폴백" 원칙**)
  - `--jsx auto` + esbuild: 실패한 블록이 있으면 **문서 전체를 런타임 폴백으로 전환**(원본 JSX 유지 + Babel CDN 보장) + 경고 `JSX_TRANSPILE_PARTIAL`. 빌드는 **계속**한다 — "앱이 뜨는 것"이 우선이고, 대신 리포트에 실패 블록·stderr를 남긴다
  - `--jsx runtime`: 처음부터 폴백(esbuild 호출 안 함)
  - `--jsx off`: 아무것도 안 함 + 경고(사용자가 자기가 뭘 하는지 아는 경우)
  - `--strict-jsx`: 폴백 없이 `E0201`(error)로 **빌드 중단**. 흰 화면 APK를 절대 내보내지 않아야 하는 경우
- **Babel CDN 제거**: 트랜스파일이 **전 블록 성공**했을 때만 `babel*.js` `<script src>`를 삭제한다(일부 실패 시 남겨야 한다).
- **구현 규칙**: 변환은 항상 **사본**에 한다. 폴백이 결정되면 사본을 버리고 원본 JSX 문서에 블록 주입만 해서 진행한다(부분 변환 상태로 섞이지 않게).

`jsx.py`
```python
def transpile_block(src: str, module: bool, timeout=5.0) -> str:
    p = subprocess.run([*ESBUILD, "--loader=jsx", "--jsx=transform",
                        "--jsx-factory=React.createElement", "--jsx-fragment=React.Fragment",
                        f"--target=es2020", f"--format={'esm' if module else 'iife'}",
                        "--log-level=warning", "--log-limit=5"],
                       input=src.encode(), capture_output=True, timeout=timeout)
    if p.returncode != 0:
        raise C2AError("E0201", p.stderr.decode(errors="replace").strip()[:400])
    return p.stdout.decode()
```

**4단계: React 런타임 — B9 A안(확정)**

`react.global=true`이고 React `<script src>`가 없을 때:

```html
<!-- 위치: (1) 첫 <meta charset> 직후, (2) charset이 없으면 첫 <script> 앞, (3) 둘 다 없으면 <head> 시작
     ★ <head> 끝(=c2a-base 옆)에 넣지 않는다 — head 안 인라인 스크립트가 React를 쓰면 늦다(R4)
     두 태그는 id로 멱등 교체된다. 재패치 때 c2a-react 와 c2a-react-dom을 둘 다 걷어낸다 -->
<script id="c2a-react" src="https://unpkg.com/react@18.3.1/umd/react.production.min.js" crossorigin></script>
<script id="c2a-react-dom" src="https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js" crossorigin></script>
```

**제거 목록·삽입 앵커(구현 계약, R4)**
| 항목 | 규칙 |
|---|---|
| 제거 | `<script id="c2a-react">` **그리고** `<script id="c2a-react-dom">` — **둘 다** 없앤다. 하나만 지우면 재패치마다 ReactDOM이 쌓이고, 두 번째 ReactDOM이 `ReactCurrentOwner`를 다시 초기화해 `createRoot`가 깨질 수 있다 |
| 삽입 | (1) 첫 `<meta charset=...>` **직후** → (2) 없으면 첫 `<script` **앞** → (3) 둘 다 없으면 `<head>` 시작 직후 |
| 앵커가 없음 | `<head>`를 합성(E0203 info)하고 그 안에 넣는다 |
| 멱등 | 제거 → 삽입 순서이므로 2회 패치 결과가 **바이트 동일**해야 한다(테스트) |

| 조건 | 동작 |
|---|---|
| `--react auto`/`inject` | 주입 + `report.transform.react={mode:"inject",version:"18.3.1"}` + `offline.needed=true` + `REACT_RUNTIME_INJECTED`(info) |
| `--react off` | 주입 안 함 + `NEEDS_RUNTIME`(warn) |
| `--strict` / `--strict-runtime` | `E0205`로 **빌드 중단** |
| 이미 React `<script src>` 있음 | `mode:"present"`, 아무것도 안 함 |

- **UMD는 18.3.1 고정**: React 19는 **UMD 빌드를 제거**했다(`react@19/umd/*` = 404, esm.sh 권장). 18 UMD에는 `ReactDOM.createRoot`가 있어 Canvas/Artifacts 코드가 돈다.
- **`--react-version`은 18.x만 허용한다(R4)**: `^18\.\d+\.\d+$`에 맞지 않으면 `19` 포함 **`E0207`**로 즉시 실패한다(19는 `react@19/umd/*`가 404이므로 빌드해서는 안 된다). 기본값 `18.3.1`.
- React 19 전용 API(`use(`, `useOptimistic`)나 `react@19` 문자열을 감지하면 `REACT_19_API_ON_18`(warn). `--react esm`을 주면 UMD 대신 import map + `window.React` 심(V1.5).
- 이 단계는 **JSX 트랜스파일 뒤**다(트랜스파일이 `React.createElement`를 만들기 때문) — 순서를 바꾸면 탐지가 빗나간다.

**5단계: viewport**
- 기존 `<meta name="viewport">`를 **전부 제거**하고 하나만 넣는다.
- `pad`: `width=device-width, initial-scale=1`
- `immersive`: `width=device-width, initial-scale=1, viewport-fit=cover`
- `--zoom lock`: `+ maximum-scale=1, user-scalable=no`
- `maximum-scale`은 **기본 미주입**(설계 §3.4).
- 이 단계는 React 주입(4단계)보다 **뒤**다 — 순서를 뒤집으면 head 맨 앞 viewport가 삽입 앵커 판정을 방해한다(R4).

**6단계: import map — 기존 맵이 있으면 병합(B9 후반)**

- `type="module"` 스크립트보다 **앞**에 있어야 한다(뒤면 무시됨 — `E0204` info로 이동).
- 입력에 `<script type="importmap">`가 **이미 있으면 두 번째 맵을 만들지 않는다**: JSON을 파싱해 **기존 맵에 병합**(기존 키가 이긴다)하고 `id="c2a-importmap"`를 붙인다. 파싱 실패 → **원본 그대로 두고 아무것도 안 넣는다** + `IMPORTMAP_INVALID`.
- 기본 매핑(고정 버전):
```json
{"imports":{
  "react":"https://esm.sh/react@19.0.0",
  "react-dom":"https://esm.sh/react-dom@19.0.0",
  "react-dom/client":"https://esm.sh/react-dom@19.0.0/client",
  "react/jsx-runtime":"https://esm.sh/react@19.0.0/jsx-runtime",
  "lucide-react":"https://esm.sh/lucide-react@0.544.0?external=react,react-dom",
  "recharts":"https://esm.sh/recharts@3.2.1?external=react,react-dom",
  "clsx":"https://esm.sh/clsx@2.1.1",
  "tailwind-merge":"https://esm.sh/tailwind-merge@3.3.1"
}}
```
- 그 밖의 bare specifier → `BARE_IMPORT_UNMAPPED`(warn) + `offline.needed`에 `esm.sh` 추가. `--strict-imports`면 `E0206`.
- **버전은 "고정"이 규칙이고 위 숫자는 예시**다 — P1-2에서 `curl -sI https://esm.sh/<pkg>@<ver>`가 200인지 확인한 값으로 표를 확정한다(없는 버전을 박으면 빈 화면이 된다).
- esm.sh는 네트워크 필요 → `offline.needed=true`.
- 기존 맵 병합 시에는 **사용자 맵의 버전을 존중**한다(우리 기본값을 덮어쓰지 않는다).

**7단계: 기본 블록** — 설계 §6.2를 **문자 그대로** 사용하되 아래 3가지만 구현 델타로 허용
| 델타 | 이유 |
|---|---|
| `window.__c2a.saveUrl`에 `var B = window.C2A; if (!B) return;` 가드 | 브리지 없는 브라우저 미리보기에서 조용히 실패 |
| `<a download>`의 `http(s)` URL은 브리지 대신 `location.href` 유지 | CORS로 fetch 실패하는 원격 파일 |
| prelude 뒤에 `window.__c2a.platform='android'` 한 줄 | 페이지가 네이티브 여부를 알 수 있게(P2 미리보기 구분) |

**8단계: `--selectable` (확정 ⑦)**
```css
/* --selectable all */
<style id="c2a-select">body,body *{-webkit-user-select:text;user-select:text}</style>
/* --selectable none */
<style id="c2a-select">html,body{-webkit-user-select:none;user-select:none}
input,textarea,select,[contenteditable="true"]{-webkit-user-select:text;user-select:text}</style>
/* --select-scope (반복) — auto/none 어느 쪽에도 "허용 추가" */
<style id="c2a-select">:is(.result-card,#output,pre.code){-webkit-user-select:text;user-select:text}</style>
```
- `auto` + scope 없음 → `#c2a-select`를 **넣지 않는다**(바이트 최소화).
- 기본 블록은 정책과 무관하게 **항상 동일**해야 `blockHash`가 안정적이다.

**9단계: theme 추출**
1. `<meta name="theme-color" content="…">` (여러 개면 `media` 조건 무시하고 첫 번째)
2. 없으면 `<body style="background…">`/`body{background…}`의 첫 색
3. 없으면 `--bg` → 없으면 `#FFFFFF`
4. `scheme`: 명도 0.5 기준 `dark|light`
5. `--bg`가 주어지고 추출색과 다르면 **`--bg`가 이긴다**(사용자 의도 우선), 리포트에 `source: "cli"`

**10단계: `c2a_config.json`** — §2.4 스키마. `assets/index.html`과 함께 ZIP에 들어갈 두 파일.

**멱등성·해시**
- `blockHash = sha256(정규화된 패치 블록 전체)`. 같은 옵션이면 같은 해시.
- 2회 패치 시 `strip → insert`로 결과가 **바이트 동일**해야 한다(테스트).

**Gate G1-2**
- [ ] `c2a inspect` 6종 → `transform.blockHash` 동일(2회 실행)
- [ ] **2회 패치 멱등**: 이미 패치된 파일을 다시 패치하면 결과 해시 동일
- [ ] `02-react-jsx-babel`: 출력 HTML에 `type="text/babel"` **없음**, `babel.min.js` **없음**, `React.createElement` 존재
- [ ] `02` 픽스처를 브라우저로 열었을 때 콘솔 `SyntaxError` 없음(폰 이전에 PC에서 먼저)
- [ ] esbuild를 PATH에서 숨기고 실행 → `E0202` 경고 + Babel 런타임 유지 + **빌드는 성공**(폴백 경로)
- [ ] JSX 문법 오류 주입 → 런타임 폴백 + `JSX_TRANSPILE_PARTIAL` 경고(빌드는 성공, 리포트에 실패 블록 기록)
- [ ] `--strict-jsx`로 같은 입력 → `E0201`로 **빌드 중단**(APK 미생성)
- [ ] **B9**: `06-react-global-no-runtime` → 출력 HTML에 `id="c2a-react"`/`id="c2a-react-dom"` **각각 1개**, `report.transform.react.mode="inject"`, `offline.needed=true`
- [ ] **R4 멱등**: 패치된 06을 **다시 패치**해도 `c2a-react`/`c2a-react-dom`이 **각각 1개**이고 결과 해시 동일(둘 다 제거 목록에 있음)
- [ ] **R4 위치**: 주입된 두 태그가 첫 `<meta charset>` 직후(또는 첫 `<script` 앞)에 있고, head 안 **인라인 스크립트보다 앞**이다 (head 끝이 아님)
- [ ] **R4 버전**: `--react-version 19.0.0` → `E0207`로 **빌드 중단**(APK 미생성), `18.3.1`/`18.2.0`은 통과
- [ ] `--react off` → 주입 없음 + `NEEDS_RUNTIME` warn + **빌드는 성공**
- [ ] `--strict-runtime` → `E0205`로 **빌드 중단**
- [ ] 기존 `<script type="importmap">`가 있는 입력 → 출력에 import map이 **1개만**이고 사용자 키가 살아 있다(병합)
- [ ] 깨진 importmap JSON → 원본 그대로 + `IMPORTMAP_INVALID`(두 번째 맵 없음)
- [ ] `lucide-react`/`recharts` bare import → 매핑 생성 또는 `BARE_IMPORT_UNMAPPED`
- [ ] `--selectable all` → `#c2a-select` 존재, `auto` → 없음
- [ ] `--zoom lock`일 때만 `maximum-scale=1` 포함
- [ ] `--safe immersive`일 때만 `viewport-fit=cover`
- [ ] `<head>` 없는 HTML → `<head>` 합성 후 정상(`E0203` info)
- [ ] 한국어 앱 이름/한국어 본문이 깨지지 않음(UTF-8, BOM 없음)

**함정**
1. **import map 위치**. `<script type=module>` 뒤에 넣으면 Chrome이 "An import map is added after module script load was triggered"로 **무시**한다.
2. `</script>`가 트랜스파일 결과 문자열에 들어가면 스크립트가 조기 종료된다. 발생 시 `E0201`로 잡고 원본 유지(치환으로 우회하지 않는다 — 템플릿 리터럴 안의 `<\/script`는 문자열 값을 바꾼다).
3. `text/babel` 블록이 **여러 개**면 각각 독립 트랜스파일. 블록 간 전역 공유는 `iife`가 깬다 → 원본이 전역을 공유하면 `--format=esm` 강제 + import map.
4. `data-presets`를 지우지 않으면 Babel이 없을 때 무해하지만, 남은 `type=text/babel`은 **실행되지 않는다**(흰 화면).
5. 테마색이 `oklch()`/`rgb()` 문자열이면 `#RRGGBB`로 변환해야 한다(셸이 `Color.parseColor`만 받는다) → `theme.py`에 변환기 + 실패 시 `--bg` 폴백.
6. 패치 블록을 `<body>` 끝에 넣으면 늦게 적용돼 **첫 프레임이 PC 레이아웃으로 번쩍인다**. 반드시 `<head>`.

---

### P1-3 · 아이콘 생성기 (PNG·이모지·글자 → 적응형 PNG 2장)

**목적**: 런처가 원형·스퀘어클로 잘라도 **네이티브 앱과 같은** 아이콘. ZIP 치환만으로 끝난다.

**선행**: G1-2 (P1-2와 병렬 가능)

**파일**: `cli/c2a/icon/{render,emoji_font,glyph}.py`, `cli/c2a/icon/fonts/`(번들), `tests/test_icon.py`

**스펙**

출력 파일(이름·크기 고정, **B1 15장**)
```
ic_launcher_foreground.png : 108/162/216/324/432 px, RGBA, 투명 배경     (5)
ic_launcher_background.png : 108/162/216/324/432 px, RGB, 단색(--bg)     (5)
ic_launcher.png            : 48/72/96/144/192 px, RGBA(모서리 둥근 합성본) (5, 레거시 API 24~25)
```
- **M9 — fit 두 가지**: 글리프(이모지/글자)는 캔버스의 **중앙 72/108 = 66.7%** 안에만 그린다(마스킹 안전영역). **업로드 PNG(사진형)는 기본 `fullbleed`** — 캔버스를 꽉 채운다(cover). 66.7%로 줄이면 테두리 있는 축소본이 된다. `--icon-fit fullbleed|safe|contain`로 바꿀 수 있다.
- **레거시 합성**: 배경을 꽉 채우고 전경을 같은 fit으로 올린 뒤 48/72/96/144/192로 리샘플, **둥근 모서리(0.2×size)** 로 잘라 바깥을 투명하게.
- 배경은 **단색 불투명 비트맵**(arsc 색 리소스를 쓰지 않는 이유: §5.1 불변식 1).
- 리샘플은 `Image.LANCZOS`, 저장은 `optimize=False, compress_level=9`.

이모지
```python
FONT_CANDIDATES = ["NotoColorEmoji.ttf", "AppleColorEmoji.ttf", "seguiemj.ttf"]
STRIKES = [137, 128, 109, 160]      # 폰트별 비트맵 strike가 달라 첫 성공값 사용 ⚑
def render_emoji(ch: str, size_px: int) -> Image:
    for s in STRIKES:
        try:
            f = ImageFont.truetype(font_path, s)
            img = Image.new("RGBA", (s*2, s*2), (0,0,0,0))
            d = ImageDraw.Draw(img); d.text((0,0), ch, font=f, embedded_color=True)
            return img.crop(img.getbbox()).resize((size_px, size_px), Image.LANCZOS)
        except Exception:
            continue
    raise C2AError("E0303", f"이모지 렌더 실패: {ch}", "--glyph 로 대체하세요")
```

글자
- `--fg` 없으면 배경 명도로 자동 대비(임계 0.55).
- 폰트: 한글/이모지 포함이면 `NotoSansKR-Bold.ttf`, ASCII만이면 `DejaVuSans-Bold.ttf`.
- 1~2자, 세로 중앙 정렬(`anchor="mm"`).

캐시: `sha256(source + bg + fg + fit + sizes)` → `$C2A_HOME/cache/icons/<sha>/` 재사용(빌드 시간 21ms → 2ms).

**미리보기(선택)** `--icon-preview out/icon-preview.png`: 원형/스퀘어클 마스크를 적용한 432px 합성본 3장. **눈으로 잘림을 확인**하는 용도.

**Gate G1-3**
- [ ] 3소스(업로드 PNG / 이모지 / 글자) 모두 **15장** 생성, 크기 정확(적응형 5+5, 레거시 5)
- [ ] 글리프 소스: 피사체가 중앙 66.7% 안에 있다(픽셀 검사)
- [ ] 업로드 사진형: 기본 `fullbleed`로 캔버스가 꽉 차고, `safe`를 주면 66.7%로 줄어든다(M9)
- [ ] `--icon-preview`가 원형·스퀘어클·스퀴클 3장을 내고, 원형에서 글자가 잘리지 않는다
- [ ] 레거시 5장의 모서리가 투명하고 배경이 불투명하다
- [ ] 폰 2종 이상에서 런처 아이콘이 **기본 아이콘이 아니라** 새 아이콘으로 보인다 `⚑`
- [ ] 원형 마스크 미리보기에서 글자가 잘리지 않음
- [ ] 이모지 폰트가 없을 때 `E0302`(명확한 안내), 렌더 실패 시 `E0303`
- [ ] 같은 입력 2회 → 생성 PNG 바이트 동일

**함정**
1. `<adaptive-icon>`이 있으면 **`mipmap-anydpi-v26`가 밀도 PNG보다 우선**한다. 전경/배경 이름이 XML의 `@mipmap/...`와 **정확히** 같아야 한다.
2. 이모지 폰트는 Pillow 버전·strike에 민감하다. 실패를 삼키지 말고 `STRIKES` 순회 후 `E0303`.
3. 배경을 투명 PNG로 만들면 런처가 **검은 배경**을 깐다. 반드시 불투명.
4. `--icon` 원본이 1024px 미만이면 확대하지 말고 **경고 후 확대**(`ICON_UPSCALED` info로 남긴다).
5. **레거시 아이콘을 빼먹지 않는다** — 적응형만 ZIP에 넣으면 API 24/25에서 기본 아이콘이 뜨고, P0/P1 Gate를 최신 폰으로만 돌리면 **조용히 통과**한다(B1).
6. `fullbleed` 사진형은 원형 마스크에서 모서리가 잘린다 → `--icon-preview`로 확인하고 필요하면 `contain`으로 안내한다(`ICON_FULLBLEED_CROP_RISK` info).

---

### P1-4 · AXML 값 패치 + ZIP 외과수술 + 정렬 + `apksigner` (경로 C)

**목적**: 템플릿에 **값만** 갈아끼워 서명된 APK를 만든다. `apktool`은 여기 없다.

**선행**: G1-3, G0-5(`template/manifest.json` 필수)

**파일**: `cli/c2a/apk/{axml,manifest,zipops,arsc,align,sign,verify}.py`, `tests/test_axml.py`, `tests/test_zipops.py`

#### P1-4a · `axml.py` — 바이너리 XML

구조(리틀엔디언, `[확인]` 안드로이드 `ResChunk_header`)
```
0x00 u16 type=0x0003  u16 headerSize=8  u32 size            ← 파일
청크 체인:
 0x0001 STRING_POOL  headerSize=28: stringCount, styleCount, flags(0x100=UTF-8), stringsStart, stylesStart
 0x0180 RESOURCE_MAP u32[]  (attr resource id 배열)
 0x0100 START_NAMESPACE / 0x0101 END_NAMESPACE
 0x0102 START_ELEMENT: ns(u32), name(u32), attrStart(u16), attrSize(u16=20), attrCount(u16), …
 0x0103 END_ELEMENT
속성 1개(20B): ns(u32), name(u32), rawValue(u32), typedValue{size(u16=8), res0(u8), dataType(u8), data(u32)}
```
dataType: `0x03`=string, `0x10`=int dec, `0x11`=hex, `0x12`=bool, `0x01`=reference, `0x1c~0x1f`=color.

**패치 방식 3가지**
| 방식 | 대상 | 조건 | 위험 |
|---|---|---|---|
| **같은 길이 치환**(memcpy) | `package`(18자) | 새 값의 **인코딩 바이트 길이 동일** | 0.4ms, 오프셋 불변 |
| **4바이트 값** | `versionCode`, `screenOrientation` | dataType 유지 | 0.01ms |
| **문자열 풀 재작성** | `label`, `versionName` | 길이 자유 | 0.3~0.4ms(설계 §4.1 실측), **부모 size 갱신 필요** |

문자열 풀 재작성 규칙
1. 기존 풀의 모든 문자열을 디코드(UTF-8이면 MUTF-8 규칙: `0xC0 0x80`=NUL).
2. 대상 인덱스만 교체, 나머지 순서 유지.
3. 각 문자열을 재인코딩(원래 flags 유지) → 오프셋 재계산 → **4바이트 패딩**.
4. 풀 헤더의 `size`, `stringsStart`, `stylesStart`(style 있으면 오프셋 시프트) 갱신.
5. 파일 청크 `size`(offset 4) 갱신.
6. **재파싱 후 값 검증**(자기 dump + `aapt2 dump xmltree` 비교).

**속성 매칭은 이름 문자열로 한다** — resource id를 하드코딩하지 않는다(`android:label`의 id를 외우다 틀리면 조용히 엉뚱한 속성을 바꾼다). 네임스페이스 URI `http://schemas.android.com/apk/res/android` + 이름 문자열 조합으로 찾는다.

**절대 하지 않는 것**: 속성 **추가/삭제**(resource-id 오름차순 정렬 함정, 설계 §4.1). 없으면 `E0402`로 실패하고 템플릿을 고친다.

#### B7 — AXML 패치의 진짜 함정 2개(테스트로 고정)

**① 부분 문자열 오염 — 바이트 검색-치환 금지**

`app.c2a.k3f9x2m8q1`은 `app.c2a.k3f9x2m8q1.MainActivity` 안에 **부분 문자열**이다. 파일 전체 검색-치환은 클래스명까지 바꿔 **정정 1을 무력화**하고, 길이가 같아 성공한 것처럼 보인다.

- 풀을 파싱해 **(offset, length) 엔트리 표**를 만들고, 속성의 `rawValue`/`data` 인덱스가 가리키는 **그 엔트리만** 덮는다.
- 테스트: 패키지만 바꾼 뒤 **다른 모든 풀 엔트리 바이트 동일**(`test_no_collateral_string_change`) — 특히 `MainActivity`, `C2A App`, `1.0`.

**② 풀 엔트리 공유 — 참조 카운트 후 새 엔트리**

- 같은 인덱스를 여러 속성이 공유하면 제자리 교체는 **다른 속성까지 바뀐다**.
- 참조 1회 → 제자리 교체 / 2회 이상 → **풀 끝에 새 엔트리 추가 + 그 속성 인덱스만 갱신**.
- `SORTED_FLAG`(0x1): 새 엔트리를 끝에 붙이면 정렬이 깨지므로 **`SORTED_FLAG`를 내린다**(UTF8_FLAG 0x100 유지). 정렬을 유지해야 하면 전체 재작성 경로로.
- **UTF-8 풀 이중 길이**: `UTF-16 길이` + `UTF-8 바이트 길이` 두 가변길이 필드. 한글 라벨에서 둘을 혼동하면 풀이 깨진다 — 한 함수 쌍 + 라운드트립 테스트(한글·이모지·40자). NUL은 `0xC0 0x80`.
- **`versionCode` rawValue**: typed `data`만 바꾸면 `rawValue`가 옛 `"1"`을 가리킨다 → `rawValue = 0xFFFFFFFF`(NO_INDEX). `screenOrientation`도 동일.

`manifest.py` — 값 테이블(설계 §8.3 + 확정)
| 속성 | 위치 | 타입 | 값 |
|---|---|---|---|
| `package` | `manifest` | string | 18자 새 패키지 |
| `android:label` | `application` | string | `--name` |
| `android:versionCode` | `manifest` | int | state+1 |
| `android:versionName` | `manifest` | string | `1.0`(또는 `--version-name`) |
| `android:screenOrientation` | `activity` | enum int | portrait=1, unspecified=-1, landscape=0 |
| `android:allowBackup` | `application` | bool(0x12) | `true`(기본) / `false`(`--no-backup`, R3/L). 4바이트 값 교체 + `rawValue=NO_INDEX` |
| `android:authorities` | `provider` | string | `{새 패키지}.c2a.fileprovider` (M3). 템플릿 값과 **길이가 같아** 같은 길이 치환으로 들어간다(18자 패키지 + 고정 접미) → 앱을 여러 개 설치해도 authority가 충돌하지 않는다 |

> **`allowBackup`은 속성이 **없으면 안 된다**: 템플릿에 반드시 들어 있고(P0-1 Gate), 없으면 `E0402`로 실패한다(속성 추가 금지 원칙). `--no-backup`은 이 값만 바꿈으로써 `res/xml/` 두 파일은 그대로 둔다(R3).
> 참고: `assembleRelease` 템플릿은 `android:debuggable` 속성 자체가 빠져 나오므로(=false) 패치 대상에서 제외하고, P0-5 `verify_template`에서 `debuggable=true`가 아닌지만 검사한다.

#### P1-4b · `arsc.py` — **스플래시 단색 값 패치**(선택, 기본 ON)

목적: 스플래시 배경이 빌드마다 **실제 테마색**이 되게 한다(§P0-3 함정 4). 리소스를 재인코딩하지 않고 **4바이트 값만** 바꾼다.

- `RES_TABLE_TYPE(0x0002)` → 전역 문자열 풀 → `RES_TABLE_PACKAGE_TYPE(0x0200)` → 타입 문자열 풀·키 문자열 풀 → `RES_TABLE_TYPE_TYPE(0x0201)`들(짝이 되는 `TYPE_SPEC 0x0202`는 건드리지 않는다).
- 키 문자열 풀에서 `c2a_splash`의 인덱스를 찾고, 각 타입 청크의 엔트리(`ResTable_entry`: `size(u16), flags(u16), keyIndex(u32)`)에서 `keyIndex` 일치 + `flags & 0x0001 == 0`(복합 아님)인 `Res_value`를 찾는다.
- `dataType`이 `0x1c~0x1f`이면 `data`를 새 ARGB로 덮는다. **크기·타입 불변**.
- 모든 config(예: `values-night`)에 대해 반복. 못 찾으면 **조용히 넘기지 않고** 경고 `SPLASH_COLOR_STATIC` + 리포트에 기록.
- **B8**: 패치된 arsc는 **재생성이 아니라 4바이트 값 교체**이므로 ZIP에 **다시 넣는다** — `method=stored` + 데이터 오프셋 4바이트 정렬로 교체. "arsc는 교체 금지"가 아니라 "**재인코딩 금지**"다.

**Gate**: `aapt2 dump resources`에서 `c2a_splash` 색이 바뀌고, 기기에서 스플래시 배경 = 페이지 배경 `⚑`.

#### P1-4c · `zipops.py` — ZIP 외과수술 + 정렬

```python
class SurgicalZip:
    def __init__(self, src: Path): ...          # EOCD → central dir 파싱
    def replace(self, name: str, data: bytes, method: str = "deflate"): ...
    def write(self, dst: Path, align: int = 4) -> None: ...
```
규칙
1. **교체 대상이 아닌 엔트리는 로컬 헤더+데이터를 바이트 그대로 복사**(재압축 금지 → 크기·CRC 변화 0, 25ms 유지). "그대로"는 **페이로드**에만 적용되고, 앞 엔트리 크기가 바뀌면 뒤 **오프셋은 재계산**한다.
2. 교체 시 method: `index.html`/`c2a_config.json` = deflate(level 6), **PNG = stored**(이미 압축됨), **`resources.arsc`는 P1-4b 패치본만 stored로 교체**(그 외에는 원본 바이트 유지).
   - **교체 엔트리 목록은 고정**: `assets/index.html`, `assets/c2a_config.json`, 아이콘 **15장**(적응형 10 + 레거시 5), (선택) `resources.arsc`. 목록에 없는 엔트리는 건드리지 않는다.
3. `resources.arsc`는 항상 **STORED** + 데이터 오프셋 **4바이트 정렬**.
4. 정렬: STORED 엔트리(arsc·so)의 데이터 오프셋을 4의 배수로 만들기 위해 **extra field**(header id `0xD935`, length = 패딩 바이트 수)를 로컬 헤더와 중앙 디렉터리에 동일하게 넣는다. **앞 엔트리 크기 변경으로 정렬이 깨지면 패딩 삽입이 이긴다**(바이트 보존보다 정렬 우선 — B8).
5. ZIP64 금지(APK < 4GB), 데이터 디스크립터 미사용(크기·CRC를 로컬 헤더에 직접).
6. 중앙 디렉터리의 `offset`은 최종 오프셋으로 **항상** 재계산.
7. 순서 고정: 교체 전부 → arsc method 강제 → 패딩 삽입 → 중앙 디렉터리 → `zipalign -c` 검증.

`align.py`: `zipalign -c -v 4 out.apk`로 **검증만** 한다(정렬은 writer가 이미 했지만, 규칙 구현 실수를 잡는 유일한 방법). `-c` 실패 시 `E0407`.

`sign.py`
```bash
apksigner sign \
  --ks $C2A_HOME/keys/<pkg>.p12 --ks-type PKCS12 --ks-key-alias c2a \
  --ks-pass pass:<pw> --key-pass pass:<pw> \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --min-sdk-version 24 \
  --out out/<pkg>-v<n>.apk unsigned.apk
```
- `--v1-signing-enabled false`는 minSdk 24라 가능(v2만으로 설치). **v2는 필수**(Android 11+).
- **`--max-sdk-version`을 넣지 않는다(B10)**: 이 값은 "서명이 검증되는 최고 API"다. 36으로 고정하면 API 37+ 기기에서 검증 범위를 스스로 좁힌다. `--min-sdk-version 24`만 준다.
- keystore 비밀번호는 **비밀이 아닌 결정적 문자열**(`c2a-<pkg>`)로 고정하고, `alias=c2a`도 P1-5와 같은 값만 쓴다(단일 출처, B10). 실제 방어선은 파일 권한이다.
- **Windows 보호(B10)**: `master.key`·`*.p12`에 `icacls`로 상속 제거 + 현재 사용자만 R/W, 또는 DPAPI. `0600`만 믿지 않는다.
- 서명 후 **1바이트도 수정 금지**(설계 불변식 3).

`verify.py` — `apksigner verify --print-certs -v` + `aapt2 dump badging` 파싱 → `report.apk` 채움.

**테스트 케이스**
| 테스트 | 방법 | 기대 |
|---|---|---|
| 같은 길이 패키지 패치 | 템플릿 매니페스트에 10종 패키지 | 전부 성공, 라벨/버전 불변 |
| 라벨 재작성 | 1자/40자/한글/이모지 | `aapt2 dump xmltree` 값 일치 |
| 18자 아닌 패키지 | 17/19자 | `E0109` |
| 속성 없음 | 템플릿에서 `versionName` 제거본 | `E0402` |
| ZIP 왕복 | 교체 3건 후 모든 엔트리 CRC 검증 | 원본과 동일 |
| 정렬 | `zipalign -c -v 4` | 성공 |
| 서명 | `apksigner verify` | v2/v3 true |
| **부분 문자열 불변**(B7) | 패키지만 교체 후 다른 엔트리 비교 | `MainActivity`·`C2A App`·`1.0` **바이트 동일** |
| **풀 공유**(B7) | label과 다른 속성이 같은 인덱스 공유 | 다른 속성 값 불변 |
| **rawValue**(B7) | `aapt2 dump badging` | `versionCode='N'`(옛 `1` 아님) |
| **provider authority**(M3) | 패키지만 교체 후 xmltree | `android:authorities`가 **새 패키지** + `.c2a.fileprovider` |
| **arsc 정렬**(B8) | arsc 4바이트 패치 + 앞 엔트리 크기 변경 | `zipalign -c -v 4` 성공 |

**Gate G1-4**
- [ ] `c2a build fixtures/01…06` 전부 성공, 6개 APK가 **폰에 동시 설치·실행**
- [ ] 패키지·라벨·아이콘(**15장**)·버전이 리포트와 폰 설정 화면에서 일치
- [ ] `resources.arsc` STORED + `zipalign -c` OK + `apksigner verify` v2/v3 true
- [ ] 서명 후 `unzip -t` 무결
- [ ] `screenOrientation=portrait`가 실제로 세로 고정
- [ ] **R3**: `--no-backup`으로 빌드한 APK에서 `aapt2 dump xmltree`의 `allowBackup=false`, 일반 빌드에서는 `true`(속성 부재가 아님)
- [ ] **M3**: 패키지를 바꾼 APK에서 `provider`의 `android:authorities`가 **새 패키지 + `.c2a.fileprovider`**이고, `<input capture>`로 카메라가 열려 **파일에 실제로 저장**된다(FileUriExposedException 없음)
- [ ] 패키지만 다른 두 앱이 **동시에 실행**(리소스 해석 = 정정 1 **최종 판정**) — 이 Gate가 `manifest package ≠ arsc package` 상태의 진짜 증거다(B5)
- [ ] **B7**: 패키지 교체 후 덱스 클래스가 `ClassNotFoundException` 없이 돈다(부분 문자열 불변의 실기 증거)
- [ ] **B10**: `--max-sdk-version` 없이 서명해도 `verify` 통과, API 36 기기에서 설치·실행
- [ ] 빌드 시간: 비서명 구간 < 120ms, 서명 포함 < 1.5s (10회 p50, `--json`의 `durMs`)

**함정**
1. **문자열 풀 `size` 갱신 누락** → `aapt2 dump`는 되는데 기기는 설치 거부. 항상 3중 검증(자기 파서 · aapt2 · 실기 설치).
2. **속성 추가 금지**. `versionName`이 없는데 넣고 싶으면 템플릿을 고친다.
3. ZIP에서 **엔트리 순서**를 바꾸면 `classes.dex` 앞에 arsc가 오는 등 일부 도구가 싫어한다 → 원본 순서 유지.
4. `zipalign`은 **서명 전**에만. 서명 후 실행하면 서명이 깨진다.
5. `apksigner`는 기본 minSdk를 매니페스트에서 읽는다. `--min-sdk-version`을 명시하지 않으면 v1 서명을 요구해 실패할 수 있다.
6. PNG를 deflate로 넣으면 크기만 늘고 서명엔 무해하지만, **stored가 관례**다(툴 호환).

---

### P1-5 · HKDF 키 · 인증서 영속 · versionCode · 업데이트 덮어쓰기

**목적**: 같은 이름으로 다시 빌드했을 때 **앱을 지우지 않고 업데이트**되고, `localStorage`가 살아남는다.

**선행**: G1-4

**파일**: `cli/c2a/keys/hkdf.py`, `tests/test_keys.py`, `notes/c2a-cert-determinism-probe.py`(증거)

**스펙**

키 파생(확정 ③)
```python
seed = HKDF(SHA256(), 32, salt=None, info=b"c2a-sign-v1|" + pkg).derive(master)   # 32B
d = int.from_bytes(seed, "big") % P256_ORDER
key = ec.derive_private_key(d or 1, ec.SECP256R1())
```

**인증서(정정 ③)** — 파생만으로는 부족하다:
- ECDSA 자체서명은 **서명 난수 k 때문에 DER이 매번 다르다**(실측: 325B, SHA-256 `4227b2…` vs `8f7c38…`).
- 그래서 **최초 1회 생성 후 `$C2A_HOME/keys/<pkg>.p12`로 영속**한다.
- `state/<pkg>.json`에 `certSha256` 기록 → 다음 빌드에서 p12의 cert SHA-256과 비교, 다르면 `E0504`.
- p12가 지워졌으면 **키는 재파생되지만 인증서는 새로 만들어진다** → 업데이트 불가. 이때 `E0503`(경고 아님, **오류**)로 멈추고 사용자에게 선택을 준다: ① 지우고 재설치(데이터 소실) ② `--rotate-key`로 명시적 전환.
- **p12 생성 규칙(B10 단일 출처)**: `alias=c2a`, 비밀번호 `c2a-<pkg>`, 파일 보호는 POSIX `0600` / **Windows `icacls`(상속 제거 + 현재 사용자만) 또는 DPAPI**. 이 스텝이 유일한 출처이고 다른 문서는 참조만 한다.
- `--rotate-key <pkg>`: 새 인증서를 만들고 `state.certSha256`을 갱신하되, **"이 패키지의 기존 설치본은 업데이트할 수 없다"를 경고 2회** 출력하고 확인을 받는다.
- 고정 필드: `serial = sha256("c2a-cert-v1|"+pkg)[:16] % 2^64`(0이면 1), `notBefore=2026-01-01Z`, `notAfter=2126-01-01Z`, `CN=package`, `BasicConstraints(ca=False)`.

P1-5b(스파이크, 선택): 로컬 상태 없이 재현하려면
| 방법 | 실측 근거 | 비용 |
|---|---|---|
| RSA-2048 결정적 키(시드에서 소수 탐색) + PKCS#1 v1.5 | **재서명 DER 동일 확인(722B)** | 결정적 소수 탐색 구현·시간(수백 ms, 캐시 가능) |
| EC P-256 + RFC 6979 결정론 서명 | 표준 | DER 조립/시그니처 스플라이스 구현 |

versionCode
- `state[pkg].versionCode + 1`. `--version-code`가 그 이하면 `E0505`.
- 최초 빌드 = 1. 그 패키지의 `state/<pkg>.json`이 없으면 1부터.

**검증 시나리오(그대로 실행)**
```bash
c2a build fixtures/05-localstorage-csv.html --name "테스트" --out out
adb install -r out/*-v1.apk
# 앱에서 값 입력 → force-stop
adb shell am force-stop app.c2a.<pkg>
# 같은 이름으로 재빌드 (내용은 조금 수정)
c2a build fixtures/05-localstorage-csv.html --name "테스트" --out out
adb install -r out/*-v2.apk          # ★ 삭제 없이
adb shell dumpsys package app.c2a.<pkg> | grep -E 'versionCode|firstInstallTime|lastUpdateTime'
# 앱 실행 → 입력값이 남아 있는지 화면 확인
$ANDROID_HOME/build-tools/36.0.0/apksigner verify --print-certs -v out/*-v2.apk | grep SHA-256
```

**Gate G1-5**
- [ ] 두 빌드의 `certSha256` **동일**(`--print-certs` 출력 비교)
- [ ] `adb install -r` 성공, `lastUpdateTime` 증가, `firstInstallTime` 유지
- [ ] 업데이트 후 `localStorage` 값 유지 `⚑`
- [ ] versionCode 자동 증가(1→2→3)
- [ ] `--version-code 1`로 재빌드 시 `E0505`
- [ ] p12 삭제 후 재빌드 → `E0503`으로 **멈춤**(조용히 새 인증서로 서명하지 않음)
- [ ] `c2a state --rotate-key <pkg>` → 경고 2회 후 새 `certSha256` 기록, 다음 빌드는 `apksigner verify` 통과하되 **업데이트 불가**임을 안내
- [ ] `c2a state --list`가 pkg·versionCode·certSha256·lastBuild를 보여줌
- [ ] master.key와 p12가 0600(POSIX) / ACL(Windows), `git status`에 안 잡힘(`$C2A_HOME`는 저장소 밖)

**함정**
1. **인증서 바이트 비교**가 핵심이다. 키가 같아도 인증서가 다르면 `INSTALL_FAILED_UPDATE_INCOMPATIBLE`.
2. `adb install -r`은 **서명이 같을 때만** 덮어쓴다. `-d`(다운그레이드 허용)를 습관적으로 쓰면 versionCode 검증이 무력화된다.
3. `state/<pkg>.json`을 지우면 versionCode가 1로 돌아가 업데이트가 거부된다 → `c2a state --forget <pkg>`은 **경고 2회**.
4. 마스터 키 회전은 "모든 앱의 서명 권한"을 바꾼다. 회전 시 기존 앱 업데이트가 전부 끊긴다 → 회전 기능을 만들지 않는다(설계 §13③).

---

### P1-6 · 경로 D(무JVM 서명) 스파이크 · 벤치마크

**목적**: 1초짜리 `apksigner` JVM 기동을 없앨 수 있는지 **측정으로** 판정한다. 못 없애면 C로 확정하고 제품 문구를 "1.5초"로 정직하게 쓴다.

**선행**: G1-5

**입출력**: (입력) 픽스처 + `template.apk` + `--runs` → (출력) 단계별 p50/p95 표, NDJSON, `docs/adr.md`에 붙일 마크다운

**파일**: `tools/bench_signer.py`, `docs/adr.md`(ADR-006)

**후보 3개**
| 안 | 방법 | 기대 | 리스크 |
|---|---|---|---|
| D1 | **상주 JVM + `apksig` 라이브러리**(stdin/stdout JSON 데몬) | 50~150ms | 데몬 수명·좀비 프로세스 관리 |
| D2 | **REapk**(Python, native zipalign + v2/v3) | 50~150ms | 2026-06 공개·★17, 성숙도 |
| D3 | **자체 v2 서명기**(APK Signing Block 직접 작성, v3 생략) | 30~80ms | 구현·검증 부담, v3 없음 |

**측정 프로토콜(그대로 고정)**
- 워밍업 2회 제외, 10회 측정, p50/p95 기록
- 측정 구간: `zip write` / `align` / `sign` / `verify` 각각
- 입력: 픽스처 6종(P0 5종 + P1 React 1종, 1.4MB 기준), 템플릿 고정
- 조건: 콜드(프로세스 첫 실행) / 웜(반복) 분리

```bash
python tools/bench_signer.py --runs 10 --fixture fixtures/01-tailwind-static.html
# 출력: 표 + docs/adr.md에 붙일 마크다운
```

**판정 규칙(사전 합의)**
| p50(서명 포함) | 결정 |
|---|---|
| ≤ 400ms | D 채택(기본 경로), C는 `--engine c` 폴백 |
| 400~900ms | C 유지, D는 옵션(`--engine d`) |
| > 900ms | C 유지, D는 문서에 "검토함" 기록 후 종료 |

**Gate G1-6**
- [ ] 표가 `docs/adr.md`에 남고, 결정이 **측정값과 함께** 기록됨
- [ ] D 채택 시: D로 만든 APK가 C로 만든 APK와 **동일한 certSha256**, `apksigner verify` 통과, 폰 설치·업데이트 성공
- [ ] C 경로 성능 회귀 없음(§G1-4의 120ms/1.5s 유지)
- [ ] `--engine` 스위치가 리포트 `build.engine`에 기록

**함정**
1. JVM 데몬(D1)은 CLI 종료 후 **좀비로 남기 쉽다**. 유휴 60초 자동 종료 + `c2a doctor`에서 상태 표시.
2. v2 서명은 ZIP 전체 바이트에 걸린다. **정렬 후**에만 서명(D에서도 동일).
3. v3를 생략하면 키 회전이 불가하지만, 우리는 회전을 안 한다(§P1-5 함정 4). 트레이드오프를 ADR에 명시.
4. 벤치를 `--dry-run` 산출물로 돌리면 서명 구간이 0ms로 나온다. 반드시 실제 APK.

---

## 5. P2 — 로컬 웹 UI (엔진은 그대로, 껍데기만)

**전제**: P1-4 Gate를 통과한 **같은 함수**를 호출한다. P2에서 변환 로직을 새로 쓰지 않는다. 서버는 "이미 검증된 파이프라인의 실행기"다(설계 §3.7).

---

### P2-1 · 로컬 Web UI · 드래그앤드롭 · 근사 모바일 프리뷰

**목적**: 프리뷰에서 **폰 프레임**으로 먼저 보여주고(설계 §14 리스크 대응), 클릭 몇 번으로 APK를 받는다.

**선행**: G1-4 (P1-5/6과 병렬 가능)

**파일**
```
cli/c2a/web/server.py            (FastAPI 앱)
cli/c2a/web/jobs.py              (큐·워커)
cli/c2a/web/preview.py           (프리뷰 정적 서버)
cli/c2a/web/static/index.html    (UI 단일 파일, 빌드 없음)
cli/c2a/cli.py                   (serve 서브커맨드)
```

**엔드포인트**

| 메서드 | 경로 | 입력 | 출력 |
|---|---|---|---|
| GET | `/` | — | UI |
| POST | `/api/jobs` | multipart(`file`) 또는 JSON(`html`,`name`,…옵션) | `{id, status:"queued"}` |
| GET | `/api/jobs/{id}` | — | `{status, progress, report?, error?}` |
| GET | `/api/jobs/{id}/events` | — | SSE(`step`/`warn`/`error`/`done`) |
| GET | `/api/jobs/{id}/apk` | — | APK (`application/vnd.android.package-archive`, `attachment; filename="<pkg>.apk"`) |
| GET | `/api/jobs/{id}/report` | — | report.json |
| GET | `/preview/{id}/` | — | **다른 포트(:8788)** 에서 패치된 HTML |
| GET | `/api/health` | — | `{ok, version, engine, template:"ok"}` |

**UI (단일 HTML, 바닐라 JS)**
- 좌: 입력 탭 2개 — **파일 드롭**(drag&drop, `<input type=file accept=".html,.htm"`) / **붙여넣기**(textarea, Canvas Code 뷰 복사 경로가 1순위 — 설계 §4.3)
- 중: 옵션(이름·아이콘: 업로드/이모지/글자·방향·safe·selectable·zoom·jsx)
- 우: **폰 프레임 프리뷰**(390×844, 상단에 "근사 미리보기 — 브라우저 ≠ WebView" 배지)
- 하: 진행 로그(SSE), 리포트 카드(경고·오프라인 호스트·아이콘·패키지), 다운로드 버튼
- 다운로드 후: **설치 안내 카드**(P2-3)로 자동 스크롤

**프리뷰 격리(보안 계약)**
| 항목 | 값 | 이유 |
|---|---|---|
| 포트 | `8788`(본 서버 `8787`과 **다른 origin**) | 미리보기 스크립트가 본 앱의 API·DOM에 접근 못 함 |
| iframe | `<iframe sandbox="allow-scripts allow-forms allow-popups">` | `allow-same-origin` **금지** |
| CSP(프리뷰 응답) | `default-src 'none'; script-src 'unsafe-inline' https:; style-src 'unsafe-inline' https:; img-src * data: blob:; font-src https: data:; connect-src https:; frame-ancestors http://<c2a-UI-host>:<c2a-UI-port>; base-uri 'none'` | CDN 로드를 **의도적으로 허용**, 대신 `connect-src`는 `https:`만(평문·내부망 차단). `frame-ancestors`는 실행 중인 c2a UI origin만 허용해 다른 사이트의 삽입을 막는다. 끄려면 배지에 사실을 적는다(B11) |
| 서버 | 패치된 HTML을 **텍스트로만** 반환(실행·평가 없음) | SSRF/XSS 차단 |
| 결과 | 미리보기에서 `localStorage`는 실패(Artifacts와 동일) → 배지로 안내 | 거짓 기대 방지 |

**B11 — 로컬 API도 무방비가 아니다(모든 요청 검사)**

`127.0.0.1` 바인딩이어도 사용자가 방문한 사이트가 `POST http://127.0.0.1:8787/api/jobs`를 보낼 수 있다(CORS는 **응답 읽기**만 막는다). 그래서 미들웨어 하나를 **모든 `/api/*`에** 건다.

```python
import ipaddress, secrets, socket

def lan_ips() -> set[str]:
    return {ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")}

def build_allowed_hosts(host: str, port: int) -> set[str]:
    """★ 8787 고정 목록을 쓰지 않는다(R6) — 실제 바인딩(--host/--port)에서 만든다"""
    hosts = {"localhost", "127.0.0.1", "[::1]"}
    if host in ("0.0.0.0", "::"):
        hosts |= lan_ips()                    # 로컬 NIC 주소(폰에서 http://<PC IP>:<port>)
    elif host not in ("127.0.0.1", "::1", "localhost"):
        hosts.add(host)                       # --host 192.168.0.12 처럼 지정한 경우
    return {f"{h}:{port}" for h in hosts}

SESSION_COOKIE = "c2a_sess"
# 기동 시 1회: app.state.token = args.token or secrets.token_urlsafe(24)
#             app.state.session_id = secrets.token_urlsafe(32)
#             app.state.allowed_hosts = build_allowed_hosts(args.host, args.port)

@app.middleware("http")
async def guard(req, call_next):
    # UI·정적은 인증 없이 내보낸다(데이터가 없으므로). 인증·Host·Origin 검사는 **/api/ 아래 전부**에 건다.
    if not req.url.path.startswith("/api/"):
        return await call_next(req)
    host = req.headers.get("host", "")
    if host not in app.state.allowed_hosts:        # DNS rebinding 차단(동적 허용 목록)
        return JSONResponse({"error": "E0006", "detail": "host"}, status_code=403)
    origin = req.headers.get("origin")
    site = req.headers.get("sec-fetch-site")
    if origin not in (None, f"http://{host}") and site != "same-origin":
        return JSONResponse({"error": "E0007", "detail": "origin"}, status_code=403)
    # ★ 인증: 쿠키(HttpOnly) 또는 Bearer. EventSource·<a download>는 헤더를 못 붙이므로 **쿠키가 정본**
    sess = req.cookies.get(SESSION_COOKIE)
    bearer = req.headers.get("authorization", "").removeprefix("Bearer ")
    if not (sess and secrets.compare_digest(sess, app.state.session_id)) \
       and not secrets.compare_digest(bearer, app.state.token):
        return JSONResponse({"error": "E0008", "detail": "token"}, status_code=401)
    return await call_next(req)

@app.get("/")
async def index(t: str | None = None):
    """토큰을 쿼리로 받는 곳은 **여기 하나**다. 여기서 HttpOnly 쿠키를 심고 토큰을 주소창에서 지운다."""
    if t and secrets.compare_digest(t, app.state.token):
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(SESSION_COOKIE, app.state.session_id,
                        httponly=True, samesite="lax", path="/")   # LAN은 http → Secure는 켜지 않는다
        return resp
    return FileResponse(static / "index.html")
```

**R6 — 인증 방식 확정(한가지만)**

| 소비자 | 쓸 수 있는 수단 | 이유 |
|---|---|---|
| UI 페이지(XHR/fetch) | **쿠키(HttpOnly)** 또는 `Authorization: Bearer` | 둘 다 가능하지만 UI는 쿠키만 쓴다(토큰을 JS에 두지 않는다) |
| **SSE `EventSource`** | **쿠키만** | 헤더를 지정할 수 없다(`withCredentials`도 same-origin에서는 쿠키를 그냥 보낸다) |
| **APK 다운로드 `<a href>`·`<form>`** | **쿠키만** | 일반 내비게이션이라 헤더를 못 붙인다 |
| CLI·스크립트(`curl`) | `Authorization: Bearer <token>` | 자동화 경로 |

→ 결론: **세션은 HttpOnly 쿠키**(`c2a_sess`, `SameSite=Lax`, `Path=/`)로 확정하고, `?t=<token>`은 **`GET /`에서 쿠키를 심는 용도로만** 받는다. `/api/*`는 `?t=`를 **받지 않는다**(토큰이 로그·방문 기록에 남는 것을 막는다). 쿠키가 없는 cross-site `POST`는 `SameSite=Lax`가 쿠키를 떼고 가므로 `E0008`로 떨어진다(Origin/Host 검사와 이중).

- `--token`을 안 주면 **기동 시 자동 생성**해 콘솔에 `http://<host>:<port>/?t=<token>`을 **한 번** 찍는다. 그 URL을 열면 `GET /`이 **HttpOnly 쿠키를 심고** 토큰을 주소창에서 지운다(303). 이후 UI·SSE·다운로드는 쿠키로 인증되고, **토큰을 `sessionStorage`/`localStorage`에 두지 않는다**(R6).
- `--host`/`--port`는 **바인딩 범위**와 **허용 Host 목록**을 함께 정한다(`build_allowed_hosts`). `8787`을 쓰지 않아도 되고, 폰에서 `http://<PC IP>:<port>/?t=…`로 들어오면 LAN IP가 허용 목록에 있다(P2-3).
- `--host 0.0.0.0`이면 `lan_ips()`로 현재 NIC 주소를 넣는다(IP가 바뀌면 재기동 — 상단에 출력되는 실제 URL이 정본).
- "토큰은 `--host 0.0.0.0`일 때만 필수"라는 현 규칙은 **폐기**.
- 새 에러: `E0006 HOST_REJECTED`, `E0007 ORIGIN_REJECTED`, `E0008 TOKEN_REQUIRED`(HTTP 4xx + 같은 코드 — **§2.5 대장에 등록됨**).

**Gate G2-1**
- [ ] `c2a serve --open` → 브라우저에서 변환 1회 완료, APK 다운로드 성공
- [ ] 390px 프리뷰에서 **가로 스크롤 없음**(픽스처 01·02)
- [ ] 드롭/붙여넣기 둘 다 동작, 붙여넣기에 파일 경로를 넣으면 `E0104` 안내
- [ ] 프리뷰 iframe에서 `parent.document` 접근 차단(콘솔 에러 확인)
- [ ] 프리뷰 응답의 `frame-ancestors`가 현재 c2a UI origin만 허용하고 다른 origin은 허용하지 않음
- [ ] 리포트 경고가 UI에 그대로 보임(예: `CLEARTEXT_CDN`)
- [ ] APK 응답 헤더가 `application/vnd.android.package-archive` + `attachment`
- [ ] 서버가 HTML을 **실행하지 않음**(`<script>fetch('/api/health')</script>` 넣은 입력에서 요청 0건)
- [ ] **B11**: 토큰 없는 `POST /api/jobs` → **401 `E0008`**(localhost에서도)
- [ ] **B11**: `Origin: https://evil.example` → **403 `E0007`**, `Host: evil.example` → **403 `E0006`**
- [ ] **R6 포트**: `c2a serve --port 9000`으로 띄우고 `http://127.0.0.1:9000/?t=<token>`으로 전부 동작(고정 8787 목록이 아님)
- [ ] **R6 LAN**: `--host 0.0.0.0 --port 9000` 후 **폰 브라우저**에서 `http://<PC IP>:9000/?t=<token>` → UI 로드 + **SSE 진행률** + **APK 다운로드**가 모두 된다(`E0006` 없음)
- [ ] **R6 인증면**: `EventSource`와 `<a href="/api/jobs/{id}/apk">`가 **추가 헤더 없이** 성공(쿠키), 같은 요청을 쿠키 없이 `curl`로 보내면 401
- [ ] `--token` 미지정 시 기동 콘솔에 URL이 **1회** 출력되고, 그 URL로 들어가면 세션 쿠키가 심긴다(`document.cookie`에서 안 보임 = HttpOnly)

**함정**
1. **프리뷰와 본 UI를 같은 origin에 두면** 미리보기 스크립트가 `/api/jobs`를 마음대로 호출할 수 있다. 포트 분리가 가장 값싼 격리다.
2. 프리뷰에서 `--safe pad`를 재현할 수 없다(셸 인셋이 없음) → **CSS로 가짜 인셋**을 주입해 근사(`--c2a-inset-top:24px` 등)하고, 배지로 명시.
3. `iframe` 높이를 `100%`로 하면 모바일 주소창 효과가 사라진다 → 고정 390×844 + 내부 스크롤.
4. 한글 파일명 다운로드(`--name` 한국어)는 `filename*=UTF-8''…` 인코딩이 필요하다.

---

### P2-2 · 비동기 변환 큐 · 메모리 격리 · 임시파일 정리

**목적**: 3명이 동시에 눌러도 서버가 죽지 않고, 20번 변환해도 디스크가 안 새고, 한 요청의 실패가 다른 요청을 안 죽인다.

**선행**: G2-1

**파일**: `cli/c2a/web/jobs.py`, `tests/test_jobs.py`

**스펙**

| 항목 | 값 | 근거 |
|---|---|---|
| 워커 | `ProcessPoolExecutor(max_workers=max(1, cpu//2), max_tasks_per_child=1)` | 변환 1건 = 프로세스 1개 → OOM/크래시 격리 |
| 큐 상한 | 8 (실행 중 포함) | 초과 시 **429 + `E0701`** |
| 타임아웃 | 120초(프로세스 kill) | `E0702` |
| 진행률 | 단계 콜백 → SSE | `analyze 10 → patch 25 → icon 40 → pack 70 → sign 95 → done 100` |
| 작업 디렉터리 | `$C2A_HOME/web/jobs/<id>/` | 입력·중간·산출·리포트 |
| TTL | 60분(스위퍼 60초 주기), 서버 종료 시 정리 | 디스크 누수 방지 |
| 입력 상한 | HTML 30MB + `Image.MAX_IMAGE_PIXELS=40_000_000` | HTML 상한 적용, Pillow 폭탄 방지 |
| 산출 상한 | APK 20MB 초과 시 실패 | 비정상 입력 탐지 |
| **상태 분리 + 패키지 잠금(B12)** | 상태는 `$C2A_HOME/state/<pkg>.json`(패키지별 파일)이고, 같은 패키지의 `bump → p12 확인/생성 → state 저장` 구간은 `$C2A_HOME/locks/<pkg>.lock`(`msvcrt.locking` / `fcntl.flock`)으로 직렬화한다 | **다른 패키지** 동시 빌드의 lost update는 파일 분리로, **같은 패키지**의 versionCode 중복·p12 이중 생성은 잠금으로 막는다. P1의 "단일 사용자 CLI 전제"가 여기서 깨진다 |

**Gate G2-2**
- [ ] 동시 3건 → 3건 모두 성공(순차 실행, 진행률 각각)
- [ ] 9건 동시 → 1건 429(`E0701`), 나머지 정상
- [ ] 워커 프로세스 `kill -9` → 해당 job만 `error`, 서버는 살아 있음
- [ ] 20회 변환 후 `$C2A_HOME/web/jobs`에 60분 지난 폴더 0개
- [ ] 30MB 초과 입력(예: 30.1MB) → `E0703`(네트워크 전에 거절)
- [ ] 메모리: 10회 연속 후 RSS 증가 < 100MB(누수 없음)
- [ ] **B12**: 같은 `--name`(같은 패키지) 2건을 동시에 제출 → `versionCode`가 **중복되지 않고**(n, n+1), `keys/<pkg>.p12`가 **한 번만** 생성된다
- [ ] **B12**: **서로 다른** 두 패키지 2건을 동시에 제출 → 두 `state/<pkg>.json`의 versionCode가 각각 1이고 서로를 덮어쓰지 않는다(lost update 없음)

**함정**
1. `max_tasks_per_child`는 Python 3.11+에서만. 3.10 이하를 지원하려면 워커를 직접 띄운다.
2. FastAPI의 `BackgroundTasks`는 **같은 프로세스**다 → OOM 격리가 안 된다. 반드시 ProcessPool.
3. SSE는 프록시 버퍼링에 취약하다. 로컬이라 문제 없지만 `X-Accel-Buffering: no`를 넣어 둔다.
4. Windows에서 `ProcessPoolExecutor`는 spawn 방식 → 함수가 **모듈 최상위**에 있어야 pickling 된다.

---

### P2-3 · 설치 안내 UX · 배포

**목적**: "출처를 알 수 없는 앱" 경고에서 **이탈하지 않게** 만든다. 여기서 떨어지면 P1의 성능은 의미가 없다.

**선행**: G2-2

**파일**: `cli/c2a/web/static/index.html`(안내 카드), `docs/install-guide.md`, `cli/c2a/web/guide.py`(스크린샷 정적 제공)

**스펙 — 안내 카드 4블록**
1. **실제 APK 정보** — 서명된 산출물의 `aapt2 dump badging` 권한 배열을 report/UI에 그대로 표시한다. `READ_EXTERNAL_STORAGE` badging 출력 차이는 별도 설명한다. 최종 `allowBackup`, package/version, 서명 SHA-256도 함께 보여준다.
2. **권한 사용 동작** — HTTP(S) 원격 다운로드는 Android 9(API 28) 이하에서 DownloadManager 전에 `WRITE_EXTERNAL_STORAGE` 런타임 요청. API 24–28 blob 저장은 SAF, API 29+는 MediaStore이며 저장/공유/클립보드 동작은 별도 런타임 저장소 권한을 요구하지 않는다.
3. **설치 3단계**(스크린샷 + 문장): Chrome 다운로드 → 설치를 시작하는 앱에만 “알 수 없는 앱 설치” 허용(One UI / AOSP 경로 각각) → APK 설치. 실제 출처·Android 버전을 밝히고 확인되지 않은 One UI 화면을 최신이라고 부르지 않는다.
4. **경고는 정상**: Play Protect “검사받지 않은 앱” → 계속 진행은 **사용자가 고르는 것**임을 명시한다. 우리가 경고를 끄거나 설치 확인을 자동화하지 않는다.
5. **대안**: `adb install -r <파일>` 명령 복사 버튼(개발자용)

**배포**
- 기본 `--host 127.0.0.1` (외부 노출 없음). **토큰은 바인딩과 무관하게 항상 필요**하다(B11).
- `--host 0.0.0.0`은 **추가 경고 3줄**(같은 Wi-Fi 누구나 접근 가능)을 콘솔에 출력한다. 토큰 요구는 동일.
- 같은 Wi-Fi 폰에서 접속: `http://<PC IP>:<port>/?t=<token>` — IP·포트·토큰을 카드에 표시(복사 버튼). 쿠키가 심기면 이후 링크는 토큰 없이 동작한다(R6)
- Tailscale/터널은 문서에 "권장하지 않음"(공개 엔드포인트 = 남용 위험, 설계 §12)으로만 적는다.

**Gate G2-3**
- [ ] **처음 보는 사람**(가족/지인)이 링크만 받고 안내 카드만 보고 설치 완료 `⚑`
- [ ] 권한·패키지·서명 정보가 실제 APK와 일치(`aapt2 dump badging` 대조)
- [ ] `--host 0.0.0.0`은 **추가 경고 3줄**을 출력하되 거부하지 않는다. 토큰은 **바인딩과 무관하게 항상** 필요하고, `--token` 미지정이면 자동 생성값이 콘솔에 1회 출력된다(자동 생성 규칙과 일치 — R6)
- [ ] 세션 쿠키 없이 `GET /`는 **UI를 내보내되**(데이터 없음), 같은 상태에서 `POST /api/jobs`는 **401 `E0008`**(기동이 아니라 **요청**이 거부된다)
- [ ] 안내 카드의 스크린샷이 One UI 기준 최신 화면과 일치
- [ ] 다운로드 실패(중단) 후 재시도 시 이어받기 아닌 **새 다운로드**로 성공
- 로컬 증거와 폰 실기 완료를 혼동하지 않는다. 이미지 자체에서 One UI 버전이 확인되지 않으면 “최신 One UI 화면” Gate는 OPEN이며, 첫 사용자 설치·실기 재시도도 별도 `⚑` 검증으로 남긴다.

**함정**
1. 안내 문구가 "보안 경고를 끄세요"로 읽히면 안 된다. **"이 파일은 내가 만든 것이고, 권한은 X뿐입니다"**를 먼저 보여준다.
2. Play Protect 화면은 기기·버전마다 다르다 → 스크린샷 1장으로 단정하지 말고 **문장으로도** 설명.
3. 폰 브라우저가 APK 다운로드를 **차단**하는 경우가 있다(자체 브라우저). Chrome 안내를 1순위로.

---

## 6. 통합 검증 매트릭스 (픽스처 × 게이트)

| 픽스처 | 무엇을 검증하나 | 분석 기대 | 패치/변환 기대 | 폰에서 확인 |
|---|---|---|---|---|
| `01-tailwind-static` | CDN 의존·정적 레이아웃·safe | `hosts=[cdn.tailwindcss.com]`, `jsx=false` | viewport 1개, `c2a-base` 주입 | CDN 로드(온라인), `safe=pad`에서 상단 미가림, 텍스트 선택 |
| `02-react-jsx-babel` | JSX 사전 트랜스파일 | `jsx.found=true, confidence=high, babelCdn=true` | `text/babel` 0개, `babel.min.js` 0개, `React.createElement` 존재 | 흰 화면 아님, 상호작용(버튼 클릭) 동작, 콘솔 에러 0 |
| `03-chartjs-canvas` | `getImageData`·캔버스 내보내기 | `canvas` 사용, `downloads=true` | `blob:` 앵커 가로채기 | 차트 렌더, PNG 저장 → `Downloads/c2a`, `is_pending=0` |
| `04-threejs-scene` | WebGL·회전 | `hosts`에 three CDN | — | 3D 렌더, 회전 시 상태 유지, 크래시 0 |
| `05-localstorage-csv` | 영속성·CSV 저장·업데이트 | `storage=true` | — | 값 저장 → force-stop → 유지, 업데이트(`-r`) 후 유지, CSV 저장 |
| `06-react-global-no-runtime` | **React 런타임 주입(B9)** | `react.global=true`, React 스크립트 없음 | `c2a-react` 2개 주입, `offline.needed=true` | 흰 화면 아님(온라인), `--strict-runtime`은 `E0205` |
| `bad/01-no-html` | 입력 검증 | `has_html=false` | — | `E0104` |
| `bad/02-multifile` | 멀티파일 | `relative_refs=["./app.js"]` | — | `E0106` |
| `bad/03-huge` | 크기 | 30MB 초과 | — | `E0105` |
| `bad/04-mojibake` | 인코딩 | 디코드 실패 | — | `E0102`/`E0107` |

**릴리스 전 최종 20항목**(P1 완료 판정)
1. 픽스처 **6종**(P0 5종 + P1 React 1종) 빌드 성공 · 2. 폰 동시 설치 6개 · 3. 업데이트 설치 1회 · 4. `zipalign -c` OK · 5. arsc STORED · 6. v2/v3 서명 · 7. `certSha256` 동일 · 8. `versionCode` 증가 · 9. JSX 픽스처 CDN 없이 렌더 · 10. `--selectable all` 복사 · 11. blob 저장 `is_pending=0` · 12. 뒤로가기 3단 · 13. 다이얼로그 네이티브 · 14. 노치 미가림 · 15. 흰 깜빡임 없음 · 16. 다크모드 · 17. 한국어 라벨 · 18. 불량 4종 코드 · 19. 빌드 p50 < 1.5s · 20. `report.json` 스키마 유효

---

## 7. 실기 검증 대장 (기기 매트릭스)

| # | 기기 | Android | WebView | 무엇을 보나 | 필수 |
|---|---|---|---|---|---|
| 1 | 수창 님 갤럭시(주 기기) | `getprop ro.build.version.sdk` | `dumpsys webviewupdate` | 전 항목 | ✅ |
| 2 | 에뮬레이터 API 24 | 7.0 | 구버전 | SAF 저장 경로·구형 인셋 | ✅ |
| 3 | 에뮬레이터 API 29 | 10 | — | MediaStore 경로 | ✅ |
| 4 | 에뮬레이터 API 34/36 | 14/16 | 150.x | edge-to-edge·적응형 아이콘 | ✅ |
| 5 | (선택) 다른 제조사 런처 | — | — | 아이콘 마스킹 차이 | ⭕ |

기록 명령 묶음
```bash
adb shell getprop ro.build.version.release; adb shell getprop ro.build.version.sdk
adb shell dumpsys webviewupdate | grep -E 'Current WebView package|versionName'
adb shell wm size; adb shell wm density
adb shell settings get secure display_cutout_hide_statusbar 2>/dev/null
```

---

## 8. 일정·순서 (수창 님 기준 "크게크게 천천히")

| 주 | 기간 | 스텝 | 끝나면 보이는 것 |
|---|---|---|---|
| 1주차 전반 | **0.5일** | **P0-0** | 픽스처 5종(P0) + 1종(P1 전용) + 불량 4종 + `env_check.py` (M5) |
| | 1.5일 | P0-1 → P0-2 | 폰에 셸이 뜨고 ESM이 돈다 |
| | 0.5일 | P0-3 | 노치·테마·회전이 "앱" 같다 |
| | 0.5일 | P0-4 | 다이얼로그·저장·뒤로가기가 "앱" 같다 |
| | 0.5일 | P0-5 | `template.apk` + `⚑` 15행 기록 |
| 1주차 후반 | 0.5일 | P1-0 | `c2a doctor` |
| | 1일 | P1-1, P1-2 | `inspect`가 JSX를 잡고 트랜스파일 |
| | 0.5일 | P1-3 | 아이콘 15장(적응형 10 + 레거시 5) |
| 2주차 | 1.5일 | P1-4 | **손으로 서명한 APK가 CLI 산출물로** |
| | 0.5일 | P1-5 | 업데이트 설치 성공 |
| | 0.5일 | P1-6 | 속도 판정 |
| 3주차 | 1일 | P2-1 | 브라우저에서 변환·다운로드 |
| | 0.5일 | P2-2 | 동시 3건 |
| | 0.5일 | P2-3 | 남이 설치 성공 |
| 여유 | 1~2주 | 실기 매트릭스·엣지 | "구멍 막기" |

> P1-4에서 **가장 많이 미끄러진다**(AXML 문자열 풀·정렬·서명). 일정의 30%를 여기에 잡아 둔다. 대신 P1-4가 통과하면 나머지는 기계적이다.

---

## 9. 지금 당장 P0-1을 시작할 때 필요한 로컬 환경 체크리스트

> 대상: 수창 님의 **Windows PC**(WSL2 병행). 아래 순서대로 하면 P0-1 첫 빌드까지 30~60분. **모든 항목은 "명령 출력으로" 확인**한다.

### 9.1 필수 6종

| # | 항목 | 설치 | 확인 명령 | OK 기준 |
|---|---|---|---|---|
| 1 | **JDK 17+** | `winget install EclipseAdoptium.Temurin.21.JDK` (또는 Android Studio 내장 JBR) | `java -version` | `17.x` 이상. `JAVA_HOME` 설정됨 |
| 2 | **Android SDK cmdline-tools** | Android Studio 설치 후 `sdkmanager` 사용 | `sdkmanager --version` | 출력됨 |
| 3 | **platform-tools(adb)** | `sdkmanager "platform-tools"` | `adb version` | `Android Debug Bridge version 1.0.41+` |
| 4 | **build-tools 36.0.0** | `sdkmanager "build-tools;36.0.0"` | `apksigner --version`, `zipalign -h`, `aapt2 version` | 셋 다 출력 |
| 5 | **platforms;android-36** | `sdkmanager "platforms;android-36"` | `dir "%ANDROID_HOME%\platforms"` | `android-36` 폴더 |
| 6 | **Python 3.11+** | `winget install Python.Python.3.12` | `py -3.12 -V` | `3.12.x` |

환경변수
```
ANDROID_HOME = C:\Users\<you>\AppData\Local\Android\Sdk
PATH += %ANDROID_HOME%\platform-tools;%ANDROID_HOME%\build-tools\36.0.0;%ANDROID_HOME%\cmdline-tools\latest\bin
PYTHONUTF8 = 1
```

### 9.2 저장소·파이썬

```powershell
mkdir C:\dev\c2a; cd C:\dev\c2a          # ★ OneDrive/한글 경로 금지
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -c "import PIL, cryptography; print(PIL.__version__, cryptography.__version__)"
```
OK 기준: Pillow ≥ 10, cryptography ≥ 42. (이 문서 작성 환경 실측: Pillow 13.0.0, cryptography 49.0.0)

### 9.3 Gradle (wrapper만)

```powershell
# ★ 먼저 wrapper를 한 번 만든다(B2) — 전역 Gradle/Studio 없으면 다른 프로젝트에서 4개 파일 복사
cd shell
gradle wrapper --gradle-version 9.6.0 --distribution-type bin   # (전역 Gradle이 있을 때)
.\gradlew.bat --version        # 첫 실행은 배포판 다운로드(수백 MB)
.\gradlew.bat :app:assembleRelease
```
OK 기준: `BUILD SUCCESSFUL`, `app-release-unsigned.apk` 생성. **전역 Gradle의 상시 설치는 불필요**(wrapper 생성용으로만 1회). 버전은 §P0-1 표의 고정값을 쓴다.

### 9.4 esbuild (JSX 사전 트랜스파일)

```powershell
# Node가 있으면
npm i -g esbuild
# Node 없이: npm 레지스트리의 @esbuild/win32-x64 tarball (esbuild-windows-64는 옛 이름 — M10)
#   https://registry.npmjs.org/@esbuild/win32-x64/-/win32-x64-<ver>.tgz
#   → 압축 풀고 package/esbuild.exe 를 C:\tools\esbuild\ 에 두고 PATH 추가
esbuild --version
```
OK 기준: 버전 출력. 없으면 P1-2가 **폴백(Babel 런타임)**으로 내려가고 폰 오프라인이 깨진다 → P1-2 Gate 전에는 반드시 설치.

### 9.5 글꼴 (아이콘)

```
cli/c2a/icon/fonts/NotoColorEmoji.ttf      (이모지, 약 10MB — 커밋)
cli/c2a/icon/fonts/NotoSansKR-Bold.ttf     (한글 글자)
cli/c2a/icon/fonts/DejaVuSans-Bold.ttf     (ASCII)
```
OK 기준: `python -c "from PIL import ImageFont; ImageFont.truetype('cli/c2a/icon/fonts/NotoColorEmoji.ttf', 137)"` 예외 없음. `⚑` strike 크기는 폰트/Pillow 조합별로 달라 P1-3에서 실제 렌더로 확정.

### 9.6 폰 연결

```powershell
adb devices                                          # 기기 1대 + "device"
adb shell getprop ro.build.version.sdk
adb shell dumpsys webviewupdate | findstr /i "Current"
adb shell settings put global verifier_verify_adb_installs 0   # (선택·본인 기기만) adb 설치 검증 경고 완화
```
OK 기준: `unauthorized`가 아니라 `device`. WebView가 130 이상이면 `env(safe-area-inset-*)` 계열 검증이 수월하다(구버전도 `safe=pad`로 커버).

### 9.7 Windows 특유의 함정

| 함정 | 대응 |
|---|---|
| `unzip`/`zip`이 없다 | `tar -tf x.apk`(Windows 10+ bsdtar는 zip을 읽는다) 또는 `python tools/apk_entrytool.py list` |
| 한글 콘솔 깨짐 | `chcp 65001`, `PYTHONUTF8=1`. **파일명은 ASCII**로 |
| 긴 경로 260자 제한 | `C:\dev\c2a` + `LongPathsEnabled=1` |
| CRLF | `.sh`는 Git Bash/WSL에서 실행, Python 스크립트는 `newline=""` |
| WSL2에서 USB adb | `usbipd` 없으면 안 붙는다 → **CLI·adb는 Windows 쪽에서**, WSL은 git/편집기만 |
| 백신이 `apksigner`를 느리게 | 빌드 폴더·SDK 폴더를 실시간 검사 예외 |
| 첫 Gradle 빌드 네트워크 | 사내/학교 프록시면 `gradle.properties`에 proxy 설정 |

### 9.8 세팅 완료 판정 스크립트

```powershell
python tools/env_check.py
# 출력 예:
# [OK] java 21.0.5      [OK] adb 1.0.41      [OK] apksigner 36.0.0
# [OK] zipalign         [OK] aapt2           [OK] python 3.12.8
# [OK] pillow 13.0.0    [OK] cryptography 49 [OK] esbuild 0.2x
# [--] template.apk 없음 → python tools/bake_template.py (P0-5에서 생성)
```
- `[NG]`가 하나라도 있으면 P0-1 착수 금지.
- `[--]`는 그 단계에서만 필요(예: `template.apk`는 P0-5 산출).

---

## 부록 A. AXML/ZIP 상수 요약 (P1-4 구현 시 책상 위에)

| 이름 | 값 | 비고 |
|---|---|---|
| `RES_XML_TYPE` | `0x0003` | 매니페스트 파일 헤더 |
| `RES_STRING_POOL_TYPE` | `0x0001` | flags `0x100`=UTF-8 |
| `RES_XML_RESOURCE_MAP_TYPE` | `0x0180` | attr resource id 배열 |
| `RES_XML_START_NAMESPACE` | `0x0100` / END `0x0101` | |
| `RES_XML_START_ELEMENT` | `0x0102` / END `0x0103` | 속성 크기 20B 고정 |
| `TYPE_REFERENCE` | `0x01` | `@mipmap/...` |
| `TYPE_STRING` | `0x03` | |
| `TYPE_INT_DEC` | `0x10` | versionCode |
| `TYPE_INT_BOOLEAN` | `0x12` | debuggable |
| `TYPE_INT_COLOR_*` | `0x1c~0x1f` | 스플래시 색(P1-4b) |
| `RES_TABLE_TYPE` | `0x0002` | arsc 파일 루트 |
| `RES_TABLE_PACKAGE_TYPE` | `0x0200` | 패키지 |
| `RES_TABLE_TYPE_TYPE` | `0x0201` | 타입(값이 여기 있다) |
| `RES_TABLE_TYPE_SPEC_TYPE` | `0x0202` | 건드리지 않음 |
| local file header | `0x04034b50` | |
| central dir | `0x02014b50` | |
| EOCD | `0x06054b50` | |
| 정렬 extra id | `0xD935` | zipalign 관례 |

## 부록 B. 폰에서 30초 안에 확인하는 "웹뷰 티" 7종

1. 첫 화면이 하얗게 번쩍이는가 → P0-3
2. 상태바가 회색 띠인가 → P0-3
3. `alert`가 "이 페이지에서..." 회색 박스인가 → P0-4
4. 노치에 제목이 걸리는가 → P0-3
5. 뒤로가기가 앱을 바로 끄는가 → P0-4
6. 파일 저장이 아무 반응 없는가 → P0-4
7. 글자를 드래그하면 파랗게 잡히는가 → P1-2(`--selectable`)

## 부록 C. 결정 기록(ADR)

| ADR | 결정 | 이유 | 되돌리는 비용 |
|---|---|---|---|
| 001 | 로컬 CLI 우선 | 폰에서 봐야 "앱 티"가 잡힌다. 서버 장애물(OOM·악성 HTML·키 관리)을 나중으로 | 낮음(엔진 재사용) |
| 002 | 경로 C(apksigner) 먼저 | 검증된 도구로 빨리 "설치되는 APK"에 도달 | 낮음 |
| 003 | 앱별 HKDF 파생키 + **인증서 영속** | 업데이트 가능 + 유출 반경 1앱. 인증서 미영속 시 업데이트 불가(실측) | 중간(키 회전 불가) |
| 004 | 적응형 아이콘 2장 | 런처 마스킹까지 네이티브 룩, 속도 손해 0 | 낮음 |
| 005 | JSX **사전** 트랜스파일 | 폰 오프라인·로딩 속도·Babel 2.9MB 제거 | 낮음 |
| 006 | **패키지 안정성 = 이름 기반**(`--fresh-package`로 분리) | 같은 앱을 고치면 **업데이트**여야 한다(데이터 유지). 설계 §8.4 #7의 충돌 회피는 명시적 선택으로 | 중간(패키지가 바뀌면 데이터 분리) |
| 007 | **절대 클래스명** | 패키지 값 패치와 dex 경로 분리(정정 1) | 낮음 |
| 008 | `versionCode`/`versionName` AGP 주입 | 소스 중복 기재 금지, 산출물 존재를 Gate로 확인(정정 2) | 낮음 |
| 009 | 스플래시 색 **arsc 4바이트 패치**(P1-4b) | 정적 리소스로는 "3중 테마색"이 불가능 | 중간(실패 시 고정색 폴백) |
| 010 | `minSdk 24` 유지 + `WRITE_EXTERNAL_STORAGE(maxSdk 28)` + **레거시 아이콘 5장 병행**(B1 A안) | 구기기 커버. 적응형만으로는 API 24/25에서 기본 아이콘. 권한 1개 추가를 설치 안내에 명시 | 중간(minSdk 29로 올리면 단순해짐) |
| 011 | `template.apk` **커밋** | CLI 사용자가 Android SDK 없이 `java`만으로 빌드 가능. sha256으로 드리프트 감지 | 낮음 |
| 012 | 브리지는 `@JavascriptInterface` **유지**(교체는 V1.5) | 서브프레임 경계 한계를 문서·설치 카드에 **사실대로** 적고, 메서드 7개·인자 검증·저장 상한으로 완화. `WebMessageListener` 전환은 전문 프로토콜 교체라 P0에 넣지 않는다 | 중간 |
| 013 | React 런타임 **UMD 18.3.1 자동 주입**(B9 A안) | React 19는 UMD를 안 낸다. 핵심 입력군을 거절하지 않으면서 빈 화면을 막는 가장 싼 길. `--strict-runtime`으로 중단 가능 | 낮음 |
| 014 | P2는 **localhost에서도 토큰 + Host/Origin 검증**(B11) | CORS는 쓰기 요청을 막지 못한다 — 사용자가 방문한 사이트가 빌드를 트리거할 수 있다 | 낮음 |
| 015 | 워커 병렬에서 **패키지 단위 잠금**(B12) | `versionCode` 중복·p12 이중 생성은 복구가 번거로운 사고다(업데이트 불가) | 낮음 |

## 부록 D. 설계 v2에 반영한 정정·패치 이력

| # | 위치 | 무엇을 고쳤나 | 근거 |
|---|---|---|---|
| 1 | §3.6, §10 | 인증서는 **영속 필요**(ECDSA 서명 난수로 DER 불일치) | `notes/c2a-cert-determinism-probe.py` 실측 |
| 2 | §7.1 | `android:name` 절대 클래스명 + 정정 2건 콜아웃 | dex 경로 vs manifest package |
| 3 | §7.1 | `versionCode`/`versionName`/`debuggable` 속성 명시 | P1-4 값 패치 대상 존재 보장 |
| 4 | §7.2, §7.2.1 | `assets/patch.json` → **`c2a_config.json`** + 스키마 | 셸이 읽는 단일 설정 |
| 5 | §7.7 | `IS_PENDING=1 → 복사 → 0` **전체 흐름** | 확정 ⑥ |
| 6 | §6.2 | `--selectable`/`--select-scope` 블록 | 확정 ⑦ |
| 7 | §4.3, 부록 B | JSX 사전 트랜스파일 분기 | 확정 ⑤ |
| 8 | §8.2 | 정렬을 ZIP writer에 내장 가능(검증은 `zipalign -c`) | P1-4c |
| 9 | §8.3 | `versionName` 행 추가 | P1-4a |
| 10 | §11 | JSX/`--selectable` 체크 항목 추가 | Gate 정합 |
| 11 | §13 | **확정**(미결 → 결정) | 이 문서 §0.1 |
| 12 | 부록 A | `--selectable`/`--select-scope`/`--jsx`/`--transpiler`/`--keep-work`/`--json` | CLI 표면 |
| 13 | 부록 A | `$C2A_HOME/keys/<pkg>.p12` | 정정 ③ |

---

## 부록 E. 이 문서에서 "아직 모르는 것" (P0/P1에서 확정할 목록)

| # | 미지 | 어디서 확정 | 실패 시 대안 |
|---|---|---|---|
| 1 | `apksigner` 실제 소요(초) | P1-4 Gate, P1-6 벤치 | C 유지, 제품 문구 조정 |
| 2 | 템플릿 APK 안 리소스 이름(`-v4` 접미 여부) | P0-1 Gate 7, P0-5 `contract` | `manifest.json`에 실제 이름 고정 |
| 3 | 이모지 폰트 strike 크기 | P1-3 | `--glyph` 폴백 |
| 4 | 적응형 아이콘 런처별 마스킹 | P0-5/P1-3 실기 | 레거시 아이콘은 **이미 함께 넣는다**(B1). 마스킹 차이는 `--icon-fit contain` 안내 |
| 5 | IME 인셋 이중 처리 여부(M139+) | P0-3 Gate | 판정 규칙은 설계 §7.5(M4) — 기준을 넘기면 `Type.ime()` 제거 또는 포함 중 하나로 고정 |
| 6 | `arsc` 색 패치가 모든 config에 적용되는지 | P1-4b | 고정색 + `SPLASH_COLOR_STATIC` 경고 |
| 7 | 무JVM 서명으로 400ms 이하 가능한지 | P1-6 | C 확정, `--engine d`는 실험 옵션 |
| 8 | Canvas 실제 산출물이 `<script type=module>`을 쓰는 비율 | P1-2 픽스처 확장 | 탐지 규칙 보강 |
| 9 | React 19 전용 API를 쓰는 입력의 비율(18 UMD로 안 돌아가는 경우) | P1-2 실사용 | `--react esm` 경로 구현 또는 경고만 |
| 10 | `android.enableResourceOptimizations=false`의 효과·리소스 엔트리 이름 보존 | P0-1 재시도 로그 + Gate 7 | **실측 경고**: AGP 9.5가 deprecated로 알렸고 current default는 `true`, AGP 9.0에서 제거 예정이라고 출력. SDK 위치 오류로 APK 전 중단되어 엔트리 이름은 **미측정**, G0-1 OPEN |
| 11 | AGP 9.5 내장 Kotlin 사용; KGP 최소 버전은 적용하지 않음 | P0-1 구성 실측: KGP 2.2.10 적용 시 중복 `kotlin` extension 충돌, 적용 제거 후 내장 `kotlin { compilerOptions { ... } }` 구성 통과 | 별도 KGP plugin alias/version 삭제. SDK 위치 오류로 Kotlin 컴파일은 미도달; G0-1 OPEN |
| 12 | `--icon-fit fullbleed`가 런처 원형 마스크에서 얼마나 잘리는가 | P1-3 `--icon-preview` + 실기 | 기본을 `safe`로 내리고 안내 |

---

## 부록 F. 2026-12-12 검토 반영 대장 (B1~B12 · M1~M12 · L)

> 검토 상세본의 항목이 **이 계획서 어디에 반영됐는지**의 색인이다. 설계 v2 쪽 색인은 설계 부록 D.

| 항목 | 이 계획서에 반영된 내용 | 위치 |
|---|---|---|
| B1 | 적응형 10장 + 레거시 5장 = 15장, `iconLegacy` 계약, placeholder 15장, Gate를 API 24/25까지 | §0.1④, §1.1, P0-1, P0-5, P1-3 |
| B2 | 고정 버전 표 + `libs.versions.toml`, wrapper 생성 0단계, `+` 금지, **AGP 표기 9.5.0 단일화**, settings·루트·app 스크립트 스펙. AGP 9.5 내장 Kotlin이 정본이므로 KGP plugin alias/version 삭제. 의존성 4개는 G0-1 `releaseRuntimeClasspath` 실측으로 확정: `evidence/g0-1-releaseRuntimeClasspath.txt` | **P0-1**(0단계·표·3개 빌드 스크립트·함정 9), §9.3 |
| B3 | `androidx.browser` 의존성 + `openCustomTab` 스펙, `Downloads.saf()`(**Intent `ACTION_CREATE_DOCUMENT`** — R2에서 CreateDocument 계약 폐기), launcher 등록 위치, `onPageFinished`는 `WebViewClient` | P0-1(의존성), P0-2, P0-4 |
| B4 | `zoom`/`dark` 분기 + Gate — **계획서 P0-5 Gate에도 `--zoom free`/`--dark off` 실제 확인 항목을 넣었다**(대장과 본문 일치) | P0-3(본문)·**P0-5(Gate)**, §2.1 |
| B5 | P0-5 Gate를 "활동 클래스 해석(부분)"으로 낮추고 최종 판정은 G1-4, **`applicationId`만 바꾸는 것이 정상 경로**(namespace 변경은 컴파일 파괴) | **P0-5 Gate·함정 4**, P0-1, G1-4 |
| B6 | `[build-system]`·`package-dir`·`package-data`·**`paths.py`(P1-0 파일 목록에 포함)** 탐색 규칙, **`template_manifest()` 우선순위**(APK의 형제 → 패키지 동봉), `C2A_HOME` 통일, Makefile 폐기 | **P1-0**, §1.1, §2.2, 전 문서 표기 |
| B7 | 부분 문자열 금지·참조 카운트·`SORTED_FLAG`·UTF-8 이중 길이·`rawValue=NO_INDEX` + 테스트·Gate | **P1-4a**, G1-4 테스트/함정 |
| B8 | arsc "재생성 금지, 4바이트 패치본만 STORED+정렬 교체", 정렬 패딩 우선순위 | **P1-4b·P1-4c**, G1-4 테스트 |
| B9 | React 런타임 단계(4단계), UMD 18.3.1, `--strict-runtime` `E0205`, import map 병합·bare import 매핑 | **P1-2**, P1-1, §0.1⑩, §2.1, G1-2 |
| B10 | `--max-sdk-version` 제거, p12 alias/비밀번호 단일 출처, Windows `icacls`/DPAPI | **P1-4 sign**, P1-5, P1-0(state) |
| B11 | Host/Origin 검증 + 항상 토큰(`E0006~0008`), 프리뷰 CSP 의도 | **P2-1**, G2-1, P2-3 |
| B12 | **패키지별 상태 파일 `state/<pkg>.json` 확정** + 같은 패키지만 `locks/<pkg>.lock`으로 직렬화, 전역 `state.json` 폐기·마이그레이션 | **P2-2**, **P1-0(state)**, §2.2, G1-0/G2-2 |
| M1 | 브리지 실제 경계 서술 + 완화 + ADR-012 | **P0-4**, ADR |
| M2 | transferId·100MB·60초 정리·abort | **P0-4**(C2ABridge/Downloads), G0-4, 설계 §6.2/§7.7 |
| M3 | acceptTypes·다중·capture·취소 null | **P0-4**, G0-4 |
| M4 | IME 분기·재주입·이중 축소 판정 | **P0-2**(onPageFinished), **P0-3**, G0-3 |
| M5 | **P0-0 신설**(픽스처·env_check 선행) | §0.4, §3 P0-0, §8 일정 |
| M6 | CLI 누락 옵션·`report.build.engine`·에러/종료 코드 일치 | §2.1, §2.3, **§2.5 errors.py** |
| M7 | `slug` 정규화·4hex 유도·덮어쓰기 경고 | **§1.3**, §2.1 |
| M8 | 상대 참조 확장(이미지/srcset/url/fetch), `max-width` 오탐 제거 | **P1-1**, G1-1 |
| M9 | fit 분리(fullbleed vs safe)·`--icon-fit`·`--icon-preview` | **P1-3**, §2.1, G1-3 |
| M10 | `@esbuild/win32-x64` | §9.4 |
| M11 | `/res/` 핸들러 제거 | **P0-2**, §0.2, P0-2 함정6 |
| M12 | 설치 카드 권한 목록을 실제와 일치 | **P2-3**, P0-1 함정6, 설계 §12 |
| L | 경고 코드 대장·`allowBackup` 규칙·일정(P0-0 추가)·`enableResourceOptimizations` deprecated 실측 경고·`+` 금지 | §2.8, P0-1(manifest/xml), §8, §9.3, 부록 E |

---

## 부록 G. 2026-12-12 재검토(R1~R6 + 소소한 것 7건) 반영 대장

> `attachments/2026-12-12/c2a 재검토 상세본-d3987a6e99904822944c72d8640d111a.md`의 잔여 항목 색인이다. 설계 쪽 색인은 설계 부록 D의 R행.

| 항목 | 무엇을 고쳤나 | 위치 |
|---|---|---|
| **R1** | `06-react-global-no-runtime`을 **P1 전용 픽스처**로 명시 분리. G0-0에서 "01~06 콘솔 에러 0" 항목을 **01~05**로 바꾸고 06은 "존재하되 제외" 항목으로 뒤집었다. P0 완료 정의·P0-0 제목/목적/검증/함정 2도 5종+1로 재작성. 최종 체크리스트(20항목)와 매트릭스·벤치 입력은 **6종(P0 5 + P1 React 1)** 으로 통일 | §0.2, §3 P0, **P0-0**, P1-1 Gate, P1-6, §6, §8, 부록 |
| **R2** | SAF 경로에서 `finally { tx.file.delete() }` 제거 → **콜백 안에서만 회수**(성공·취소·실패). `pendingSaf` 1건 제한(`safBusy`)을 **코드로** 넣고 두 번째는 토스트로 거절. **`Intent(ACTION_CREATE_DOCUMENT)` 직접 생성 + `StartActivityForResult`**로 확정해 `CreateDocument(mime)` 고정과 섞지 않았다 | **P0-4**(`Downloads.kt`·SAF 수신부·함정 8·9), G0-4 |
| **R3** | `backup_rules.xml`/`data_extraction_rules.xml` **전문**을 적고 `domain="file" path="."` → **`domain="root" path="app_webview/"`** 로 정정(두 파일 모두·`cloud-backup`/`device-transfer`). `--no-backup`을 **P1-4 `manifest.py` 값 표에 `android:allowBackup`(bool)** 로 추가하고 "속성이 산출물에 존재" Gate + 값 대조 Gate를 넣었다 | **P0-1**(xml 전문·⚑ 실측), **P1-4**(값 표), G0-1/G1-4 |
| **R4** | 제거 목록에 **`c2a-react-dom`** 추가(둘 다), 주입 위치를 `<head>` 끝 → **`<meta charset>` 직후/첫 `<script>` 앞**으로 바꾸고 앵커 3단 규칙을 표로 고정. `--react-version`은 **18.x만**(`19` → `E0207`). 문서에서 뒤집혀 있던 단계 번호(5→4)를 본문 순서까지 바로잡고 4→5(viewport)로 재배열 | **P1-2**(처리 순서·4단계·5단계), G1-2, §2.1, §2.5 |
| **R5** | `icacls`를 `/grant:r "%USERNAME%:(R,W)"` **단일 인자**로 수정하고, 두 개를 주면 첫 ACE가 교체되는 이유를 명시 | **P1-0**(state.py 규칙 2) |
| **R6** | `ALLOWED_HOSTS`를 상수에서 **`build_allowed_hosts(host, port)`** 로 바꿔 `--port`·LAN IP를 따라가게 했다. SSE·다운로드 링크는 헤더를 못 붙이므로 **HttpOnly 세션 쿠키 확정**(`?t=`는 `GET /`에서 쿠키를 심을 때만, `/api/*`는 받지 않음). G2-3의 옛 문구를 **자동 생성 토큰 규칙**으로 교체. `E0006~E0008`을 §2.5 대장에 추가 | **P2-1**(미들웨어·인증 표), G2-1, **§2.5**, **P2-3/G2-3** |
| 소소-1 | `transferId` 문자셋 `^[A-Za-z0-9_-]{1,32}$` (임시 파일명 `../` 주입 차단) | P0-4(C2ABridge), G0-4 |
| 소소-2 | abort 시 **큐 앞에서 취소 플래그**(`aborted`)를 먼저 세워 잔여 조각의 publish 방지 | P0-4(Downloads), G0-4 |
| 소소-3 | `publish`/`saf` 예외를 io 스레드에서 catch + 토스트(앱 안 죽음) | P0-4, G0-4 |
| 소소-4 | P0-4의 `onPageFinished` 스니펫을 **`AssetClient`(P0-2)** 절로 이동(clearHistory 포함), MainActivity에는 주석만 | **P0-2**, P0-4 |
| 소소-5 | `report.json` `permissions`를 `{name, maxSdkVersion}` 객체 배열로(M12 실제와 일치) | §2.3 |
| 소소-6 | `--fresh-package`(flag) + `--package-salt <4hex>`로 **argparse 형태 단일 확정** | §1.3, §2.1 |
| 소소-7 | 분석기 함정 2("상대 `.js`는 `src=`만")를 **M8 확장 규칙과 일치**하도록 정정 | **P1-1 함정 2** |
