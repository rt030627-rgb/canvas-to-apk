# c2a

Gemini Canvas·Claude Artifacts 등에서 만든 HTML 앱을 프로젝트 폴더나 ZIP과 함께 Android APK로 바꾸고, 로컬 웹 UI 또는 데스크톱 앱에서 빌드하는 도구입니다.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[English README](README.md)

## 미리보기

로컬 웹 UI에 HTML을 불러오면 빌드를 시작하기 전에 Android 기기 크기에 맞춘 미리보기가 표시됩니다.

![c2a 한국어 UI: HTML·폴더·ZIP 입력, 앱 프로필·가상 D패드, 도구가 없어 빌드 및 설치가 비활성화된 ADB 설정, 샘플 앱 미리보기](docs/images/c2a-web-ui-ko.png)

## 주요 기능

- **HTML 또는 프로젝트에서 APK까지:** 단일 HTML, 프로젝트 폴더 또는 ZIP 압축 파일로 APK를 빌드하며 프로젝트 내부 상대 경로를 유지합니다. HTML이 여러 개면 진입 HTML을 직접 선택합니다.
- **휴대폰·태블릿 프리뷰:** HTML을 불러오거나 편집하면서 휴대폰·태블릿 크기 프레임에서 Android 화면을 근사해 확인합니다.
- **영어·한국어 UI:** 언제든 언어를 전환할 수 있고, 선택한 언어는 다음 실행에도 저장됩니다.
- **서명 관리 자동화:** c2a가 앱 서명용 키스토어를 자동으로 만들고 관리합니다.
- **선택형 가상 D패드:** 키보드만으로 조작하는 앱에 화면 조작 오버레이를 켤 수 있습니다. 검사에서 제안할 수 있지만 자동으로 켜지지는 않습니다.
- **작업 방식 선택:** Windows/Linux 데스크톱 앱, 브라우저 기반 로컬 UI 또는 명령줄에서 사용할 수 있습니다.
- **별도 데스크톱 앱 내보내기:** 웹 UI 또는 CLI에서 Windows 폴더/ZIP, Linux `tar.gz` 앱을 만들 수 있습니다.
- **프로필 기반 앱 정체성:** 기존 앱을 다시 빌드할 때 저장된 프로필을 직접 선택합니다. HTML 메타데이터로 앱 이름을 미리 채우고 빌드 전 inspect 경고를 확인할 수 있습니다.
- **휴대폰 전달 또는 설치:** 빌드 후 임시 QR 다운로드 공유를 시작하거나 USB로 연결한 Android 기기를 선택해 ADB 빌드·설치를 진행할 수 있습니다.
- **선택형 셸 설정 3개:** 고급 옵션에서 화면 켜짐 유지, 미디어 자동 재생, 가상 D패드를 켤 수 있습니다. 모두 기본값은 꺼짐입니다.

## 설치 및 시작

### v0.4.0 준비 기능 (미발행)

현재 소스에는 휴대폰·태블릿 프리셋 프리뷰, Windows/Linux 데스크톱 앱 내보내기, 지원 CDN 리소스를 위한 선택형 `--offline-bundle`이 포함됩니다. 아직 공개되지 않은 변경이므로 아래 다운로드 링크는 마지막 공개 릴리스인 v0.3.0을 계속 가리킵니다.

### 데스크톱 앱

[v0.3.0 릴리스](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.3.0)에서 운영체제에 맞는 설치 파일을 받으세요.

- **Windows:** `.exe` 설치 프로그램을 실행합니다.
- **Ubuntu/Debian:** `.deb` 패키지를 설치합니다. 예: `sudo apt install ./c2a_0.3.0_amd64.deb`
- **기타 Linux:** `.AppImage`에 실행 권한을 주고 실행합니다.
  ```bash
  chmod +x ./c2a_0.3.0_amd64.AppImage
  ./c2a_0.3.0_amd64.AppImage
  ```

### Python CLI와 로컬 웹 UI

Python 3.11 이상이 필요합니다. [v0.3.0 릴리스](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.3.0)에서 `c2a-0.3.0` wheel을 받은 뒤 웹 UI 추가 기능과 함께 설치하고 Android 빌드 도구와 Java 17을 준비합니다.

