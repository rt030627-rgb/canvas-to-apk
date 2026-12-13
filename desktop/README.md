# c2a 데스크톱 빌드

## 개발 환경

빌드 호스트에는 Python 3.11+, PyInstaller, Node.js, Rust가 필요합니다. c2a 웹 의존성을 포함해 저장소 루트에서 `pip install -e ".[web]"`을 실행하고, `desktop/`에서 `npm ci`를 실행합니다.

## Linux 개발 빌드

`desktop/`에서 `npm run build:sidecar`로 `src-tauri/binaries/c2a-sidecar-<target-triple>`을 만든 뒤 `npm run tauri -- build --no-bundle`을 실행합니다. 첫 빌드는 Rust 의존성을 내려받습니다.

## Windows NSIS 인스톨러

PyInstaller는 실행 중인 Python 호스트의 OS/아키텍처용으로만 사이드카를 생성합니다. Windows x64 인스톨러는 Windows x64 PC 또는 Windows x64 GitHub Actions 러너에서 위 의존성을 설치한 뒤 다음 명령으로 빌드합니다.

```powershell
cd desktop
npm ci
npm run tauri -- build --bundles nsis
```

Tauri 설정은 사용자별 설치(`currentUser`)를 기본으로 하며, 사이드카 데이터는 `%LOCALAPPDATA%\c2a` 아래에 둡니다. Linux에서는 `$XDG_DATA_HOME/c2a`(미설정 시 `~/.local/share/c2a`)를 사용합니다.
