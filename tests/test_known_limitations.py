from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = (ROOT / "docs" / "known-limitations.md", ROOT / "docs" / "known-limitations.ko.md")
EXPECTED_INSPECT_CODES = (
    "CLEARTEXT_CDN",
    "MULTI_FILE",
    "CANVAS_ONLY_API",
    "CDN_DEPENDENCE",
    "KEYBOARD_ONLY",
    "API_KEY_EMBEDDED",
    "API_KEY_PLACEHOLDER",
    "API_KEY_PROMPT",
    "WIDE_LAYOUT",
    "MEDIA_NO_SEEK",
    "MEDIA_AUTOPLAY",
    "SERVICE_WORKER",
    "BIG_DATA_URI",
    "REACT_19_API_ON_18",
)


def _inspect_codes(text: str) -> tuple[str, ...]:
    codes: list[str] = []
    in_table = False
    for line in text.splitlines():
        if line.startswith(("| Code |", "| 코드 |")):
            in_table = True
            continue
        if in_table and not line.startswith("|"):
            break
        if in_table:
            match = re.match(r"\|\s*`([A-Z0-9_]+)`\s*\|", line)
            if match:
                codes.append(match.group(1))
    return tuple(codes)


def _first_capture(text: str, *patterns: str) -> str:
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    raise AssertionError(f"No matching numeric fact for {patterns!r}")


