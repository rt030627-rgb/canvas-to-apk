# c2a APK 설치 안내

## 권한과 실제 동작

설치 카드의 권한 표는 빌드 후 해당 APK의 `aapt2 dump badging` 결과에서 읽습니다. Build Tools 36.0.0으로 만든 현재 APK에서는 다음 네 줄이 표시됩니다.

| aapt2 dump badging 항목 | 의미와 안내 |
|---|---|
| `android.permission.INTERNET` | HTML이 인터넷 리소스를 불러올 수 있습니다. 외부 CDN 스크립트도 페이지 안에서 실행되므로 신뢰하는 HTML만 APK로 만드세요. |
| `android.permission.WRITE_EXTERNAL_STORAGE` · `maxSdkVersion=28` | Android 9(API 28) 이하에서 HTTP(S) 원격 파일을 DownloadManager로 저장하기 전에 런타임 권한을 요청합니다. |
| `app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` | AndroidX 동적 브로드캐스트 리시버의 내부 보호용 권한입니다. 사용자가 허용하는 런타임 권한 대화상자는 아닙니다. |
| `android.permission.READ_EXTERNAL_STORAGE` · `maxSdkVersion=28` | Build Tools 36.0.0의 `aapt2 dump badging` 출력에 나타나는 항목입니다. 같은 APK의 `aapt2 dump xmltree`와 `aapt2 dump permissions`에서는 선언이 확인되지 않아 도구 출력 간 차이가 있습니다. 안내 카드와 report는 요청된 대로 badging 원문을 보존하며, 이를 실제 런타임 권한 요청으로 설명하지 않습니다. |

각 APK의 리포트에는 `permissionsSource: "aapt2 dump badging"`와 `allowBackup`이 포함됩니다. 설치 UI는 처음에는 템플릿 APK 정보를 표시하고, 빌드 완료 뒤에는 해당 APK 리포트의 권한·패키지·버전·서명 SHA-256으로 바뀝니다. `allowBackup=true`이면 Android 백업이 허용된 설정입니다. 백업 규칙은 `app_webview/`를 포함하고 WebView 캐시 디렉터리는 제외합니다.

저장·공유 동작은 다음처럼 나뉩니다.

- HTTP(S) 원격 다운로드는 Android `DownloadManager`를 사용합니다. Android 9 이하(API 28 및 이전)에서 이 경로를 실행하면 `WRITE_EXTERNAL_STORAGE` 권한을 요청합니다.
- HTML의 `blob:`/`data:` 파일 저장은 API 24–28에서 Android 시스템 저장 위치 선택기(SAF)를 열고, API 29 이상에서는 Downloads의 MediaStore에 저장합니다. 두 경로 모두 별도의 저장소 런타임 권한을 요청하지 않습니다.
- 공유 시트와 클립보드 복사도 별도의 런타임 권한을 요청하지 않습니다. 단, 앱 안에서 실행되는 신뢰하지 않는 외부 스크립트가 c2a 브리지를 호출할 수 있다는 점은 고려해야 합니다.

## Chrome에서 설치하기

1. PC와 휴대폰을 같은 Wi‑Fi에 연결하고, PC에서 `c2a serve`를 실행해 로컬 웹 UI에서 APK를 만듭니다. 완료되면 **휴대폰으로 보내기**를 누르고 휴대폰이 접속할 네트워크 주소를 선택한 뒤 QR을 스캔합니다. 다운로드 전용 리스너는 요청할 때만 별도 임시 포트에 열리고 10분 후 닫힙니다.
2. 공유는 평문 HTTP이며, 같은 Wi‑Fi에서 QR/링크를 볼 수 있는 사람이 먼저 APK를 받을 수 있습니다. Windows 방화벽이 묻는 경우 개인 네트워크에만 허용하고, 게스트 Wi‑Fi나 AP/client isolation이 켜져 있으면 연결되지 않을 수 있습니다.
3. Android 설정에서 “알 수 없는 앱 설치” 또는 “출처를 알 수 없는 앱 설치”를 찾아 APK 설치를 시작한 앱에만 허용합니다.
   - **Samsung One UI:** Samsung 공식 안내 경로는 *설정 → 보안 및 개인정보 보호 → 기타 보안 설정 → 출처를 알 수 없는 앱 설치 → Chrome*입니다. 기기·One UI 버전에 따라 메뉴명이 달라질 수 있으므로 설정 검색을 우선 사용하세요.
   - **AOSP 예시:** *설정 → 앱 → 특별 앱 액세스 → 알 수 없는 앱 설치 → Chrome → 이 출처 허용*. 기기 메뉴가 다르면 설정에서 “알 수 없는 앱 설치”를 검색합니다.
