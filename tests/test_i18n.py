from __future__ import annotations

import asyncio
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from c2a import build as build_module
from c2a import i18n
from c2a.cli import _parser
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
        parser = _parser()
        build_parser = parser._subparsers._group_actions[0].choices["build"]
        help_text = build_parser.format_help()
        assert "패키지 이름을 만들 때 사용할 선택적 slug" in help_text
        assert "아이콘 및 테마 배경색 (#RRGGBB)" in help_text


def test_source_has_no_raw_hangul_outside_localization_assets() -> None:
    roots = (ROOT / "cli" / "c2a", ROOT / "desktop" / "ui", ROOT / "desktop" / "src-tauri" / "src")
    findings: list[str] = []
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.name == "i18n.py" or path.name.endswith("-ko.svg"):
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