```bash
python -m pip install "./c2a-0.3.0-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

`c2a serve`가 출력한 로컬 주소를 브라우저에서 여세요. 기본 서버는 이 컴퓨터에서만 접속할 수 있습니다. 토큰이 포함된 주소를 공유하지 말고, 사용을 마치면 `Ctrl+C`로 서버를 종료하세요.

### 웹 UI 사용 순서

독립 HTML 파일을 불러오거나 프로젝트 폴더를 선택하고, HTML과 로컬 에셋이 든 ZIP을 업로드할 수 있습니다. 프로젝트 내부 상대 경로는 유지됩니다. HTML 파일이 여러 개면 진입 HTML을 직접 선택하세요. 루트에 `index.html` 하나만 있는 경우에는 기본 진입 파일로 제안될 수 있습니다. 제안된 앱 이름과 inspect 경고를 확인하고, 기존 앱을 업데이트하려면 프로필을 직접 선택하세요. 키보드만으로 조작하는 앱에는 **고급 옵션**에서 **가상 D패드**를 켤 수 있습니다. 검사가 이 옵션을 제안할 수 있지만 자동 적용하지 않습니다. APK를 빌드한 다음 다운로드하거나 **휴대폰으로 보내기**를 선택합니다. QR 전달을 사용하려면 휴대폰과 PC가 서로 접속할 수 있는 같은 Wi-Fi에 연결돼 있어야 합니다. USB 설치는 USB 디버깅을 켜고 휴대폰의 승인 요청을 허용한 뒤, 기기 목록을 새로고침하고 기기를 선택해 **빌드 및 설치**를 누르세요. v0.4.0 소스의 프리뷰에는 휴대폰·태블릿 크기 프리셋이 있고, Windows/Linux 앱을 만드는 별도 **데스크톱 내보내기**도 제공합니다. UI의 **가이드** 버튼에서도 APK 절차를 확인할 수 있습니다. 네트워크·서명 키·ADB·inspect·데스크톱 런타임 경계는 [알려진 한계](docs/known-limitations.ko.md)를 참고하세요.

고급 옵션의 **화면 켜짐 유지**, **미디어 자동 재생 허용**, **가상 D패드**는 모두 직접 켜야 적용됩니다. 화면 켜짐 유지는 배터리 소모를 늘릴 수 있고, 미디어 자동 재생은 소리를 포함해 재생을 시작할 수 있습니다. inspect는 자동 재생 요소나 키보드 전용 조작을 감지해 관련 옵션을 제안할 수 있지만 자동으로 적용하지 않습니다.

### 별도 데스크톱 앱 내보내기

v0.4.0 소스는 웹 UI 또는 `c2a desktop`에서 Windows 폴더/ZIP이나 Linux `tar.gz` 앱을 내보냅니다. 필수 데스크톱 ID는 앱의 WebView 저장소 공간을 정합니다. 서로 다른 앱이 같은 ID를 쓰면 `localStorage` 등 저장소를 공유할 수 있으므로 앱별 데이터를 분리하려면 서로 다른 ID를 사용하세요. `--offline-bundle`은 선택 기능이며 지원 CDN 리소스를 내려받아 포함합니다. 외부 이미지와 미디어는 포함하지 않습니다. `app/icon.png`는 실행 중 창 아이콘만 바꾸고, 미리 빌드한 Windows `.exe`의 내장 아이콘은 바꾸지 않습니다.

```bash
c2a desktop ./my-project/ --entry pages/main.html --platform linux --format tar.gz --desktop-id my-project --out ./my-project.tar.gz --offline-bundle
```

CLI는 HTML 파일, 프로젝트 폴더 또는 ZIP을 입력으로 받을 수 있습니다. 프로젝트에 HTML이 여러 개라면 프로젝트 상대 경로로 `--entry`를 지정합니다.

```bash
c2a build ./my-app.html --name "My App" --out ./out
c2a build ./my-project/ --entry pages/main.html --name "My App" --out ./out
c2a build ./my-project.zip --entry pages/main.html --name "My App" --out ./out
```

`c2a setup`은 공식 배포처에서 Android Build Tools 36.0.0과 Temurin JRE 17을 설치합니다. Android Studio를 사용 중이면 SDK Manager에서 필요한 도구를 설치할 수 있습니다. [Android SDK 안내](https://developer.android.com/tools)를 참고하세요. 신뢰할 수 있는 HTML만 패키지하세요. HTML 앱은 외부 스크립트와 원격 리소스를 불러와 실행할 수 있습니다.

## 소스에서 빌드

개발에는 Python 3.11 이상이 필요합니다. 데스크톱 앱 빌드에는 Node.js 20 이상과 stable Rust도 필요하며, Linux에서는 [desktop/README.md](desktop/README.md)에 안내된 Tauri/WebKitGTK 개발 패키지도 설치해야 합니다.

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
- [Known limitations (English)](docs/known-limitations.md)
- [알려진 한계 (한국어)](docs/known-limitations.ko.md)
- [v0.4.0 릴리스 노트 초안](docs/release-notes-v0.4.0.md)
- [데스크톱 빌드 안내](desktop/README.md)
- [서드파티 고지](THIRD_PARTY_NOTICES.md)
- [Android SDK 안내](https://developer.android.com/tools)

## 라이선스

c2a 소스 코드는 MIT License입니다. 번들 글꼴과 설치 안내 이미지는 별도 라이선스를 따릅니다. 출처와 재배포 조건은 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)를 확인하세요.
