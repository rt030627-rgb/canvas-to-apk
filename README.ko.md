# c2a

단일 HTML 앱, 프로젝트 폴더 또는 ZIP을 Android APK로 변환합니다. Windows/Linux 데스크톱 앱, 로컬 웹 UI 또는 CLI에서 사용할 수 있습니다.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[English README](README.md)

## 미리보기

로컬 웹 UI에 HTML을 불러오면 빌드를 시작하기 전에 Android 기기 크기에 맞춘 미리보기가 표시됩니다.

![c2a 한국어 UI: HTML·폴더·ZIP 입력, 앱 프로필·가상 D패드, 도구가 없어 빌드 및 설치가 비활성화된 ADB 설정, 샘플 앱 미리보기](docs/images/c2a-web-ui-ko.png)

## 주요 기능

- **HTML에서 Android APK까지:** 단일 HTML, 프로젝트 폴더 또는 ZIP으로 빌드하며 프로젝트 내부 상대 경로를 유지합니다. HTML이 여러 개면 `--entry`로 진입 파일을 선택합니다.
- **CDN·Google Fonts·ESM 오프라인 번들링:** `--offline-bundle`을 켜면 지원 CDN 리소스, Google Fonts CSS/`.woff2`, 지원되는 정적 ESM 그래프를 로컬 자산으로 저장합니다. 모듈 상대 경로는 리다이렉트 후 최종 응답 URL 기준으로 해석하며 cycle과 그래프 한도를 보고합니다. 폰트 실패 시 `--font-failure-policy strict`는 빌드를 중단하고, `--font-failure-policy warn-fallback`은 경고와 시스템 글꼴 대체로 계속합니다. 계산형 import와 미지원·안전하지 않은 참조는 fail-closed로 차단합니다.
- **오프라인 번들 실패 원인 표시:** E0201 로그에 대표 미해결 URL과 실패 사유, 초과한 한도를 표시합니다.
- **데스크톱 위젯:** 데스크톱 내보내기에서 `transparent`, `always_on_top`, `frameless` 창 설정을 지원하며 CLI에서는 `--transparent`, `--always-on-top`, `--frameless`로 켭니다.
- **휴대폰·태블릿 미리보기 및 다국어 UI:** 화면 배치를 근사해 확인하고 영어·한국어를 전환할 수 있습니다.
- **프로필·서명 관리:** 기존 앱 업데이트 전에 프로필을 직접 선택하며, 앱 서명 키는 컴퓨터별로 관리합니다.
- **휴대폰 전달과 선택형 제어:** USB ADB 빌드·설치 또는 임시 QR 다운로드 공유를 사용할 수 있습니다. 화면 켜짐 유지, 미디어 자동 재생, 가상 D패드는 직접 켜야 합니다.

## 설치 및 빠른 시작

아래 다운로드는 모두 정식 [v0.5.0 릴리스](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.5.0)에서 제공됩니다. 릴리스에는 CLI wheel과 `SHA256SUMS`도 포함돼 있습니다.

### 데스크톱 앱 실행

운영체제에 맞는 설치 파일을 받아 설치한 다음 시작 메뉴 또는 애플리케이션 메뉴에서 **c2a**를 실행하세요.

- **Windows x64:** [c2a_0.5.0_x64-setup.exe](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_x64-setup.exe)
- **Ubuntu/Debian:** [c2a_0.5.0_amd64.deb](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_amd64.deb) — `sudo apt install ./c2a_0.5.0_amd64.deb`로 설치합니다.
- **호환 Linux 배포판:** [c2a_0.5.0_amd64.AppImage](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a_0.5.0_amd64.AppImage) — `chmod +x ./c2a_0.5.0_amd64.AppImage` 후 `./c2a_0.5.0_amd64.AppImage`를 실행합니다.

HTML 파일, 프로젝트 폴더 또는 ZIP을 열고 앱 이름과 진입 파일을 확인한 뒤 **APK 만들기**를 선택하세요. 휴대폰·태블릿 미리보기와 별도 데스크톱 내보내기도 제공됩니다.

### CLI와 로컬 웹 UI

