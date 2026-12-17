from __future__ import annotations

import ast
import asyncio
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from c2a import adb as adb_module
from c2a import build as build_module
from c2a import cli as cli_module
from c2a import desktop_sidecar as sidecar_module
from c2a import i18n
from c2a.cli import _parser
from c2a.report import CheckResult, _display_width, print_table
from c2a.web import jobs as jobs_module
from c2a.web import server as server_module
from c2a.web.jobs import JobManager
from c2a.web.server import create_app
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "i18n-test-token"
BASE = "http://127.0.0.1:9000"


def _adb_e06_error_pairs() -> list[tuple[str, str]]:
    source = (ROOT / "cli" / "c2a" / "adb.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    def text(node: ast.expr) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return str(getattr(adb_module, node.id))
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for value in node.values:
                if isinstance(value, ast.Constant):
                    parts.append(str(value.value))
                else:
                    expression = ast.unparse(value.value)
                    names = {
                        "type(exc).__name__": "exc",
                        "matching['status']": "status",
                        "matching[\"status\"]": "status",
                    }
                    parts.append("{" + names.get(expression, expression) + "}")
            return "".join(parts)
        raise AssertionError(f"Unexpected adb.py error text expression: {ast.dump(node)}")

    pairs: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "C2AError"
            and len(node.args) >= 3
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and node.args[0].value.startswith("E06")
        ):
            continue
        pairs.append((text(node.args[1]), text(node.args[2])))
    return pairs


def _web_korean_catalogs() -> list[dict[str, str]]:
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    base = re.search(r"const KO=(\{.*?\});", html)
    assert base is not None
    catalogs = [json.loads(base.group(1))]
    decoder = json.JSONDecoder()
    for marker in re.finditer(r"Object\.assign\(KO,", html):
        overlay, _length = decoder.raw_decode(html[marker.end() :].lstrip())
        catalogs.append(overlay)
    return catalogs


def _web_korean_dictionary() -> dict[str, str]:
    catalog: dict[str, str] = {}
    for fragment in _web_korean_catalogs():
        catalog.update(fragment)
    return catalog


def _placeholders(template: str) -> Counter[str]:
    return Counter(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)", template))


def _has_hangul_or_escaped_hangul(line: str, *, check_escapes: bool = True) -> bool:
    if re.search(r"[가-힣]", line):
        return True
    if not check_escapes:
        return False
    expanded = re.sub(r"\\u([0-9a-fA-F]{4})", lambda match: chr(int(match.group(1), 16)), line)
    return re.search(r"[가-힣]", expanded) is not None


def _javascript_value_end(source: str, start: int, *, object_value: bool) -> int:
    if object_value:
        if source[start] != "{":
            return start
        depth = 0
        quote: str | None = None
        escaped = False
        for index in range(start, len(source)):
            char = source[index]
            if quote is not None:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in {"'", '"', "`"}:
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return index + 1
        return len(source)

    if source[start] not in {"'", '"', "`"}:
        return start
    quote = source[start]
    index = start + 1
    while index < len(source):
        if source[index] == "\\":
            index += 2
        elif source[index] == quote:
            return index + 1
        else:
            index += 1
    return len(source)


def _strip_javascript_localization(source: str, path: Path) -> str:
    markers: tuple[tuple[str, bool], ...] = ()
    if path == ROOT / "cli" / "c2a" / "web" / "static" / "index.html":
        markers = (("const KO=", True), ("Object.assign(KO,", True), ("const LANGS=", True))
    elif path == ROOT / "desktop" / "ui" / "index.html":
        markers = (("const ko=", False),)

    for marker, object_value in markers:
        cursor = 0
        while (marker_index := source.find(marker, cursor)) >= 0:
            value_start = marker_index + len(marker)
            while value_start < len(source) and source[value_start].isspace():
                value_start += 1
            value_end = _javascript_value_end(source, value_start, object_value=object_value)
            if value_end <= value_start:
                cursor = value_start
                continue
            blanked = "".join("\n" if char == "\n" else " " for char in source[value_start:value_end])
            source = source[:value_start] + blanked + source[value_end:]
            cursor = value_end
    return source


