# Architecture Decision Records

## ADR-006 — D1 상주 JVM apksig 경로 채택

- 날짜: 2026-12-12 (KST)
- 상태: **D1 채택 결정**; production build 통합·실기 Gate 전까지 production 기본 엔진은 C 유지
- 범위: P1-6 경로 D 후보의 측정과 선택. `cli/c2a/build.py`, 정본 실행 계획, production 서명 파이프라인은 변경하지 않았다.

### 배경

P1-6 정본은 6개 fixture에 대해 워밍업 2회를 버리고 10회 측정하며, `zip_write`, `align`, `sign`, `verify` p50/p95를 cold/warm으로 분리하도록 한다. 사전 합의 판정은 서명 포함 네 단계 합의 p50 ≤400ms면 D 채택, 400–900ms면 C 유지·D 옵션, >900ms면 C 유지·D 검토 종료다.

### 결정

**D1(상주 JVM + Android SDK `apksig`)을 경로 D 채택 대상으로 선택한다.** 여섯 fixture 모두 네 단계 합의 cold p50이 302.757–331.587ms, warm p50이 168.214–181.649ms로 400ms 기준을 충족했다. fixture별 p50 중앙값은 cold 321.691ms, warm 174.414ms다. D1은 c2a 영속 P-256 PKCS#12를 그대로 사용했고, 여섯 fixture의 모든 표본에서 인증서 일치와 v2/v3 검증을 통과했다.

이 ADR만으로 production 기본 엔진을 바꾸지는 않는다. 현재 `build_apk()`는 `engine != "c"`를 거부한다. D1을 실제 CLI 엔진으로 통합하고, 앱 설치·업데이트 실기 검증 및 데몬 수명·idle 종료 처리를 마친 뒤 production 기본값을 바꾼다. 그 전까지 C는 사용 가능한 엔진이자 폴백이다. D1의 cold worker wall p50은 fixture별 927.708–1,001.098ms(여섯 값의 중앙값 979.751ms)로, 이 값에는 Python worker와 새 JVM 기동이 포함되며 위 네 단계 p50에는 데몬 기동이 포함되지 않는다. 따라서 cold 단일 빌드의 JVM 시작 지연을 없앴다고 표현하지 않는다. 목표는 daemon을 재사용하는 warm 실행이다.

### 측정 결과

정식 실행: 6개 fixture × C/D1/D2 × cold/warm, 각 조건 워밍업 2회 제외 후 10회. 총 36개 단계별 집계 그룹과 12개 C 전체 빌드 집계 그룹을 만들었다. 아래 단계 수치는 6개 fixture별 p50의 중앙값 / 해당 단계 p95 중 최댓값이며, 네 단계 합 p50은 fixture별 p50의 중앙값과 범위다. 모든 값은 ms다.

| 엔진 | 조건 | zip_write p50 / 최대 p95 | align p50 / 최대 p95 | sign p50 / 최대 p95 | verify p50 / 최대 p95 | 4단계 합 p50 중앙값 (fixture 범위) |
|---|---|---:|---:|---:|---:|---:|
| C | cold | 27.716 / 32.498 | 13.684 / 18.925 | 530.457 / 606.421 | 440.901 / 560.562 | 1018.684 (965.207–1041.256) |
| C | warm | 23.839 / 37.354 | 13.732 / 19.144 | 520.702 / 622.411 | 433.246 / 572.375 | 998.792 (955.538–1021.457) |
| D1 | cold | 28.547 / 32.875 | 14.106 / 17.668 | 131.785 / 178.677 | 143.560 / 183.253 | 321.691 (302.757–331.587) |
| D1 | warm | 23.459 / 36.663 | 14.223 / 24.505 | 33.915 / 46.590 | 101.106 / 139.197 | 174.414 (168.214–181.649) |
| D2 (REapk 0.1.1) | cold | 28.114 / 41.482 | 18.097 / 24.579 | 75.519 / 247.361 | 449.336 / 495.689 | 569.428 (560.792–592.603) |
| D2 (REapk 0.1.1) | warm | 27.491 / 41.563 | 13.152 / 19.983 | 56.446 / 75.095 | 433.241 / 488.740 | 530.098 (523.668–548.686) |

- D1은 C보다 네 단계 합 p50 중앙값이 cold 68.42%, warm 82.54% 낮았다.
- D1 cold worker process wall p50 중앙값은 979.751ms(범위 927.708–1,001.098ms), C는 1,377.231ms(1,303.455–1,397.791ms)였다. 이 process wall은 단계 합과 달리 worker/JVM 시작을 포함하는 진단값이다.
- D2는 네 단계 합 p50이 cold 560.792–592.603ms, warm 523.668–548.686ms여서 400–900ms 구간이다. 그러나 REapk 0.1.1은 임시 RSA debug 키를 사용하고 c2a의 영속 P-256 PKCS#12를 지원하지 않아 키 호환성 검증을 통과하지 못했다. 따라서 D2는 채택하지 않는다. 상세 공개 소스 확인은 [`evidence/p1-6-reapk-source-check.txt`](../evidence/p1-6-reapk-source-check.txt)에 있다.
- D3 자체 서명기는 구현·측정하지 않았다.

### C 전체 빌드 기준선 및 CLI 확인

C 전체 빌드의 `report.build.durMs.total`은 cold p50의 6-fixture 중앙값 1,124.5ms(범위 1,073–1,150.5ms), warm 중앙값 1,096ms(1,076.5–1,135ms)였다. 전체 빌드 p95 fixture 중앙값은 cold 1,210ms, warm 1,167.5ms였으며 모든 fixture의 p95가 1.5초 미만이다. 반면 비서명 구간 p50 중앙값은 cold 160.75ms, warm 146.5ms로 정본의 `<120ms` 목표를 넘었다. 따라서 전체 빌드 `<1.5s` 기준은 통과했지만 비서명 구간 목표는 미통과로 남긴다.

실제 CLI에서 `--engine c`로 fixture 01을 빌드해 exit 0, APK·report 생성과 `report.build.engine == "c"`를 확인했다. 증거: [`evidence/p1-6-engine-report-check.txt`](../evidence/p1-6-engine-report-check.txt). D1 production 엔진은 아직 연결하지 않았다.

### 검증·남은 Gate

- `python -m pytest -q`: **118 passed, 4 skipped**. Ruff와 `python -m py_compile tools/bench_signer.py` 통과.
- P1-5 실기 테스트 APK가 준비되어 있으며 크기는 2,385,136 bytes, SHA-256은 `2f72af34f48afaea766f40304f7316521457384cfad6de637f0e57e91600aa24`다. 경로: `out/p1-5-device-test/app.c2a.arb4e6qndb-v1.apk`. 마지막 확인 당시 연결된 ADB 기기가 없어 폰 설치·업데이트 검증은 미완료다.
- D1 측정 smoke와 정식 10회 상세 표: [`evidence/p1-6-benchmark.md`](../evidence/p1-6-benchmark.md). 기계 판독 요약: [`evidence/p1-6-benchmark.ndjson`](../evidence/p1-6-benchmark.ndjson). SDK API 확인: [`evidence/p1-6-d1-apksig-api-check.txt`](../evidence/p1-6-d1-apksig-api-check.txt).
- G1-6 전체 종료는 보류한다: D1 production 통합과 실제 기기 설치·업데이트가 남았고, C 비서명 `<120ms` 목표도 충족하지 않았다. 커밋은 만들지 않았다.
