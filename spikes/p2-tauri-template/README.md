# c2a v0.4 P2 Tauri 템플릿 스파이크

이 디렉터리는 기존 `desktop/` 제품 코드와 분리된 일회성 검증용 Tauri v2 호스트입니다. c2a 본체 빌드나 웹 UI 구현은 포함하지 않습니다. 실행 시 옆의 `app/desktop.json`을 먼저 읽고 ID를 검증하며, `app/www/`는 `c2a-spike://` 프로토콜로만 제공합니다. `app/icon.png`는 `c2a-spike://localhost/__icon.png` 한 경로로 읽습니다. `file://`은 사용하지 않습니다.

Tauri의 빌드 컨텍스트에 필요한 고정 `icons/icon.png`와 `runtime-assets/index.html`은 템플릿 빌드 리소스입니다. 전자는 템플릿 자체의 고정 아이콘이고 후자는 내보내기 앱이 아닌 빈 부트스트랩 안내 페이지입니다. 앱마다 바뀌는 실제 콘텐츠는 `app/` 안에만 두며, 앱별 아이콘은 런타임 custom protocol에서 `app/icon.png`로 읽습니다.

매니페스트의 `id`를 Tauri 시작 전에 검증하고, 이 ID만 `WebviewWindowBuilder::data_directory`의 경로 요소로 사용합니다. Linux GUI 스모크 도구는 임시 앱 폴더·데이터 폴더·홈 디렉터리를 만들고, localStorage 저장 후에는 프로세스를 종료한 다음 다시 실행합니다.

## 재현

저장소 루트에서 Rust, Tauri Linux prerequisites, `pkg-config`, `xvfb-run`이 준비된 환경에서 실행합니다.

```sh
cargo fmt --manifest-path spikes/p2-tauri-template/Cargo.toml -- --check
cargo test --locked --manifest-path spikes/p2-tauri-template/Cargo.toml
cargo clippy --locked --manifest-path spikes/p2-tauri-template/Cargo.toml --all-targets -- -D warnings
CARGO_TARGET_DIR=/tmp/c2a-p2-spike-target cargo build --locked --manifest-path spikes/p2-tauri-template/Cargo.toml
xvfb-run -a python3 spikes/p2-tauri-template/scripts/run_linux_smoke.py \
  --binary /tmp/c2a-p2-spike-target/debug/c2a-p2-tauri-spike \
  --output /tmp/c2a-p2-spike-linux-results.json
```

스모크 도구는 custom protocol의 ESM/fetch/WASM, 종료·재실행 후 localStorage, ID가 다른 두 앱의 격리, Blob URL 다운로드 파일명·바이트, `app/` 교체 전후 실행 파일 SHA-256, Linux WebKitGTK 실행과 안내 경로를 기록합니다. WebKit 미설치 분기는 `ldconfig` 결과를 가짜 실행 파일로 가리는 방식으로 검사합니다. 호스트 패키지를 제거하거나 별도 WebKit 미설치 VM에서 실행한 것은 아닙니다.

`cargo run --manifest-path spikes/p2-tauri-template/Cargo.toml -- --app-dir spikes/p2-tauri-template/app`처럼 개발 바이너리를 실행할 때는 `--app-dir`을 지정합니다. 패키징 후 기본 배치는 실행 파일 옆의 `app/`입니다. `--data-root`는 테스트용 base 경로이며 검증된 ID가 그 아래에 추가됩니다.

## 경계와 플랫폼 상태

- Rust 단위 테스트는 ID 형식·64바이트 한도·Windows 예약 이름·잘못된 매니페스트 fail-closed·ID별 data directory·인코딩된 traversal·symlink 탈출·디렉터리 비노출·`file://`이 아닌 주소를 검사합니다.
- 앱 교체 probe는 실행 파일을 바이트 단위로 복사하고 `app/`만 교체한 뒤 SHA-256을 비교합니다.
- Linux GUI/runtime 결과는 WebKitGTK 4.1 설치 호스트에서 실행한 실제 스모크 결과로 기록합니다.
- Windows 11 SmartScreen/Smart App Control은 소유자 PC에서 실행해야 합니다. GitHub Actions 또는 Windows 빌드 러너는 그 실기 게이트의 증거가 아닙니다.

## 공식 API 참고

- [Tauri `Builder::register_uri_scheme_protocol`](https://docs.rs/tauri/latest/tauri/struct.Builder.html#method.register_uri_scheme_protocol): URI scheme handler와 플랫폼별 custom protocol origin 동작.
- [Tauri `WebviewWindowBuilder::data_directory`](https://docs.rs/tauri/latest/tauri/webview/struct.WebviewWindowBuilder.html#method.data_directory): WebView 데이터 디렉터리 지정 API.
- [Tauri Linux prerequisites](https://v2.tauri.app/start/prerequisites/): Linux WebKitGTK 4.1 의존성 안내.