def test_catalog_keys_and_format_placeholders_match() -> None:
    assert set(i18n.EN) == set(i18n.KO)
    assert all(_placeholders(i18n.EN[key]) == _placeholders(i18n.KO[key]) for key in i18n.EN)


def test_project_file_picker_labels_match_python_and_web_korean_catalogs() -> None:
    catalog = _web_korean_dictionary()
    labels = {
        "Choose project folder": "프로젝트 폴더 선택",
        "Choose project ZIP": "프로젝트 ZIP 선택",
    }
    for source, translated in labels.items():
        assert i18n.EN[source] == source
        assert i18n.KO[source] == translated
        assert catalog[source] == translated


def test_obsolete_web_catalog_keys_are_removed_and_https_text_is_clean() -> None:
    catalog = _web_korean_dictionary()
    obsolete = (
        "Add HTML to see\n390×844 Approximate preview",
        "Add HTML to see\n{width}×{height} Approximate preview",
        "allowBackup={enabled} · Android backup is enabled in the configuration.",
    )
    assert all(key not in catalog for key in obsolete)
    assert catalog["Approximate preview"] == "근사 미리보기"
    for key in (
        "390×844 Portrait frame · iframe CSS viewport 390×844px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.",
        "{size} {mode} frame · iframe CSS viewport {size}px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.",
    ):
        assert i18n.KO[key].endswith("HTTPS CDN만 허용됩니다.")


def test_p3_legacy_serve_guidance_and_renderer_are_removed() -> None:
    obsolete = (
        "To connect from another device, run c2a serve --host 0.0.0.0 --port {port} in a terminal.",
        "Warning (1/3): The 0.0.0.0 binding receives requests from all network interfaces.",
        "Warning (2/3): Other devices on the same Wi-Fi/LAN may also connect.",
        "Warning (3/3): Do not share the token URL, and shut down the server when you are done using it.",
    )
    assert all(key not in i18n.EN and key not in i18n.KO for key in obsolete)
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    assert "c2a serve --host 0.0.0.0" not in html
    assert "function renderConnection(" not in html
    assert "lanValues" not in html
    assert _web_korean_dictionary()["Could not restore the active phone share."] == "활성 휴대폰 공유를 복구하지 못했습니다."


def test_web_korean_catalog_has_no_mixed_language_residue() -> None:
    catalogs = _web_korean_catalogs()
    forbidden = ("All 채움", "확인할 수 None", "Allow됩니다", "Allow된", "APK Ready")
    assert all(
        residue not in value
        for catalog in catalogs
        for value in catalog.values()
        for residue in forbidden
    )

    merged = _web_korean_dictionary()
    assert merged["Full bleed"] == "전체 채움"
    assert merged["None available"] == "사용 가능한 항목 없음"
    assert merged["Android backup is enabled in the configuration."] == "Android 백업 기능이 허용된 설정입니다."
    assert merged["Build complete · APK ready"] == "빌드 완료 · APK 준비됨"
    for key in (
        "390×844 Portrait frame · iframe CSS viewport 390×844px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.",
        "{size} {mode} frame · iframe CSS viewport {size}px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.",
    ):
        assert merged[key].endswith("HTTPS CDN만 허용됩니다.")


def test_p2_profile_errors_icon_rejection_and_name_truncation_are_localized() -> None:
    with i18n.language_context("ko"):
        damaged = i18n.translate("The profile registry is damaged or unsupported: /tmp/registry.json: schemaVersion must equal 1")
        invalid_profile = i18n.translate("The profile record is invalid: display_name must contain 1 to 40 characters")
        locked = i18n.translate("Package ID app.c2a.abcdefghij is already locked to another profile.")
        sidecar = i18n.translate("The profile sidecar is invalid: /tmp/app.html.c2a.json: sidecar fields do not match schemaVersion 1")
        icon = i18n.translate(
            "Embedded icon was not selected: Favicon is too small for automatic selection: 31x31. "
            "The c2a default icon will be used."
        )
        truncated = i18n.translate("Auto-filled app name was 55 characters; it was truncated to 40 characters.")

    assert damaged.startswith("프로필 레지스트리가 손상되었거나 지원되지 않습니다:")
    assert invalid_profile.startswith("프로필 레코드가 올바르지 않습니다:")
    assert "1~40자" in i18n.translate("display_name must contain 1 to 40 characters", "ko")
    assert locked == "package ID app.c2a.abcdefghij가 다른 프로필에 이미 잠겨 있습니다."
    assert sidecar.startswith("프로필 sidecar가 올바르지 않습니다:")
    assert "자동 선택 기준보다 작아 선택하지 않았습니다" in icon
    assert truncated == "자동 입력된 앱 이름은 55자여서 40자로 잘랐습니다."
    assert "잠금 프로필 선택됨" in i18n.translate(
        "Locked profile selected · app.c2a.abcdefghij. Name source: selected profile. "
        "Edit the name only to rename this app.",
        "ko",
    )
    web_ko = _web_korean_dictionary()
    assert "이름 출처:" in web_ko[
        "Locked profile selected · {package}. Name source: {source}. Edit the name only to rename this app."
    ]


