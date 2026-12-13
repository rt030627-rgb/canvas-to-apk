# c2a

Gemini Canvas·Claude Artifacts 등에서 만든 단일 HTML 앱을 Android APK로 바꾸고, 로컬 웹 UI 또는 데스크톱 앱에서 빌드하는 도구입니다.

## 일반 사용자 설치

### 데스크톱 앱

GitHub Releases에서 사용하는 운영체제에 맞는 설치 파일을 받으세요.

- **Windows:** `.exe` 설치 프로그램을 실행합니다.
- **Ubuntu/Debian:** `.deb` 파일을 설치합니다. 예: `sudo apt install ./c2a_0.1.1_amd64.deb`
- **기타 Linux:** `.AppImage` 파일에 실행 권한을 주고 실행합니다. 예: `chmod +x ./c2a_0.1.1_amd64.AppImage && ./c2a_0.1.1_amd64.AppImage`

### Python CLI와 웹 UI

Python 3.11 이상에서 배포 wheel을 설치한 뒤 Android 빌드 도구를 준비합니다.

```powershell
python -m pip install "./c2a-0.1.1-py3-none-any.whl[web]"
c2a setup
c2a doctor
c2a serve
```

`c2a setup`은 공식 출처의 Android Build Tools 36.0.0과 Temurin JRE 17을 내려받아 설치합니다. Android Studio를 이미 사용한다면 SDK Manager로 필요한 도구를 설치할 수 있습니다. [Android SDK 안내](https://developer.android.com/tools)를 참고하세요.

`c2a serve`가 출력하는 로컬 주소를 브라우저에서 여세요. 기본 서버는 이 PC에서만 접속할 수 있으며, 주소에 포함된 토큰은 다른 사람과 공유하지 마세요. 기본값을 바꾸지 않았다면 `Ctrl+C`로 서버를 종료합니다.

## 개발 및 로컬 빌드

Python 3.11 이상, Node.js 20 이상, Rust stable이 필요합니다. 개발 환경을 설치하고 검증합니다.

```bash
python -m pip install -e ".[dev,web]"
python -m pytest
ruff check .
python tools/verify_template.py
```

데스크톱 패키지는 대상 OS에서 빌드하세요. Python·PyInstaller·Node·Rust가 필요하며, Linux에서는 Tauri 빌드용 WebKitGTK 개발 패키지도 필요합니다.

```powershell
# Windows PowerShell: NSIS .exe 설치 프로그램
powershell -ExecutionPolicy Bypass -File desktop/scripts/build-windows.ps1
```

```bash
# Linux: .deb 및 .AppImage
./desktop/scripts/build-linux.sh
```

산출물은 `desktop/src-tauri/target/release/bundle/` 아래에 생성됩니다. `desktop/src-tauri/tauri.conf.json`의 버전과 각 패키지 메타데이터는 `0.1.1`으로 맞춰져 있습니다.

## 라이선스

c2a 소스 코드는 MIT License입니다. 번들 글꼴과 설치 안내 이미지는 별도 라이선스를 따릅니다. 출처와 재배포 조건은 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)를 확인하세요.
