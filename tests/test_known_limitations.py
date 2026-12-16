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


def _numeric_facts(text: str) -> tuple[object, ...]:
    wide_row = next(line for line in text.splitlines() if line.startswith("| `WIDE_LAYOUT` |"))
    data_row = next(line for line in text.splitlines() if line.startswith("| `BIG_DATA_URI` |"))
    return (
        re.search(r"2026-12-15", text).group(0),
        _first_capture(text, r"\*\*(\d+)\s+minutes\*\*", r"\*\*(\d+)분\*\*"),
        _first_capture(text, r"\*\*(\d+)\s+completed download\*\*", r"\*\*(\d+)회\*\*"),
        _first_capture(text, r"\*\*(\d+) standalone HTML file\*\*", r"\*\*독립 HTML 파일 (\d+)개\*\*"),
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
    assert section_sequences == [tuple(str(index) for index in range(1, 10))] * 2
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
            ("virtual D-pad", "Keyboard-only HTML control", "folder/ZIP project input"),
            "CDN offline bundling is included remains undecided",
        ),
        (
            korean,
            ("가상 D패드", "키보드 전용 HTML 조작", "폴더/ZIP 프로젝트 입력"),
            "CDN 오프라인 번들링 포함 여부는 스파이크 결과를 찾지 못해 미결정",
        ),
    ):
        assert "v0.3 P0" in text
        assert "v0.3-spec.md" in text
        for term in scope:
            assert term in text
        assert pending in text


def test_known_limitations_and_readme_internal_links_resolve() -> None:
    for path in (*DOCS, ROOT / "docs" / "v0.3-spec.md", ROOT / "README.md", ROOT / "README.ko.md"):
        _check_local_links(path)

def test_readmes_link_v030_downloads_and_preserve_measured_screenshots() -> None:
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    korean = (ROOT / "README.ko.md").read_text(encoding="utf-8")
    for text, image, known_link in (
        (english, "docs/images/c2a-web-ui-en.png", "docs/known-limitations.md"),
        (korean, "docs/images/c2a-web-ui-ko.png", "docs/known-limitations.ko.md"),
    ):
        assert "releases/tag/v0.3.0" in text
        assert image in text
        assert known_link in text
        assert "0.2.1" not in text
        assert "0.3.0" in text
        assert "0.1.6" not in text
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