def test_hangul_detector_checks_raw_and_unicode_escaped_text() -> None:
    assert _has_hangul_or_escaped_hangul("한글")
    assert _has_hangul_or_escaped_hangul(r"\ud55c\uae00")
    assert not _has_hangul_or_escaped_hangul(r"\u2603")


def test_dynamic_messages_and_cli_help_use_complete_translations() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate("zipalign not found.") == "필요한 도구가 설치되어 있지 않습니다: zipalign."
        assert i18n.translate("Input exceeds 30 MB (12.25 MB)") == "입력 용량이 30MB를 초과했습니다(12.25 MB)."
        assert i18n.translate("Input file not found: /missing/app.html") == "입력 파일을 찾을 수 없습니다: /missing/app.html"
        assert i18n.translate("None available") == "사용 가능한 항목 없음"
        assert i18n.translate("Fixed-width candidate: 320px") == "고정 폭 후보: 320px"
        assert i18n.translate(
            "Autoplay media was detected; enable media autoplay support if the app requires it."
        ) == "미디어 자동 재생 요소가 감지되었습니다. 앱에 필요한 경우 미디어 자동 재생을 허용하세요."
        parser = _parser()
        build_parser = parser._subparsers._group_actions[0].choices["build"]
        help_text = build_parser.format_help()
        assert "패키지 이름을 만들 때 사용할 선택적 slug" in help_text
        assert "아이콘 및 테마 배경색 (#RRGGBB)" in help_text
        assert "배터리 소모가 늘 수 있음" in help_text
        assert "사용자 제스처 없이 미디어 자동 재생" in help_text


def test_p5_adb_failures_and_version_downgrade_are_localized() -> None:
    assert i18n.EN.keys() == i18n.KO.keys()
    with i18n.language_context("ko"):
        assert i18n.translate("The Android device is unauthorized.") == "Android 기기가 USB 디버깅 승인을 받지 않았습니다."
        assert i18n.translate("The Android device is offline.") == "Android 기기가 오프라인입니다."
        assert i18n.translate(
            "The same package is already installed with a different signing key; it cannot be updated."
        ) == "같은 패키지의 기존 설치본과 서명 키가 달라 업데이트할 수 없습니다."
        assert i18n.translate(
            "Keep existing data by building with the original signing key. Removing the existing app may delete its data."
        ) == "기존 데이터를 유지하려면 원래 서명 키로 빌드한 APK가 필요합니다. 기존 앱을 제거하면 앱 데이터가 삭제될 수 있습니다."
    web_ko = _web_korean_dictionary()
    assert web_ko["Allow Android version downgrade (-d)"] == "Android 버전 다운그레이드 허용(-d)"
    assert "VERSION_DOWNGRADE" in web_ko[
        "VERSION_DOWNGRADE: versionCode {requested} is not greater than device versionCode {installed}. Enable the advanced downgrade option and confirm to use -d, or choose a higher value."
    ]


def test_all_adb_e06_error_messages_and_hints_are_localized() -> None:
    pairs = _adb_e06_error_pairs()
    assert len(pairs) == 33
    assert len(set(pairs)) == 33

    for message, hint in pairs:
        for source in (message, hint):
            assert i18n.translate(source, "en") == source
            translated = i18n.translate(source, "ko")
            assert translated.strip()
            if " " in source:
                assert translated != source, source
            elif source.startswith("https://"):
                # The repository URL is an opaque locator, not user-facing prose.
                assert translated == source


