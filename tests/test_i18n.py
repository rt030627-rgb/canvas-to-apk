from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from collections import Counter
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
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


def _placeholders(template: str) -> Counter[str]:
    return Counter(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)", template))


def test_catalog_keys_and_format_placeholders_match() -> None:
    assert set(i18n.EN) == set(i18n.KO)
    assert all(_placeholders(i18n.EN[key]) == _placeholders(i18n.KO[key]) for key in i18n.EN)


def test_dynamic_messages_and_cli_help_use_complete_translations() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate("zipalign not found.") == "필요한 도구가 설치되어 있지 않습니다: zipalign."
        assert i18n.translate("Input exceeds 30 MB (12.25 MB)") == "입력 용량이 30MB를 초과했습니다(12.25 MB)."
        assert i18n.translate("Input file not found: /missing/app.html") == "입력 파일을 찾을 수 없습니다: /missing/app.html"
        assert i18n.translate("Fixed-width candidate: 320px") == "고정 폭 후보: 320px"
        parser = _parser()
        build_parser = parser._subparsers._group_actions[0].choices["build"]
        help_text = build_parser.format_help()
        assert "패키지 이름을 만들 때 사용할 선택적 slug" in help_text
        assert "아이콘 및 테마 배경색 (#RRGGBB)" in help_text


def test_translate_does_not_rewrite_arbitrary_substrings() -> None:
    with i18n.language_context("ko"):
        assert i18n.translate("/Office/") == "/Office/"
        assert i18n.translate("A path contains /Office/ and stays intact") == "A path contains /Office/ and stays intact"
        assert i18n.translate("zipalign not found.") == "필요한 도구가 설치되어 있지 않습니다: zipalign."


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
    assert "[warn] WIDE_LAYOUT: 고정 폭 후보: 1200px" in capsys.readouterr().out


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
        ROOT / "shell" / "app" / "src",
    )
    findings: list[str] = []
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.name == "i18n.py" or path.name.endswith("-ko.svg"):
                continue
            if path.parent == ROOT / "shell" / "app" / "src" / "main" / "res" / "values-ko":
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                if re.search(r"[가-힣]", line):
                    findings.append(f"{path.relative_to(ROOT)}:{line_number}: {line.strip()}")
    assert not findings, "Raw Korean text found outside localized assets:\n" + "\n".join(findings)


def test_language_resolution_and_async_context_isolation(monkeypatch) -> None:
    monkeypatch.delenv("C2A_LANG", raising=False)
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
    assert "localStorage.getItem('c2a_lang')" in html
    assert "localStorage.setItem('c2a_lang',lang)" in html
    assert "X-C2A-Lang" in html
    assert 'data-i18n-source="Connected to c2a serve."' in html
    assert "line.dataset.i18nSource=message" in html
    assert '"Full bleed":"\\uc804\\uccb4 \\ucc44\\uc6c0"' in html
    assert '"Small · basic · 360×800":"\\uc18c\\ud615 · \\uae30\\ubcf8 · 360×800"' in html
    assert '"Foldable unfolded · 708×823":"\\ud3f4\\ub354\\ube14 \\ud3bc\\uce68 · 708×823"' in html
    assert '"Add HTML to see\\n{width}×{height} approximate preview"' in html
    assert "logLine('Build complete · APK ready')" in html
    assert "logLine('Build complete · APK ready','',true)" not in html
