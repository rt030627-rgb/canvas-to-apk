# c2a

Gemini Canvas·Claude Artifacts 등에서 만든 단일 HTML 앱을 Android APK로 바꾸고, 로컬 웹 UI 또는 데스크톱 앱에서 빌드하는 도구입니다.

[![CI](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rt030627-rgb/canvas-to-apk/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rt030627-rgb/canvas-to-apk?display_name=tag)](https://github.com/rt030627-rgb/canvas-to-apk/releases)
[![License: MIT](https://img.shields.io/github/license/rt030627-rgb/canvas-to-apk)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

[English README](README.md)

## 미리보기

로컬 웹 UI에 HTML을 불러오면 빌드를 시작하기 전에 Android 기기 크기에 맞춘 미리보기가 표시됩니다.

![HTML 앱과 라이브 프리뷰를 불러온 c2a 한국어 UI](docs/images/c2a-web-ui-ko.png)

## 주요 기능

- **HTML에서 APK까지 한 번에:** 단일 HTML 파일을 선택하고 앱 이름과 옵션을 설정한 뒤 서명된 APK를 빌드합니다.
- **빌드 전 라이브 프리뷰:** HTML을 불러오거나 편집하면서 기기 크기의 프레임에서 결과를 확인합니다.
- **영어·한국어 UI:** 언제든 언어를 전환할 수 있고, 선택한 언어는 다음 실행에도 저장됩니다.
- **서명 관리 자동화:** c2a가 앱 서명용 키스토어를 자동으로 만들고 관리합니다.
- **작업 방식 선택:** Windows/Linux 데스크톱 앱, 브라우저 기반 로컬 UI 또는 명령줄에서 사용할 수 있습니다.

## 설치 및 시작

### 데스크톱 앱

[v0.1.6 릴리스](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.1.6)에서 운영체제에 맞는 설치 파일을 받으세요.

- **Windows:** `.exe` 설치 프로그램을 실행합니다.
- **Ubuntu/Debian:** `.deb` 패키지를 설치합니다. 예: `sudo apt install ./c2a_0.1.6_amd64.deb`
- **기타 Linux:** `.AppImage`에 실행 권한을 주고 실행합니다.
  ```bash
  chmod +x ./c2a_0.1.6_amd64.AppImage
  ./c2a_0.1.6_amd64.AppImage
  ```

### Python CLI와 로컬 웹 UI

Python 3.11 이상이 필요합니다. [v0.1.6 릴리스](https://github.com/rt030627-rgb/canvas-to-apk/releases/tag/v0.1.6)에서 `c2a-0.1.6` wheel을 받은 뒤 웹 UI 추가 기능과 함께 설치하고 Android 빌드 도구와 Java 17을 준비합니다.

```bash
python -m pip install "./c2a-0.1.6-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

`c2a serve`가 출력한 로컬 주소를 브라우저에서 여세요. 기본 서버는 이 컴퓨터에서만 접속할 수 있습니다. 토큰이 포함된 주소를 공유하지 말고, 사용을 마치면 `Ctrl+C`로 서버를 종료하세요.

웹 UI 대신 CLI에서 바로 빌드하려면 다음 명령을 사용합니다.

```bash
c2a build ./my-app.html --name "My App" --out ./out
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
- [데스크톱 빌드 안내](desktop/README.md)
- [서드파티 고지](THIRD_PARTY_NOTICES.md)
- [Android SDK 안내](https://developer.android.com/tools)

## 라이선스

c2a 소스 코드는 MIT License입니다. 번들 글꼴과 설치 안내 이미지는 별도 라이선스를 따릅니다. 출처와 재배포 조건은 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)를 확인하세요.