def test_future_profile_schema_errors_are_localized() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate(
            "The profile registry uses unsupported future schema version 3; supported version is 2."
        ) == "프로필 레지스트리의 schemaVersion 3은 지원되지 않는 상위 버전입니다. 지원 버전은 2입니다."
        assert i18n.translate(
            "The profile sidecar uses unsupported future schema version 3; supported version is 2."
        ) == "프로필 sidecar의 schemaVersion 3은 지원되지 않는 상위 버전입니다. 지원 버전은 2입니다."


def test_formatted_acl_and_hex_templates_translate_without_reformatting_captures() -> None:
    with i18n.language_context("ko"):
        acl_warning = (
            "Warning: master.key ACL mask 0x00000000 is missing required read/write permissions "
            "(missing=0x00000003)."
        )
        assert i18n.translate(acl_warning) == (
            "경고: master.key ACL 마스크 0x00000000에 필수 읽기/쓰기 권한이 없습니다(누락=0x00000003)."
        )
        assert i18n.translate("Invalid chunk boundary: 0x0001") == "청크 경계가 잘못되었습니다: 0x0001"
    assert isinstance(i18n._TEMPLATE_TRANSLATIONS, tuple)
    assert isinstance(i18n._PREFIX_TRANSLATIONS, tuple)


def test_translate_does_not_rewrite_arbitrary_substrings() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate("/Office/") == "/Office/"
        assert i18n.translate("A path contains /Office/ and stays intact") == "A path contains /Office/ and stays intact"
        assert i18n.translate("zipalign not found.") == "필요한 도구가 설치되어 있지 않습니다: zipalign."


def test_translate_value_preserves_user_data_fields_that_match_catalog_entries() -> None:
    payload = {
        "name": "Ready",
        "title": "Build report",
        "package": "None available",
        "output": "Input file not found: /tmp/output.apk",
        "apk": "Build complete · APK ready",
        "host": "Ready",
        "path": "Input file not found: /tmp/input.html",
        "url": "Build report",
        "message": "Build complete · APK ready",
        "nested": {"name": "All", "message": "Ready"},
    }

    translated = i18n.translate_value(payload, "ko")

    for key in ("name", "title", "package", "output", "apk", "host", "path", "url"):
        assert translated[key] == payload[key]
    assert translated["message"] == "빌드 완료 · APK 준비됨"
    assert translated["nested"] == {"name": "All", "message": "준비됨"}


def test_all_catalogued_dynamic_prefixes_preserve_runtime_values() -> None:
    prefixes = [
        (source, translated)
        for source, translated in i18n.KO.items()
        if source != translated and "{" not in source and source.endswith((" ", ":", "="))
    ]
    assert prefixes
    with i18n.language_context("ko"):
        for source, translated in prefixes:
            value = "runtime-value"
            assert i18n.translate(source + value) == translated + value


def test_root_help_detects_language_before_help_exits(monkeypatch, capsys) -> None:
    monkeypatch.setenv("C2A_LANG", "en")
    with pytest.raises(SystemExit) as caught:
        cli_module.main(["--help", "--lang", "ko"])
    assert caught.value.code == 0
    help_text = capsys.readouterr().out
    assert "사용법:" in help_text
    assert "위치 인수:" in help_text
    assert "옵션:" in help_text
    assert "도움말을 표시하고 종료합니다" in help_text
    assert "Canvas HTML을 Android APK로 변환하는 도구" in help_text
    assert "출력 언어 (en 또는 ko)" in help_text
    assert all(len(line) <= 80 for line in help_text.splitlines())


def test_build_missing_input_error_is_translated(monkeypatch, capsys, tmp_path) -> None:
    missing_input = tmp_path / "missing.html"
    monkeypatch.setattr(build_module, "_package_and_salt", lambda _options: ("app.c2a.i18ntest", None))

    exit_code = cli_module.main(["--lang", "ko", "build", str(missing_input), "--name", "Demo"])

    assert exit_code == 1
    error_output = capsys.readouterr().err
    assert f"입력 파일을 찾을 수 없습니다: {missing_input}" in error_output
    assert "경로와 파일명을 확인하세요" in error_output
    assert "Input file not found:" not in error_output