def _section(text: str, number: int) -> str:
    match = re.search(rf"^## {number}\..*?\n(.*?)(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None
    return match.group(1)


def _numeric_facts(text: str) -> tuple[object, ...]:
    wide_row = next(line for line in text.splitlines() if line.startswith("| `WIDE_LAYOUT` |"))
    data_row = next(line for line in text.splitlines() if line.startswith("| `BIG_DATA_URI` |"))
    return (
        re.search(r"2026-12-15", text).group(0),
        _first_capture(text, r"\*\*(\d+)\s+minutes\*\*", r"\*\*(\d+)분\*\*"),
        _first_capture(text, r"\*\*(\d+)\s+completed download\*\*", r"\*\*(\d+)회\*\*"),
        tuple(re.findall(r"\d+(?:,\d{3})*", wide_row)),
        tuple(re.findall(r"\d+(?:,\d{3})*", data_row)),
        _first_capture(text, r"(\d+)-second screen timeout", r"화면 꺼짐 \*\*(\d+)초\*\* 설정"),
    )


def _check_local_links(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", text):
        target = target.strip().split()[0].strip("<>")
        parsed = urlsplit(target)
        if parsed.scheme or target.startswith("//"):
            continue
        local_target = unquote(parsed.path)
        if not local_target:
            continue
        assert (path.parent / local_target).resolve().is_file(), f"{path.relative_to(ROOT)} -> {target}"


def test_known_limitations_documents_have_matching_sections_codes_and_numbers() -> None:
    english, korean = (path.read_text(encoding="utf-8") for path in DOCS)
    section_sequences = [
        tuple(re.findall(r"^## (\d+)\.", text, flags=re.MULTILINE)) for text in (english, korean)
    ]
    assert section_sequences == [tuple(str(index) for index in range(1, 13))] * 2
    assert _inspect_codes(english) == EXPECTED_INSPECT_CODES
    assert _inspect_codes(korean) == EXPECTED_INSPECT_CODES
    assert _numeric_facts(english) == _numeric_facts(korean)
    for text in (english, korean):
        assert "1024px" in text
        assert "100,000" in text
        assert "10 minutes" in text or "10분" in text
        assert "1 completed download" in text or "1회" in text
        assert "CANVAS_ONLY_API" in text and "MEDIA_NO_SEEK" in text
        assert "SERVICE_WORKER" in text and "BIG_DATA_URI" in text
        assert "REACT_19_API_ON_18" in text
        for code in EXPECTED_INSPECT_CODES:
            row = next(line for line in text.splitlines() if line.startswith(f"| `{code}` |"))
            assert "analyze.py" in row and "test_analyze.py" in row
    assert "Windows 10 1709+" in _section(english, 10)
    assert "Windows 10 1709 이상" in _section(korean, 10)
    assert "Ubuntu 22.04+" in _section(english, 10) and "Debian 12+" in _section(english, 10)
    assert "Fedora 37+" in _section(english, 10)
    assert "Ubuntu 22.04+" in _section(korean, 10) and "Debian 12+" in _section(korean, 10)
    assert "Fedora 37+" in _section(korean, 10)


def test_known_limitations_describe_shipped_v030_inputs_and_virtual_dpad() -> None:
    english, korean = (path.read_text(encoding="utf-8") for path in DOCS)
    assert english.splitlines()[0] == "# Known limitations (c2a v0.4.5 preparation — unreleased)"
    assert korean.splitlines()[0] == "# 알려진 한계 (c2a v0.4.5 준비본 — 미발행)"
    for text in (english, korean):
        section = _section(text, 5)
        for limit in ("50MB", "100MB", "30MB", "1,000", "10", "240", "100:1", "1MB"):
            assert limit in section
    assert "standalone HTML file, a project folder, or a ZIP archive" in _section(english, 5)
    assert "독립 HTML 파일, 프로젝트 폴더 또는 ZIP 아카이브" in _section(korean, 5)
    assert "isTrusted === false" in _section(english, 7)
    assert "isTrusted` 값은 `false`" in _section(korean, 7)
    assert "CDN bundling runs only when the user explicitly opts in" in _section(english, 5)
    assert "CDN 번들링은 사용자가 `c2a build` 또는 `c2a desktop`에서 `--offline-bundle`을 명시할 때만 실행됩니다." in _section(korean, 5)
    for stale in (
        "현재 v0.2 빌드는",
        "승인된 v0.3 입력 계약에서는",
        "구현이 이미 배포되었다는 뜻은 아닙니다",
        "v0.2 가상 D패드는 감지·제안만 하며",
    ):
        assert stale not in korean


def test_device_log_separates_owner_reported_passes_from_unrun_v030_checks() -> None:
    text = (ROOT / "docs" / "device-test-log.md").read_text(encoding="utf-8")
    assert "P2–P5 실기 게이트" in text and "소유자 보고" in text
    assert "**PASS**" in text
    for item in (
        "Windows 릴리스 인스톨러 설치·실행·삭제 스모크",
        "WebView `localStorage` 삭제·재설치",
        "패키징된 Tauri 앱에서 휴대폰으로 QR 다운로드·설치 E2E",
    ):
        assert item in text
    assert "ZIP/폴더 프로젝트 진입 제안·빌드·QR 설치 및 휴대폰 CSS/JS/SVG 리소스 동작 | PASS — 소유자 보고" in text
    assert "Android 가상 D패드 실기 터치(이동·Space 동작·키 고착 없음) | PASS — 소유자 보고" in text
    assert "Android 가상 D패드 실제 터치 조작: 미실행" not in text
    assert "새 앱 및 `[APK 만들기]` 완료 직후 `[빌드 및 설치]` 정상 동작 | PASS — 소유자 보고" in text
    assert "G0-4 `BLOCKED (연결 기기 없음)` · G0-5 `PENDING`" in text


def test_v030_verification_record_lists_only_three_unrun_device_checks() -> None:
    english, korean = (path.read_text(encoding="utf-8") for path in DOCS)
    assert "2026-12-16 owner-reported device results" in _section(english, 9)
    assert "2026-12-16 소유자 보고 실기 결과" in _section(korean, 9)
    assert "virtual D-pad movement and Space action passed with no stuck keys" in english
    assert "가상 D패드 실기 터치(이동·Space 동작·키 고착 없음)" in korean
    assert "Android touch verification of the virtual D-pad" not in _section(english, 9)
    assert "Android 가상 D패드 실제 터치 확인" not in _section(korean, 9)
    assert "Not run on a physical device:" in _section(english, 9)
    assert "실기 미실행:" in _section(korean, 9)


def test_workflows_use_node24_compatible_action_majors() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    release = (ROOT / ".github" / "workflows" / "release-desktop.yml").read_text(encoding="utf-8")
    for text in (ci, release):
        assert 'node-version: "24"' in text
        assert 'node-version: "20"' not in text
        assert "actions/checkout@v7" in text
        assert "actions/setup-python@v7" in text
        assert "actions/setup-node@v7" in text
    assert "actions/setup-java@v6" in ci
    assert "android-actions/setup-android@v4" in ci
    assert "actions/upload-artifact@v7" in release
    assert "actions/download-artifact@v8" in release
    assert "softprops/action-gh-release@v3" in release
    assert "uv lock --check" in release
    assert "uv sync --locked --extra web --group desktop-build" in release
    assert "uv run --locked --extra web --group desktop-build" in release


def test_five_previously_missing_inspect_codes_have_direct_positive_and_negative_assertions() -> None:
    analyze_tests = (ROOT / "tests" / "test_analyze.py").read_text(encoding="utf-8")
    for code in (
        "CANVAS_ONLY_API",
        "MEDIA_NO_SEEK",
        "SERVICE_WORKER",
        "BIG_DATA_URI",
        "REACT_19_API_ON_18",
    ):
        assert f'warning.code == "{code}"' in analyze_tests


def test_v03_spec_and_known_limitations_share_scope_and_open_status() -> None:
    spec = (ROOT / "docs" / "v0.3-spec.md").read_text(encoding="utf-8")
    english, korean = (path.read_text(encoding="utf-8") for path in DOCS)

    for field in ("**결정:**", "**근거:**", "**기각한 대안:**", "**검증 방법:**", "**실기 게이트:**"):
        assert spec.count(field) == 3
    for item in (
        "가상 D패드",
        "폴더 및 ZIP 프로젝트 입력",
        "CDN 오프라인 번들링",
        "다운로드 redirect scheme 검증",
        "LAN IP 맵 상한",
        "Python lockfile",
        "의존성 라이선스 정보",
        "APK manifest package 비교",
        "`C2A_HOME` 권한 및 atomic replace 후 fsync",
    ):
        assert item in spec

    for text, scope, pending in (
        (
            english,
            ("virtual D-pad", "opt-in overlay", "project folder", "ZIP archive", "isTrusted === false"),
            "CDN bundling runs only when the user explicitly opts in",
        ),
        (
            korean,
            ("가상 D패드", "화면 키보드 조작 기능", "프로젝트 폴더 또는 ZIP 아카이브", "isTrusted"),
            "CDN 번들링은 사용자가 `c2a build` 또는 `c2a desktop`에서 `--offline-bundle`을 명시할 때만 실행됩니다.",
        ),
    ):
        assert "v0.3.0" in text
        assert "v0.3-spec.md" in text
        for term in scope:
            assert term in text
        assert pending in text


def test_known_limitations_and_readme_internal_links_resolve() -> None:
    for path in (*DOCS, ROOT / "docs" / "v0.3-spec.md", ROOT / "README.md", ROOT / "README.ko.md"):
        _check_local_links(path)

def test_readmes_link_v051_downloads_and_preserve_measured_screenshots() -> None:
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    korean = (ROOT / "README.ko.md").read_text(encoding="utf-8")
    for text, image, known_link in (
        (english, "docs/images/c2a-web-ui-en.png", "docs/known-limitations.md"),
        (korean, "docs/images/c2a-web-ui-ko.png", "docs/known-limitations.ko.md"),
    ):
        assert "releases/tag/v0.5.1" in text
        assert "releases/tag/v0.3.0" not in text
        assert image in text
        assert known_link in text
        for asset in (
            "c2a_0.5.1_x64-setup.exe",
            "c2a_0.5.1_amd64.deb",
            "c2a_0.5.1_amd64.AppImage",
            "c2a-0.5.1-py3-none-any.whl",
        ):
            assert f"releases/download/v0.5.1/{asset}" in text
        assert "release download links above remain" not in text
        assert "위 릴리스 다운로드 링크는 계속" not in text


def _assert_api_key_row_is_in_table(
    text: str, *, section_start: str, section_end: str, table_header: str
) -> None:
    lines = text.splitlines()
    row_indexes = [index for index, line in enumerate(lines) if line.startswith("| `API_KEY_EMBEDDED` |")]
    assert len(row_indexes) == 1
    row_index = row_indexes[0]
    section_index = next(index for index, line in enumerate(lines) if line.startswith(section_start))
    end_index = next(index for index, line in enumerate(lines) if line.startswith(section_end))
    assert section_index < row_index < end_index

    header_index = max(
        index for index, line in enumerate(lines[:row_index]) if line.startswith(table_header)
    )
    assert row_index > header_index + 1
    assert all(line.startswith("|") for line in lines[header_index : row_index + 2])


def test_api_key_embedded_rows_are_inside_their_inspect_tables() -> None:
    english, korean = (path.read_text(encoding="utf-8") for path in DOCS)
    spec = (ROOT / "docs" / "v0.2-spec.md").read_text(encoding="utf-8")

    _assert_api_key_row_is_in_table(
        english,
        section_start="## 6. Inspect warning codes and evidence",
        section_end="## 7.",
        table_header="| Code |",
    )
    _assert_api_key_row_is_in_table(
        korean,
        section_start="## 6. Inspect 경고 코드와 근거",
        section_end="## 7.",
        table_header="| 코드 |",
    )
    _assert_api_key_row_is_in_table(
        spec,
        section_start="## P1 — inspect 경고 확장과 빌드 전 표시",
        section_end="## P2 —",
        table_header="| 코드 |",
    )