Python 3.11 이상이 필요합니다. 릴리스에서 [`c2a-0.5.0-py3-none-any.whl`](https://github.com/rt030627-rgb/canvas-to-apk/releases/download/v0.5.0/c2a-0.5.0-py3-none-any.whl)을 받고 웹 UI 추가 기능과 함께 설치하세요.

```bash
python -m pip install "./c2a-0.5.0-py3-none-any.whl[web]"
```

Android Build Tools 36.0.0과 Java 17을 준비하고 APK를 빌드합니다.

```bash
c2a setup
c2a build ./my-app.html --name "내 앱" --out ./out
```

로컬 웹 UI는 `c2a serve`로 실행한 뒤 출력된 주소를 여세요. 기본 서버는 이 컴퓨터에서만 접속할 수 있습니다. 토큰이 포함된 주소를 공유하지 말고, 사용을 마치면 `Ctrl+C`로 서버를 종료하세요.

### 오프라인 리소스와 데스크톱 내보내기

지원 CDN 또는 Google Fonts 리소스를 오프라인으로 포함하려면 `--offline-bundle`을 켜세요. 폰트 실패 시 대체 동작이 필요하면 정책을 명시합니다.

```bash
c2a build ./my-project/ --entry pages/main.html --name "내 앱" --out ./out --offline-bundle --font-failure-policy warn-fallback
```

Windows 위젯 내보내기는 `c2a desktop`에 데스크톱 전용 창 옵션을 추가합니다.

```bash
c2a desktop ./my-project/ --platform windows --format zip --desktop-id my-project --out ./my-project.zip --transparent --always-on-top --frameless
```

`localStorage` 등 WebView 저장소를 분리할 앱에는 서로 다른 `--desktop-id`를 사용하세요.

## 지원 플랫폼 및 알려진 제약

- Android APK의 최소 지원 API는 **24**입니다. 단일 HTML, 프로젝트 폴더, ZIP을 입력할 수 있고 프로젝트 내부 상대 자산을 유지합니다.
- 데스크톱 내보내기 대상은 WebView2가 있는 x86-64 Windows 10 1709 이상 및 Windows 11, 그리고 `libwebkit2gtk-4.1`을 사용하는 Ubuntu 22.04 이상·Debian 12 이상·Fedora 37 이상 Linux입니다.
- `--offline-bundle`은 선택 기능이며 허용 목록에 있는 지원 리소스만 가져옵니다. 외부 이미지·미디어는 계속 원격에 남습니다. 계산형/문자열이 아닌 import, 해석할 수 없는 specifier, 보안 정책 위반은 조용히 건너뛰지 않고 차단합니다.
- 서명 키는 컴퓨터별 로컬 키입니다. 다른 키로 만든 APK는 원래 키로 서명한 앱을 업데이트할 수 없습니다. Android WebView `localStorage`의 앱 삭제·재설치 후 동작은 검증되지 않았습니다. 저장소를 분리할 데스크톱 앱에는 고유 ID를 사용하세요.
- 제품 템플릿의 Windows 설치·실행, SmartScreen/SAC, WebView2 실기 검사와 Linux 배포판별 실행 검사는 아직 남아 있습니다. CI는 자동 검사이며 소유자 PC 실기 검증을 대신하지 않습니다. 최신 상태는 [v0.5.0 릴리스 노트](docs/release-notes-v0.5.0.md)를 확인하세요.

전체 호환성 세부 사항은 [알려진 한계](docs/known-limitations.ko.md)를 확인하세요.

신뢰할 수 있는 HTML만 패키지하세요. HTML 앱은 외부 스크립트를 실행할 수 있고 클라이언트에 포함된 API 키는 앱이나 소스에서 추출될 수 있습니다.

## 소스에서 빌드

개발에는 Python 3.11 이상이 필요합니다. 데스크톱 앱 빌드에는 Node.js 20 이상과 stable Rust도 필요하며, Linux에서는 [desktop/README.md](desktop/README.md)에 안내된 Tauri/WebKitGTK 개발 패키지를 설치해야 합니다.

```bash
python -m pip install -e ".[dev,web]"
PYTHONPATH=cli:. pytest -q
ruff check .
python tools/verify_template.py
```

데스크톱 설치 파일은 대상 운영체제에서 빌드하세요.

```powershell
# Windows PowerShell: NSIS 설치 프로그램
powershell -ExecutionPolicy Bypass -File desktop/scripts/build-windows.ps1
```

```bash
# Linux: .deb 및 .AppImage 패키지
./desktop/scripts/build-linux.sh
```

빌드 산출물은 `desktop/src-tauri/target/release/bundle/` 아래에 생성됩니다.

## 문서

- [English README](README.md)
- [v0.5.0 릴리스 노트](docs/release-notes-v0.5.0.md)
- [데스크톱 빌드 안내](desktop/README.md)
- [서드파티 고지](THIRD_PARTY_NOTICES.md)
- [Android SDK 안내](https://developer.android.com/tools)

## 라이선스

c2a 소스 코드는 MIT License입니다. 번들 글꼴과 기타 서드파티 자산은 별도 조건을 따를 수 있으므로 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.