def test_korean_inspect_text_translates_labels_and_false_empty_values(capsys, tmp_path) -> None:
    html_file = tmp_path / "empty-inspect.html"
    html_file.write_text("<!doctype html><html><body>Hello</body></html>", encoding="utf-8")

    assert cli_module.main(["--lang", "ko", "inspect", str(html_file)]) == 0

    output = capsys.readouterr().out
    assert f"입력: {html_file}" in output
    assert "제목: (없음)" in output
    assert "JSX: 아니요 (없음, 블록=0)" in output
    assert "React 전역 객체: 아니요; React 스크립트: 아니요" in output
    assert "외부 호스트: (없음)" in output
    assert "relative reference" not in output
    assert "상대 참조: (없음)" in output


def test_korean_inspect_confidence_values_are_translated() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate("high") == "높음"
        assert i18n.translate("medium") == "중간"
        assert i18n.translate("low") == "낮음"


def test_korean_build_dry_run_translates_warning_detail(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    html_file = tmp_path / "wide.html"
    html_file.write_text(
        "<!doctype html><html><head><style>.container{max-width:1200px}</style></head>"
        "<body><div class='container'>Demo</div></body></html>",
        encoding="utf-8",
    )

    exit_code = cli_module.main(
        [
            "--lang",
            "ko",
            "build",
            str(html_file),
            "--name",
            "Demo",
            "--fresh-package",
            "--package-salt",
            "1a2b",
            "--dry-run",
            "--out",
            str(tmp_path / "out"),
        ]
    )

    assert exit_code == 0
    assert "[경고 · 높음] WIDE_LAYOUT: 고정 너비 레이아웃이 감지되었습니다." in capsys.readouterr().out


def test_doctor_table_translates_cells_and_aligns_korean_width() -> None:
    output = StringIO()
    rows = [
        CheckResult("adb", "warn", "Check ANDROID_HOME/PATH or run c2a setup.", "E0202"),
        CheckResult("Android SDK", "ok", "Build tools are available."),
    ]
    with i18n.language_context("ko"):
        print_table(rows, stream=output)
    lines = output.getvalue().splitlines()
    assert "항목" in lines[0] and "결과" in lines[0] and "설명" in lines[0]
    adb_line = next(line for line in lines if line.startswith("adb"))
    assert "WARN" in adb_line and "E0202" in adb_line
    assert "ANDROID_HOME/PATH" in adb_line
    header_result_column = _display_width(lines[0][: lines[0].index("결과")])
    row_result_column = _display_width(adb_line[: adb_line.index("WARN")])
    assert header_result_column == row_result_column


def test_utf8_stream_reconfiguration_is_safe(monkeypatch) -> None:
    class LegacyStream:
        def __init__(self) -> None:
            self.encoding = "cp1252"
            self.errors = "strict"

        def reconfigure(self, *, encoding: str, errors: str) -> None:
            self.encoding = encoding
            self.errors = errors

    stdout, stderr = LegacyStream(), LegacyStream()
    monkeypatch.setattr(i18n.sys, "stdout", stdout)
    monkeypatch.setattr(i18n.sys, "stderr", stderr)
    i18n.ensure_utf8_streams()
    assert (stdout.encoding, stdout.errors) == ("utf-8", "replace")
    assert (stderr.encoding, stderr.errors) == ("utf-8", "replace")


def test_cli_reconfigures_legacy_stream_before_localization_wrapper(monkeypatch) -> None:
    class LegacyStream:
        def __init__(self) -> None:
            self.encoding = "cp1252"
            self.errors = "strict"
            self.output: list[str] = []

        def reconfigure(self, *, encoding: str, errors: str) -> None:
            self.encoding = encoding
            self.errors = errors

        def write(self, value: str) -> int:
            self.output.append(value)
            return len(value)

        def flush(self) -> None:
            return None

    stdout, stderr = LegacyStream(), LegacyStream()
    monkeypatch.setattr(i18n.sys, "stdout", stdout)
    monkeypatch.setattr(i18n.sys, "stderr", stderr)
    with pytest.raises(SystemExit) as caught:
        cli_module.main(["--help", "--lang", "ko"])
    assert caught.value.code == 0
    assert stdout.encoding == "utf-8" and stdout.errors == "replace"
    assert "사용법:" in "".join(stdout.output)


def test_cli_and_sidecar_call_utf8_guard(monkeypatch, capsys) -> None:
    calls: list[str] = []
    monkeypatch.setattr(cli_module, "ensure_utf8_streams", lambda: calls.append("cli"))
    monkeypatch.setattr(sidecar_module, "ensure_utf8_streams", lambda: calls.append("sidecar"))
    with pytest.raises(SystemExit) as version_exit:
        cli_module.main(["--version"])
    assert version_exit.value.code == 0
    with pytest.raises(SystemExit):
        sidecar_module.main(["--help"])
    capsys.readouterr()
    assert calls == ["cli", "sidecar"]


def test_android_string_resources_are_complete_and_referenced() -> None:
    res_root = ROOT / "shell" / "app" / "src" / "main" / "res"

    def resource_keys(path: Path) -> set[str]:
        root = ET.parse(path).getroot()
        return {node.attrib["name"] for node in root.findall("string")}

    english = resource_keys(res_root / "values" / "strings.xml")
    korean = resource_keys(res_root / "values-ko" / "strings.xml")
    assert english
    assert english == korean
    references: set[str] = set()
    for source in (ROOT / "shell" / "app" / "src" / "main" / "java").rglob("*.kt"):
        references.update(re.findall(r"R\.string\.([A-Za-z0-9_]+)", source.read_text(encoding="utf-8")))
    assert references <= english


def test_source_has_no_raw_hangul_outside_localization_assets() -> None:
    roots = (
        ROOT / "cli" / "c2a",
        ROOT / "desktop" / "ui",
        ROOT / "desktop" / "src-tauri" / "src",
        ROOT / "desktop" / "scripts",
        ROOT / "shell" / "app" / "src",
        ROOT / "tools",
    )
    extra_files = (
        ROOT / "desktop" / "src-tauri" / "nsis-hooks.nsh",
        ROOT / "desktop" / "src-tauri" / "tauri.conf.json",
    )
    localized_assets = {
        ROOT / "cli" / "c2a" / "i18n.py",
    }
    findings: list[str] = []
    paths = [path for root in roots for path in root.rglob("*")]
    paths.extend(extra_files)
    for path in paths:
        if not path.is_file() or path in localized_assets or path.name.endswith("-ko.svg"):
            continue
        if path.parent == ROOT / "shell" / "app" / "src" / "main" / "res" / "values-ko":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        text = _strip_javascript_localization(text, path)
        for line_number, line in enumerate(text.splitlines(), start=1):
            check_escapes = path != ROOT / "cli" / "c2a" / "icon" / "glyph.py"
            if _has_hangul_or_escaped_hangul(line, check_escapes=check_escapes):
                findings.append(f"{path.relative_to(ROOT)}:{line_number}: {line.strip()}")
    assert not findings, "Korean text found outside localized assets:\n" + "\n".join(findings)


def test_language_resolution_and_async_context_isolation(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.delenv("C2A_LANG_FROM_HOME", raising=False)
    assert i18n.resolve_language() == "en"
    monkeypatch.setenv("C2A_LANG", "ko")
    assert i18n.resolve_language() == "ko"
    assert i18n.resolve_language("en") == "en"
    assert i18n.resolve_language("fr") == "en"

    async def read_in_context(language: str) -> str:
        with i18n.language_context(language):
            await asyncio.sleep(0)
            return i18n.get_language()

    async def run() -> list[str]:
        return await asyncio.gather(read_in_context("ko"), read_in_context("en"))

    assert asyncio.run(run()) == ["ko", "en"]
    assert i18n.get_language() == "ko"


def test_persisted_language_load_store_and_override_priority(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.delenv("C2A_LANG_FROM_HOME", raising=False)

    assert i18n.resolve_language() == "en"
    i18n.write_persisted_language("ko")
    assert i18n.read_persisted_language() == "ko"
    assert i18n.resolve_language() == "ko"

    monkeypatch.setenv("C2A_LANG", "en")
    assert i18n.resolve_language() == "en"
    assert i18n.resolve_language("ko") == "ko"

    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setenv("C2A_LANG_FROM_HOME", "1")
    assert i18n.resolve_language() == "ko"


def test_cli_accepts_language_before_or_after_subcommand(monkeypatch) -> None:
    monkeypatch.setenv("C2A_LANG", "en")
    base_args = ["build", "input.html", "--name", "Demo"]
    for argv in (
        ["--lang", "ko", *base_args],
        [*base_args, "--lang", "ko"],
    ):
        with i18n.language_context():
            args = _parser().parse_args(argv)
            assert args.lang == "ko"
            assert i18n.get_language() == "ko"

    monkeypatch.setenv("C2A_LANG", "ko")
    with i18n.language_context():
        args = _parser().parse_args(base_args)
        assert not hasattr(args, "lang")
        assert i18n.get_language() == "ko"


def test_job_worker_binds_its_language_and_restores_context(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.setattr(i18n, "read_persisted_language", lambda: "en")
    seen: list[str] = []
    job_dir = tmp_path / "job"
    input_path = job_dir / "input" / "input.html"
    output_dir = job_dir / "out"
    preview_dir = job_dir / "preview"
    work_dir = job_dir / "work"
    input_path.parent.mkdir(parents=True)
    output_dir.mkdir()
    preview_dir.mkdir()
    input_path.write_text("<html></html>", encoding="utf-8")

    def fake_build(options, *, on_step):
        seen.append(i18n.get_language())
        apk_path = Path(options.out) / "artifact.apk"
        apk_path.write_bytes(b"apk")
        return SimpleNamespace(apk_path=apk_path, report={"warnings": []}, work_path=None)

    monkeypatch.setattr(jobs_module.os, "setsid", lambda: None, raising=False)
    monkeypatch.setattr(jobs_module, "package_lock", lambda _package: __import__("contextlib").nullcontext())
    monkeypatch.setattr(build_module, "_package_and_salt", lambda _options: ("app.c2a.testpackage", None))

    jobs_module._job_build_process(
        str(job_dir),
        str(input_path),
        str(output_dir),
        str(preview_dir),
        str(work_dir),
        "Demo",
        {},
        None,
        fake_build,
        "ko",
    )

    assert seen == ["ko"]
    assert i18n.get_language() == "en"


def test_api_language_snapshot_sse_localization_and_svg_serving(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.setattr(
        server_module.toolchain_module,
        "toolchain_status",
        lambda: {"ready": True, "source": "system", "missing": [], "tools": {}, "metadata": None},
    )
    manager = JobManager(tmp_path / "jobs", max_workers=1)
    monkeypatch.setattr(manager, "_dispatch_locked", lambda: None)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)

    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        response = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": "<html></html>", "name": "Korean job", "lang": "ko"},
        )
        assert response.status_code == 202
        job = manager._jobs[response.json()["id"]]
        assert job.lang == "ko"

        query_response = client.post(
            "/api/jobs?lang=en",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": "<html></html>", "name": "Query language", "lang": "ko"},
        )
        assert query_response.status_code == 202
        assert manager._jobs[query_response.json()["id"]].lang == "en"

        header_response = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin", "X-C2A-Lang": "ko"},
            json={"html": "<html></html>", "name": "Header language", "lang": "en"},
        )
        assert header_response.status_code == 202
        assert manager._jobs[header_response.json()["id"]].lang == "ko"

        with i18n.language_context("en"):
            manager._publish(job, "warn", code="E0104", message="Warning E0104: resolve this warning.")
        assert job.events[-1]["message"] == "경고 E0104를 해결하세요."

        for filename in (
            "install-source-setting.svg",
            "install-source-setting-ko.svg",
            "install-confirmation-play-protect.svg",
            "install-confirmation-play-protect-ko.svg",
        ):
            image = client.get(f"/guide/images/{filename}")
            assert image.status_code == 200
            assert image.headers["content-type"].startswith("image/svg+xml")

    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert "localStorage.getItem('c2a_lang')" not in html
    assert "localStorage.setItem('c2a_lang',lang)" not in html
    assert "new URL('/api/language',location.href)" in html
    assert "fetch('/api/language'" in html
    assert "new URLSearchParams(location.search).get('lang')" in html
    assert "url.searchParams.delete('lang')" in html
    assert "url.searchParams.set('lang',lang)" not in html
    assert "X-C2A-Lang" in html
    assert 'data-i18n-source="Connected to c2a serve."' in html
    assert "line.dataset.i18nSource=message" in html
    web_ko = _web_korean_dictionary()
    assert web_ko["Full bleed"] == "전체 채움"
    assert web_ko["Small · basic · 360×800"] == "소형 · 기본 · 360×800"
    assert web_ko["Foldable unfolded · 708×823"] == "폴더블 펼침 · 708×823"
    assert web_ko["10-inch tablet · standard · 800×1280"] == "10인치 태블릿 · 표준 · 800×1280"
    assert web_ko["Galaxy Tab S4 · 712×1138"] == "갤럭시 탭 S4 · 712×1138"
    assert web_ko["Galaxy Tab S9 · 640×1024"] == "갤럭시 탭 S9 · 640×1024"
    assert i18n.translate("10-inch tablet · standard · 800×1280", "ko") == "10인치 태블릿 · 표준 · 800×1280"
    assert i18n.translate("Galaxy Tab S4 · 712×1138", "ko") == "갤럭시 탭 S4 · 712×1138"
    assert i18n.translate("Galaxy Tab S9 · 640×1024", "ko") == "갤럭시 탭 S9 · 640×1024"
    assert web_ko["Language"] == "언어"
    assert web_ko["Preview Device preset"] == "미리보기 기기 프리셋"
    assert web_ko["Portrait"] == "세로"
    assert web_ko["Landscape"] == "가로"
    assert web_ko["Ready"] == "준비됨"
    icon_limit = "app/icon.png changes the running window icon only; the Windows executable's embedded file icon is unchanged."
    icon_limit_ko = "app/icon.png는 실행 중 창 아이콘만 바꾸며 Windows 실행 파일에 포함된 파일 아이콘은 바뀌지 않습니다."
    assert i18n.EN[icon_limit] == icon_limit
    assert i18n.KO[icon_limit] == icon_limit_ko
    assert web_ko[icon_limit] == icon_limit_ko
    assert f'data-i18n-source="{icon_limit}"' in html
    assert web_ko["Switch to landscape mode"] == "가로 모드로 전환"
    assert web_ko["Switch to portrait mode"] == "세로 모드로 전환"
    assert web_ko["Add HTML to see\n{width}×{height} approximate preview"] == (
        "HTML을 추가하면\n{width}×{height} 근사 미리보기가 표시됩니다."
    )
    assert "HTTPS CDN만 허용됩니다." in web_ko[
        "{size} {mode} frame · iframe CSS viewport {size}px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed."
    ]
    assert "logLine('Build complete · APK ready')" in html
    assert "logLine('Build complete · APK ready','',true)" not in html



def test_p6_web_guide_and_refresh_controls_are_localized() -> None:
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    catalog = _web_korean_dictionary()
    expected = {
        "Guide": "가이드",
        "Quick guide": "빠른 안내",
        "Refresh profiles": "프로필 새로고침",
        "Refresh devices": "기기 새로고침",
        "Choose a connected USB device. If the phone asks, approve USB debugging, then refresh the device list.": "연결된 USB 기기를 선택하세요. 휴대폰에서 요청하면 USB 디버깅을 승인한 뒤 기기 목록을 새로고침하세요.",
        "Select a profile before building over an existing app; this keeps the same app identity.": "기존 앱에 덮어 설치하려면 먼저 프로필을 선택하세요. 같은 앱 정체성을 유지합니다.",
        "After approval or a completed build, refresh the device and profile lists.": "승인 후 또는 빌드 완료 후 기기와 프로필 목록을 새로고침하세요.",
        "For QR delivery, the phone and computer must be on the same Wi-Fi; choose a reachable address and scan the QR code.": "QR로 전달하려면 휴대폰과 PC가 같은 Wi-Fi에 있어야 합니다. 접속 가능한 주소를 선택하고 QR 코드를 스캔하세요.",
    }
    for source, translated in expected.items():
        assert catalog[source] == translated
        assert f'data-i18n-source="{source}"' in html or source in html
    assert 'id="quickGuideButton"' in html and 'id="quickGuidePanel"' in html
    assert 'id="profilesRefreshButton"' in html and 'id="adbRefreshButton"' in html
    assert "Promise.all([loadProfiles(),p5RefreshAdbStatus()])" in html