4. Chrome 다운로드 목록이나 다운로드 폴더에서 APK를 열어 설치합니다. 파일 앱에서 설치를 시작했다면 Chrome 대신 그 파일 앱에 출처 허용이 필요할 수 있습니다.

아래 이미지는 특정 기기의 캡처가 아닌 c2a 자체 제작 설명용 UI 도식입니다. APK를 연 앱만 허용하고, 실제 설정 메뉴와 문구는 기기·Android 버전에 따라 다를 수 있습니다.

![Chrome을 사용한 경우 Chrome만 허용하는 Android 출처별 앱 설치 안내 자체 도식](../cli/c2a/web/static/guide/install-source-setting.svg)

설치 확인이나 Play Protect 안내가 나타나면 출처와 APK 정보를 확인하고 계속할지 취소할지 사용자가 직접 고릅니다. c2a는 경고를 끄거나 설치를 자동 승인하지 않습니다.

![APK 설치 확인과 Play Protect 안내에서 사용자가 직접 확인하고 선택하는 흐름 자체 도식](../cli/c2a/web/static/guide/install-confirmation-play-protect.svg)

## Play Protect 안내

설치 중 Play Protect의 “검사받지 않은 앱” 또는 유사한 설치 검사 경고가 나타날 수 있습니다. c2a는 경고를 끄거나 설치를 자동 승인하지 않습니다. APK 출처와 내용이 신뢰할 만한지 확인한 뒤 진행 여부를 사용자가 직접 선택합니다.

## 개발자용 대안

USB 디버깅을 설정한 휴대폰을 PC에 연결하고 Android SDK Platform-Tools의 `adb`를 사용할 수 있습니다.

```sh
adb install -r <파일>
```

## PC와 휴대폰의 연결 범위

웹 UI, API, 미리보기는 계속 loopback에만 바인딩됩니다. 휴대폰 공유는 사용자가 직접 시작할 때만 APK 하나를 위한 별도 임시 다운로드 서버를 열며, 링크는 1회 완료 다운로드 후 사용할 수 없고 10분 뒤 만료됩니다. 공유가 끝나면 **공유 중지**를 눌러 포트를 닫으세요.

c2a serve는 로컬 도구로 설계되어 있습니다. Tailscale은 접속 범위를 같은 Wi‑Fi 밖의 tailnet 기기까지 넓히고, 공개 터널은 외부 엔드포인트를 만들 수 있으므로 설치 안내의 권장 경로로 제시하지 않습니다.

## 참고 문서

- [Samsung 공식 지원: 출처를 알 수 없는 앱 설치 허용](https://www.samsung.com/ae/support/mobile-devices/how-to-enable-permission-to-install-apps-from-unknown-source-on-my-samsung-phone/) — 텍스트 메뉴 경로 참고. 자체 도식의 이미지 출처가 아닙니다.
- [Samsung US 공식 지원: 앱 설치 문제 해결](https://www.samsung.com/us/support/troubleshoot/TSG10001913/) — 설정 검색과 설치 출처 앱 선택 안내.
- [Android 8.0 동작 변경](https://developer.android.com/about/versions/oreo/android-8.0-changes) — Android 8부터 앱별 출처 허용.
- [Android 런타임 권한 요청 안내](https://developer.android.com/training/permissions/requesting) — 민감 권한의 런타임 사용자 선택 흐름.
