from __future__ import annotations

import io
import json
import re
import socket
import threading
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from c2a import i18n as i18n_module
from c2a.errors import C2AError
from c2a.web import server as server_module
from c2a.web.jobs import MAX_HTML_BYTES, JobManager
from c2a.web.preview import (
    PreviewServer,
    _canonical_host,
    preview_csp,
    ui_origin_from_host,
)
from c2a.web.server import (
    MAX_REQUEST_BYTES,
    SESSION_COOKIE,
    build_allowed_hosts,
    create_app,
)
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "local-test-token"
BASE = "http://127.0.0.1:9000"
PREVIEW_SESSION = "test-preview-session"


def _headers(**extra: str) -> dict[str, str]:
    return {"Host": "127.0.0.1:9000", **extra}


@pytest.fixture(autouse=True)
def _default_ready_toolchain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "source": "system", "missing": [], "tools": {}, "metadata": None},
    )


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.details_depth = 0
        self.script_depth = 0
        self.visible: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "details":
            self.details_depth += 1
        elif tag == "script":
            self.script_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "details":
            self.details_depth -= 1
        elif tag == "script":
            self.script_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.details_depth == 0 and self.script_depth == 0:
            self.visible.append(data)


def _fake_build(options, *, on_step=None):
    time.sleep(0.2)
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    input_path = Path(options.input_path)
    input_files = (
        sorted(path.relative_to(input_path).as_posix() for path in input_path.rglob("*") if path.is_file())
        if input_path.is_dir()
        else []
    )
    (out / "captured.json").write_text(
        json.dumps(
            {
                "engine": options.engine,
                "name": options.name,
                "emoji": options.emoji,
                "glyph": options.glyph,
                "icon": options.icon,
                "input_path": str(input_path),
                "input_is_dir": input_path.is_dir(),
                "input_files": input_files,
                "entry": getattr(options, "entry", None),
                "offline_bundle": getattr(options, "offline_bundle", False),
                "font_failure_policy": getattr(options, "font_failure_policy", "strict"),
            }
        ),
        encoding="utf-8",
    )
    work = Path(options.work_root) / "fake-work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "index.html").write_text(
        '<!doctype html><html><script>parent.document.title</script></html>', encoding="utf-8"
    )
    apk = out / "app.apk"
    apk.write_bytes(b"signed-apk")
    report = {
        "build": {"package": "app.c2a.webtest123", "versionCode": 1, "versionName": "1.0"},
        "input": {"title": "Test page"},
        "analysis": {"hosts": ["cdn.example"]},
        "warnings": [{"severity": "warn", "code": "CLEARTEXT_CDN", "detail": "http resource"}],
        "offline": {
            "enabled": bool(getattr(options, "offline_bundle", False)),
            "hosts": ["cdn.example"],
            "warnings": [],
        },
        "icon": {"source": "emoji"},
        "apk": {"bytes": len(b"signed-apk"), "versionCode": 1, "versionName": "1.0"},
        "patches": {},
        "theme": {},
    }
    steps = ("analyze", "patch", "icon", "zip", "sign")
    for name in steps:
        if name == "analyze" and on_step is not None:
            on_step(SimpleNamespace(name=name, status="ok", detail="HTML parsed", code=None))
            time.sleep(0.2)
        elif on_step is not None:
            on_step(SimpleNamespace(name=name, status="ok", detail=f"{name} done", code=None))
    return SimpleNamespace(
        report=report,
        report_path=out / "report.json",
        apk_path=apk,
        work_path=work,
        steps=(),
    )


def _wait_done(client: TestClient, job_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{job_id}", headers=_headers())
        assert response.status_code == 200
        body = response.json()
        if body["status"] in {"done", "error"}:
            return body
        time.sleep(0.01)
    raise AssertionError("job did not finish in 5 seconds")


def _offline_failure_build(_options, *, on_step=None):
    error = C2AError("E0201", "Mock offline bundle failure.")
    error.offline_report = {
        "enabled": True,
        "user_agent": "Chrome/131.0.0.0",
        "unresolved": [{"url": "https://cdnjs.cloudflare.com/app.js", "reason": "mock HTTP error"}],
        "warnings": [],
        "downloads": [],
        "removed_sri": [],
        "removed_attributes": [],
        "total_bytes": 0,
        "requests": 1,
    }
    raise error


def test_build_allowed_hosts_follow_bind_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("c2a.web.server.lan_ips", lambda: {"192.168.1.12", "2001:db8::5"})
    assert build_allowed_hosts("127.0.0.1", 9000) == {
        "localhost:9000",
        "127.0.0.1:9000",
        "[::1]:9000",
    }
    assert "192.168.1.12:9000" in build_allowed_hosts("0.0.0.0", 9000)
    assert "[2001:db8::5]:9000" in build_allowed_hosts("0.0.0.0", 9000)
    assert "127.0.0.1:8787" not in build_allowed_hosts("127.0.0.1", 9000)


def test_preferred_lan_ip_chooses_private_address_when_route_probe_has_no_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("c2a.web.server.socket.socket", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("no route")))
    assert server_module.preferred_lan_ip({"8.8.8.8", "172.24.4.5", "192.168.1.12"}, version=4) == "172.24.4.5"


def test_api_guard_rejects_bad_host_origin_and_missing_auth(tmp_path: Path) -> None:
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app) as client:
        missing = client.get("/api/health", headers=_headers())
        assert missing.status_code == 401
        assert missing.json()["error"] == "E0008"

        missing_guide = client.get("/api/guide", headers=_headers())
        assert missing_guide.status_code == 401
        assert missing_guide.json()["error"] == "E0008"

        missing_job_auth = client.post(
            "/api/jobs",
            headers=_headers(),
            json={"html": "<html></html>", "name": "Unauthenticated"},
        )
        assert missing_job_auth.status_code == 401
        assert missing_job_auth.json()["error"] == "E0008"

        bad_host = client.get(
            "/api/health",
            headers={"Host": "evil.example:9000", "Authorization": f"Bearer {TOKEN}"},
        )
        assert bad_host.status_code == 403
        assert bad_host.json()["error"] == "E0006"

        for origin in ("https://evil.example", "null"):
            bad_origin = client.get(
                "/api/health",
                headers=_headers(Origin=origin, Authorization=f"Bearer {TOKEN}"),
            )
            assert bad_origin.status_code == 403
            assert bad_origin.json()["error"] == "E0007"

        bad_fetch_site = client.get(
            "/api/health",
            headers=_headers(**{"Sec-Fetch-Site": "cross-site", "Authorization": f"Bearer {TOKEN}"}),
        )
        assert bad_fetch_site.status_code == 403
        assert bad_fetch_site.json()["error"] == "E0007"

        accepted = client.get("/api/health", headers=_headers(Authorization=f"Bearer {TOKEN}"))
        assert accepted.status_code == 200
        assert accepted.json()["engine"] == "c"


def test_api_inspect_is_guarded_returns_warning_fields_and_redacts_api_keys(tmp_path: Path) -> None:
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    html = f'<html><body><script>const apiKey="{secret}";new OpenAI()</script><img src="./icon.png"></body></html>'
    with TestClient(app, base_url=BASE) as client:
        payload = {"html": html}
        assert client.post("/api/inspect", headers=_headers(), json=payload).status_code == 401

        bad_host = client.post(
            "/api/inspect",
            headers={"Host": "evil.example:9000", "Authorization": f"Bearer {TOKEN}"},
            json=payload,
        )
        assert bad_host.status_code == 403
        assert bad_host.json()["error"] == "E0006"

        bad_origin = client.post(
            "/api/inspect",
            headers=_headers(Origin="https://evil.example", Authorization=f"Bearer {TOKEN}"),
            json=payload,
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["error"] == "E0007"

        multipart_auth_missing = client.post(
            "/api/inspect",
            headers=_headers(),
            files={"file": ("page.html", html.encode("utf-8"), "text/html")},
        )
        assert multipart_auth_missing.status_code == 401
        multipart_bad_host = client.post(
            "/api/inspect",
            headers={"Host": "evil.example:9000", "Authorization": f"Bearer {TOKEN}"},
            files={"file": ("page.html", html.encode("utf-8"), "text/html")},
        )
        assert multipart_bad_host.status_code == 403
        assert multipart_bad_host.json()["error"] == "E0006"
        multipart_bad_origin = client.post(
            "/api/inspect",
            headers=_headers(Origin="https://evil.example", Authorization=f"Bearer {TOKEN}"),
            files={"file": ("page.html", html.encode("utf-8"), "text/html")},
        )
        assert multipart_bad_origin.status_code == 403
        assert multipart_bad_origin.json()["error"] == "E0007"

        response = client.post(
            "/api/inspect",
            headers=_headers(Authorization=f"Bearer {TOKEN}"),
            json=payload,
        )
        assert response.status_code == 200
        report = response.json()
        assert {warning["code"] for warning in report["warnings"]} >= {"API_KEY_EMBEDDED", "MULTI_FILE"}
        embedded = next(warning for warning in report["warnings"] if warning["code"] == "API_KEY_EMBEDDED")
        assert embedded["confidence"] == "high"
        assert embedded["params"]["value_redacted"] is True
        assert secret not in response.text

        uploaded = client.post(
            "/api/inspect",
            headers=_headers(Authorization=f"Bearer {TOKEN}"),
            files={"file": ("page.html", html.encode("utf-8"), "text/html")},
        )
        assert uploaded.status_code == 200
        assert uploaded.json()["schema"] == 2
        assert "API_KEY_EMBEDDED" in {warning["code"] for warning in uploaded.json()["warnings"]}
        assert secret not in uploaded.text


def test_api_inspect_multipart_enforces_html_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_module, "MAX_HTML_BYTES", 64)
    monkeypatch.setattr(server_module, "MAX_REQUEST_BYTES", 512)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        headers = _headers(Authorization=f"Bearer {TOKEN}")
        accepted = client.post(
            "/api/inspect",
            headers=headers,
            files={"file": ("small.html", b"<html><body>ok</body></html>", "text/html")},
        )
        assert accepted.status_code == 200

        oversized = client.post(
            "/api/inspect",
            headers=headers,
            files={"file": ("large.html", b"x" * 65, "text/html")},
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"] == "E0703"


def test_project_upload_inspect_and_build_preserve_paths_and_require_entry(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web", job_manager=manager)
    html = (
        b'<html><head><link rel="stylesheet" href="css/main.css"></head>'
        b'<body><img src="images/pixel.png"><script src="js/app.js"></script></body></html>'
    )
    project_files = [
        ("project_file", ("index.html", html, "text/html")),
        ("project_file", ("css/main.css", b'body{background:url("../images/pixel.png")}', "text/css")),
        ("project_file", ("js/app.js", b"console.log('bundled')", "text/javascript")),
        ("project_file", ("images/pixel.png", b"png-data", "image/png")),
        ("project_file", ("sub/game.html", b"<html><title>Game</title></html>", "text/html")),
    ]
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        headers = _headers()
        inspected = client.post("/api/inspect", headers=headers, files=project_files)
        assert inspected.status_code == 200
        report = inspected.json()
        assert report["htmlFiles"] == ["index.html", "sub/game.html"]
        assert report["suggestedEntry"] is None
        selected = client.post(
            "/api/inspect",
            headers=headers,
            data={"entry": "sub/game.html"},
            files=project_files,
        )
        assert selected.status_code == 200
        assert selected.json()["selectedEntry"] == "sub/game.html"
        assert "MULTI_FILE" not in {warning["code"] for warning in selected.json()["warnings"]}

        no_entry = client.post(
            "/api/jobs",
            headers=headers,
            data={"name": "Game", "options": "{}"},
            files=project_files,
        )
        assert no_entry.status_code == 422

        submitted = client.post(
            "/api/jobs",
            headers=headers,
            data={"name": "Game", "entry": "sub/game.html", "options": "{}"},
            files=project_files,
        )
        assert submitted.status_code == 202
        finished = _wait_done(client, submitted.json()["id"])
        assert finished["status"] == "done"
        captured = json.loads((tmp_path / "jobs" / submitted.json()["id"] / "out" / "captured.json").read_text())
        assert captured["input_is_dir"] is True
        assert captured["entry"] == "sub/game.html"
        assert captured["input_files"] == ["css/main.css", "images/pixel.png", "index.html", "js/app.js", "sub/game.html"]


def test_project_zip_upload_is_validated_and_staged(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web", job_manager=manager)
    archive_buffer = __import__("io").BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<html><title>ZIP</title></html>")
        archive.writestr("assets/app.js", "console.log('zip')")
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        response = client.post(
            "/api/jobs",
            headers=_headers(),
            data={"name": "ZIP project", "options": "{}"},
            files={"project_zip": ("project.zip", archive_buffer.getvalue(), "application/zip")},
        )
        assert response.status_code == 202
        finished = _wait_done(client, response.json()["id"])
        assert finished["status"] == "done"
        captured = json.loads((tmp_path / "jobs" / response.json()["id"] / "out" / "captured.json").read_text())
        assert captured["input_is_dir"] is False
        assert Path(captured["input_path"]).suffix == ".zip"
        assert captured["entry"] == "index.html"


def test_language_api_is_guarded_persistent_and_respects_explicit_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.delenv("C2A_LANG_FROM_HOME", raising=False)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "jobs")

    with TestClient(app, base_url=BASE) as client:
        assert client.get("/api/language", headers=_headers()).status_code == 401
        bad_origin = client.get(
            "/api/language",
            headers=_headers(Origin="https://evil.example", Authorization=f"Bearer {TOKEN}"),
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["error"] == "E0007"

        headers = _headers(Authorization=f"Bearer {TOKEN}")
        assert client.get("/api/language", headers=headers).json() == {"language": "en"}
        desktop_redirect = client.get(f"/?t={TOKEN}&lang=ko&desktop=1", follow_redirects=False)
        assert desktop_redirect.status_code == 303
        assert desktop_redirect.headers["location"] == "/?lang=ko&desktop=1"
        saved = client.post("/api/language", headers=headers, json={"language": "ko"})
        assert saved.status_code == 200
        assert saved.json() == {"language": "ko"}
        assert (home / "language").read_text(encoding="utf-8") == "ko\n"
        invalid = client.post("/api/language", headers=headers, json={"language": "fr"})
        assert invalid.status_code == 422

    reloaded = create_app(
        host="127.0.0.1", port=9001, token=TOKEN, storage_root=tmp_path / "jobs-reloaded"
    )
    with TestClient(reloaded, base_url="http://127.0.0.1:9001") as client:
        headers = {"Host": "127.0.0.1:9001", "Authorization": f"Bearer {TOKEN}"}
        assert client.get("/api/language", headers=headers).json() == {"language": "ko"}
        assert client.get("/api/language?lang=en", headers=headers).json() == {"language": "en"}
        assert (home / "language").read_text(encoding="utf-8") == "ko\n"

    monkeypatch.setenv("C2A_LANG", "en")
    cli_override = create_app(
        host="127.0.0.1",
        port=9002,
        token=TOKEN,
        storage_root=tmp_path / "jobs-cli",
        language_override="ko",
    )
    with TestClient(cli_override, base_url="http://127.0.0.1:9002") as client:
        headers = {"Host": "127.0.0.1:9002", "Authorization": f"Bearer {TOKEN}"}
        assert client.get("/api/language", headers=headers).json() == {"language": "ko"}
        assert client.get("/api/language?lang=en", headers=headers).json() == {"language": "en"}


def test_ui_scale_api_is_guarded_validated_and_persistent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setenv("C2A_HOME", str(home))
    app = create_app(host="127.0.0.1", port=9010, token=TOKEN, storage_root=tmp_path / "scale-jobs")
    with TestClient(app, base_url="http://127.0.0.1:9010") as client:
        assert client.get("/api/ui-scale").status_code == 401
        headers = {"Host": "127.0.0.1:9010", "Authorization": f"Bearer {TOKEN}"}
        assert client.get("/api/ui-scale", headers=headers).json() == {"scale": 100}
        saved = client.post("/api/ui-scale", headers=headers, json={"scale": 75})
        assert saved.status_code == 200
        assert saved.json() == {"scale": 75}
        assert (home / "ui-scale").read_text(encoding="ascii") == "75\n"
        assert client.post("/api/ui-scale", headers=headers, json={"scale": 60}).status_code == 422
        assert client.post("/api/ui-scale", headers=headers, json={"scale": True}).status_code == 422

    restarted = create_app(
        host="127.0.0.1", port=9011, token=TOKEN, storage_root=tmp_path / "scale-jobs-restarted"
    )
    with TestClient(restarted, base_url="http://127.0.0.1:9011") as client:
        headers = {"Host": "127.0.0.1:9011", "Authorization": f"Bearer {TOKEN}"}
        assert client.get("/api/ui-scale", headers=headers).json() == {"scale": 75}


def test_toolchain_setup_api_polls_background_progress_and_refreshes_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {"ready": False}

    def status():
        return {
            "ready": state["ready"],
            "source": "managed" if state["ready"] else None,
            "missing": [] if state["ready"] else ["zipalign", "aapt2", "apksigner", "java17"],
            "tools": {},
            "metadata": None,
        }

    def setup(*, accept_licenses=False, progress=None):
        assert accept_licenses is True
        if progress:
            progress({"stage": "download", "progress": 25, "message": "공식 파일 다운로드 중"})
        time.sleep(0.03)
        state["ready"] = True
        if progress:
            progress({"stage": "done", "progress": 100, "message": "설치 완료"})
        return {"status": "installed", "manifest": {"buildTools": {"version": "36.0.0"}}}

    monkeypatch.setattr("c2a.web.server.toolchain_module.toolchain_status", status)
    monkeypatch.setattr("c2a.web.server.toolchain_module.setup_toolchain", setup)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        assert client.get("/api/toolchain/status", headers=_headers()).status_code == 401
        client.get("/?t=" + TOKEN, follow_redirects=False)
        initial = client.get("/api/toolchain/status", headers=_headers())
        assert initial.status_code == 200
        assert initial.json()["toolchain"]["ready"] is False
        assert initial.json()["toolchain"]["missing"] == ["zipalign", "aapt2", "apksigner", "java17"]

        blocked = client.post("/api/toolchain/setup", headers=_headers(), json={"accept_licenses": False})
        assert blocked.status_code == 403
        assert blocked.json()["error"] == "E0600"
        started = client.post("/api/toolchain/setup", headers=_headers(), json={"accept_licenses": True})
        assert started.status_code == 202
        assert started.json()["status"] == "queued"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            current = client.get("/api/toolchain/status", headers=_headers()).json()
            if current["setup"] and current["setup"]["status"] in {"done", "error"}:
                break
            time.sleep(0.01)
        assert current["setup"]["status"] == "done"
        assert current["setup"]["progress"] == 100
        assert current["toolchain"]["ready"] is True

        ui = client.get("/", headers={"Host": "127.0.0.1:9000"}).text
        assert 'id="toolchainSetupCard"' in ui
        assert 'id="toolchainSetupButton"' in ui
        assert "Install build tools automatically" in ui
        assert "refreshToolchainStatus()" in ui
        assert "toolchainLicenseConsent" in ui and "accept_licenses" in ui
        assert "buildInstallButton" in ui and "devicePlanId" in ui


@pytest.mark.parametrize("worker", ["adb", "toolchain"])
def test_setup_worker_errors_are_translated_to_selected_language(
    worker: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.delenv("C2A_LANG", raising=False)
    monkeypatch.delenv("C2A_LANG_FROM_HOME", raising=False)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "jobs")

    def fail_setup(**_kwargs):
        raise C2AError(
            "E0602",
            "The download address is not an official source: https://example.invalid",
            "Use an official distribution source.",
        )

    if worker == "adb":
        monkeypatch.setattr(
            "c2a.web.server.adb_module.find_adb",
            lambda: (_ for _ in ()).throw(C2AError("E0602", "No system ADB")),
        )
        monkeypatch.setattr("c2a.web.server.toolchain_module.setup_managed_adb", fail_setup)
        start_path = "/api/adb/setup"
        status_path = "/api/adb/status"
        consent = {"accept_license": True}
    else:
        monkeypatch.setattr("c2a.web.server.toolchain_module.setup_toolchain", fail_setup)
        start_path = "/api/toolchain/setup"
        status_path = "/api/toolchain/status"
        consent = {"accept_licenses": True}

    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        headers = _headers()
        saved = client.post("/api/language", headers=headers, json={"language": "ko"})
        assert saved.status_code == 200
        started = client.post(start_path, headers=headers, json=consent)
        assert started.status_code == 202
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            current = client.get(status_path, headers=headers).json()
            setup = current["setup"]
            if setup and setup["status"] in {"done", "error"}:
                break
            time.sleep(0.01)

    assert setup["status"] == "error"
    assert setup["message"].startswith("다운로드 주소가 공식 출처가 아닙니다: ")


def test_build_api_rejects_when_required_toolchain_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": False, "missing": ["zipalign"]},
    )
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        response = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": "<html></html>", "name": "blocked"},
        )
        assert response.status_code == 503
        assert response.json()["error"] == "E0001"
        assert "automatic installation button" in response.json()["detail"]


def test_adb_status_api_preserves_windows_device_and_attention_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adb_path = tmp_path / "platform-tools" / "adb.exe"
    devices = [
        {"serial": "R3KL20DQZMN", "status": "device", "model": "SM_S942N", "product": "m1sksx", "usb": "", "transport": "3"},
        {"serial": "SAMSUNG-UNAUTH", "status": "unauthorized", "model": "SM_S942N", "usb": "", "transport": "4"},
        {"serial": "SAMSUNG-OFFLINE", "status": "offline", "model": "SM_S942N", "usb": "", "transport": "5"},
    ]
    monkeypatch.setattr(server_module.adb_module, "find_adb", lambda: adb_path)
    monkeypatch.setattr(server_module.adb_module, "managed_tools_root", lambda: tmp_path / "managed")
    monkeypatch.setattr(server_module.adb_module, "list_devices", lambda: {"devices": devices})
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, headers=_headers(), follow_redirects=False)
        response = client.get("/api/adb/status", headers=_headers())

    assert response.status_code == 200
    assert response.json()["adb"]["devices"] == devices


@pytest.mark.parametrize(("status", "error_code"), [("unauthorized", "E0606"), ("offline", "E0607")])
def test_device_plan_api_returns_attention_state_errors(
    status: str, error_code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject_plan(_options, _serial, *, allow_downgrade=False):
        message = "The Android device is unauthorized." if status == "unauthorized" else "The Android device is offline."
        raise C2AError(error_code, message, "Approve USB debugging or reconnect the device.")

    monkeypatch.setattr(server_module.adb_module, "plan_build", reject_plan)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, headers=_headers(), follow_redirects=False)
        response = client.post(
            "/api/device/plan",
            headers=_headers(),
            json={"html": "<html><title>Plan</title></html>", "serial": "SAMSUNG", "options": {}},
        )

    assert response.status_code == 409
    assert response.json()["error"] == error_code


def test_device_build_plan_requires_confirmation_and_is_consumed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans: list[tuple[str, bool]] = []

    def fake_plan(_options, serial, *, allow_downgrade=False):
        plans.append((serial, allow_downgrade))
        return {
            "serial": serial,
            "model": "Pixel_8",
            "package": "app.c2a.webtest123",
            "deviceVersionCode": 10,
            "localNextVersionCode": 8,
            "versionCode": 11,
            "versionCodeSource": "max(local next versionCode, device versionCode + 1)",
            "requiresDowngrade": False,
            "allowDowngrade": False,
            "packageSalt": None,
            "createdAt": time.time(),
        }

    monkeypatch.setattr("c2a.web.server.adb_module.plan_build", fake_plan)
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web", job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        headers = _headers()
        planned = client.post(
            "/api/device/plan",
            headers=headers,
            json={
                "html": "<html><title>Plan</title></html>",
                "serial": "USB-1",
                "options": {},
                "versionCode": 11,
            },
        )
        assert planned.status_code == 200
        assert planned.json()["requiresConfirmation"] is True
        plan_id = planned.json()["planId"]
        denied = client.post(
            "/api/jobs",
            headers=headers,
            json={
                "html": "<html><title>Plan</title></html>",
                "options": {},
                "devicePlanId": plan_id,
                "deviceConfirm": False,
            },
        )
        assert denied.status_code == 422
        assert denied.json()["error"] == "E0619"
        accepted = client.post(
            "/api/jobs",
            headers=headers,
            json={
                "html": "<html><title>Plan</title></html>",
                "options": {},
                "devicePlanId": plan_id,
                "deviceConfirm": True,
            },
        )
        assert accepted.status_code == 202
        job = manager.get(accepted.json()["id"])
        assert job is not None and job.device_plan is not None
        assert job.device_plan["confirmed"] is True
        assert job.options["version_code"] == 11
        assert plan_id not in app.state.device_plans
        replay = client.post(
            "/api/jobs",
            headers=headers,
            json={
                "html": "<html></html>",
                "options": {},
                "devicePlanId": plan_id,
                "deviceConfirm": True,
            },
        )
        assert replay.status_code == 422
        assert replay.json()["error"] == "E0618"
    manager.close()


@pytest.mark.parametrize("project_kind", ["folder", "zip"])
def test_project_device_plan_upload_then_confirmed_job(
    project_kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry_html = b"<html><title>Project install</title></html>"
    observed: dict[str, object] = {}

    def fake_plan(options, serial, *, allow_downgrade=False):
        observed["html"] = Path(options.input_path).read_bytes()
        observed["name"] = options.name
        observed["version_code"] = options.version_code
        observed["safe"] = options.safe
        observed["serial"] = serial
        observed["allow_downgrade"] = allow_downgrade
        return {
            "serial": serial,
            "model": "Pixel_8",
            "package": "app.c2a.webtest123",
            "deviceVersionCode": 10,
            "localNextVersionCode": 8,
            "versionCode": options.version_code,
            "versionCodeSource": "explicit versionCode",
            "requiresDowngrade": False,
            "allowDowngrade": allow_downgrade,
            "packageSalt": None,
            "createdAt": time.time(),
        }

    monkeypatch.setattr(server_module.adb_module, "plan_build", fake_plan)
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web", job_manager=manager)
    if project_kind == "folder":
        project_uploads = [
            ("project_file", ("index.html", entry_html, "text/html")),
            ("project_file", ("assets/app.js", b"window.ready=true", "text/javascript")),
        ]
        expected_directory_input = True
    else:
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("index.html", entry_html)
            archive.writestr("assets/app.js", "window.ready=true")
        project_uploads = {"project_zip": ("project.zip", archive_buffer.getvalue(), "application/zip")}
        expected_directory_input = False

    try:
        with TestClient(app, base_url=BASE) as client:
            client.get("/?t=" + TOKEN, headers=_headers(), follow_redirects=False)
            headers = _headers()
            plan_response = client.post(
                "/api/device/plan",
                headers=headers,
                data={
                    "entry": "index.html",
                    "serial": "USB-1",
                    "name": "Project install",
                    "options": json.dumps({"safe": "pad"}),
                    "versionCode": "11",
                    "allowDowngrade": "false",
                    "runAfterInstall": "true",
                },
                files=project_uploads,
            )
            assert plan_response.status_code == 200, plan_response.text
            planned = plan_response.json()
            assert planned["requiresConfirmation"] is True
            assert planned["plan"]["runAfterInstall"] is True
            assert observed == {
                "html": entry_html,
                "name": "Project install",
                "version_code": 11,
                "safe": "pad",
                "serial": "USB-1",
                "allow_downgrade": False,
            }

            submitted = client.post(
                "/api/jobs",
                headers=headers,
                data={
                    "entry": "index.html",
                    "name": "Project install",
                    "options": json.dumps({"safe": "pad"}),
                    "devicePlanId": planned["planId"],
                    "deviceConfirm": "true",
                },
                files=project_uploads,
            )
            assert submitted.status_code == 202, submitted.text
            finished = _wait_done(client, submitted.json()["id"])
            assert finished["status"] == "done"
            job = manager.get(submitted.json()["id"])
            assert job is not None and job.device_plan is not None
            assert job.device_plan["confirmed"] is True
            assert job.device_plan["runAfterInstall"] is True
            assert job.options["version_code"] == 11
            captured = json.loads((tmp_path / "jobs" / submitted.json()["id"] / "out" / "captured.json").read_text())
            assert captured["input_is_dir"] is expected_directory_input
            assert captured["entry"] == "index.html"
    finally:
        manager.close()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("serial", ""),
        ("name", "upload"),
        ("options", "not-json"),
        ("versionCode", "0"),
        ("allowDowngrade", "yes"),
        ("runAfterInstall", "1"),
    ],
)
def test_multipart_device_plan_rejects_invalid_fields(
    field: str, value: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        server_module.adb_module,
        "plan_build",
        lambda *_args, **_kwargs: pytest.fail("invalid device-plan fields must be rejected before planning"),
    )
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web", job_manager=manager)
    data = {
        "entry": "index.html",
        "serial": "USB-1",
        "name": "Project install",
        "options": json.dumps({"safe": "pad"}),
        "versionCode": "11",
        "allowDowngrade": "false",
        "runAfterInstall": "false",
    }
    project_uploads = [("project_file", ("index.html", b"<html></html>", "text/html"))]
    if field == "name":
        data.pop("name")
        project_uploads.append(("name", ("app-name.txt", b"not a text field", "text/plain")))
    else:
        data[field] = value

    try:
        with TestClient(app, base_url=BASE) as client:
            client.get("/?t=" + TOKEN, headers=_headers(), follow_redirects=False)
            response = client.post("/api/device/plan", headers=_headers(), data=data, files=project_uploads)
        assert response.status_code == 422, response.text
    finally:
        manager.close()


def test_device_plan_adb_work_does_not_block_adb_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Event()
    release = threading.Event()
    plan_result = {
        "serial": "USB-1",
        "model": "Pixel_8",
        "package": "app.c2a.webtest123",
        "deviceVersionCode": 10,
        "localNextVersionCode": 8,
        "versionCode": 11,
        "versionCodeSource": "max(local next versionCode, device versionCode + 1)",
        "requiresDowngrade": False,
        "allowDowngrade": False,
        "packageSalt": None,
        "createdAt": time.time(),
    }

    def blocked_plan(*_args, **_kwargs):
        started.set()
        assert release.wait(3)
        return dict(plan_result)

    monkeypatch.setattr("c2a.web.server.adb_module.plan_build", blocked_plan)
    monkeypatch.setattr(
        "c2a.web.server.adb_module.status",
        lambda: {"available": True, "devices": []},
    )
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        headers = _headers()
        plan_response: list = []
        status_response: list = []

        def request_plan() -> None:
            plan_response.append(
                client.post(
                    "/api/device/plan",
                    headers=headers,
                    json={"html": "<html></html>", "serial": "USB-1", "options": {}},
                )
            )

        def request_status() -> None:
            status_response.append(client.get("/api/adb/status", headers=headers))

        plan_thread = threading.Thread(target=request_plan)
        status_thread = threading.Thread(target=request_status)
        plan_thread.start()
        try:
            assert started.wait(3)
            status_thread.start()
            status_thread.join(1)
            assert not status_thread.is_alive(), "ADB status was blocked by the device plan ADB call"
            assert status_response[0].status_code == 200
            assert status_response[0].json()["adb"] == {"available": True, "devices": []}
        finally:
            release.set()
            plan_thread.join(3)
            status_thread.join(3)

        assert not plan_thread.is_alive()
        assert plan_response[0].status_code == 200


def test_root_sets_httponly_cookie_and_token_query_does_not_auth_api(tmp_path: Path) -> None:
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        response = client.get("/?t=" + TOKEN, follow_redirects=False)
        assert response.status_code == 303
        cookie = response.cookies.get(SESSION_COOKIE)
        assert cookie
        set_cookie = response.headers["set-cookie"].lower()
        assert "httponly" in set_cookie
        assert "samesite=lax" in set_cookie
        assert "location" in response.headers
        assert "t=" not in response.headers["location"]

        authenticated = client.get(
            "/api/health",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
        )
        assert authenticated.status_code == 200
        assert client.cookies.get(SESSION_COOKIE) == cookie
        client.cookies.clear()
        query_only = client.get("/api/health?t=" + TOKEN, headers=_headers())
        assert query_only.status_code == 401
        assert query_only.json()["error"] == "E0008"


def test_token_redirect_preserves_only_supported_language_values(tmp_path: Path) -> None:
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        for language in ("en", "ko"):
            response = client.get(
                f"/?t={TOKEN}&lang={language}",
                follow_redirects=False,
            )
            assert response.status_code == 303
            assert response.headers["location"] == f"/?lang={language}"

        unsupported = client.get(f"/?t={TOKEN}&lang=fr", follow_redirects=False)
        assert unsupported.status_code == 303
        assert unsupported.headers["location"] == "/"


def test_ui_and_preview_csp_allow_only_actual_ui_origin(tmp_path: Path) -> None:
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        ui = client.get("/", headers={"Host": "127.0.0.1:9000"})
        assert "frame-src http://127.0.0.1:8788" in ui.headers["content-security-policy"]
        assert "connect-src 'self' http://127.0.0.1:8788" in ui.headers["content-security-policy"]
        html = ui.text
        assert 'sandbox="allow-scripts allow-forms allow-popups"' in html
        assert "allow-same-origin" not in html
        assert 'id="projectFolder" class="file-input visually-hidden"' in html
        assert "webkitdirectory directory multiple" in html
        assert 'id="projectZip" class="file-input visually-hidden"' in html
        assert 'accept=".zip,application/zip"' in html
        assert 'id="entrySelect"' in html and "Choose an HTML entry file before building." in html
        assert "form.append('project_file'" in html and "form.append('project_zip'" in html
        assert "payload.selectedEntry??payload.suggestedEntry??null" in html
        assert '"Project folder":"프로젝트 폴더"' in html
        assert '"HTML entry file":"HTML 시작 파일"' in html
        assert 'id="previewPreset"' in html and 'id="previewRotate"' in html
        for option in (
            'value="small" data-i18n-source="Small · basic · 360×800">Small · basic · 360×800',
            'value="samsung" data-i18n-source="Galaxy S+ · Ultra · A · 384×832">Galaxy S+ · Ultra · A · 384×832',
            'value="standard" data-i18n-source="Standard (default) · 390×844" selected>Standard (default) · 390×844',
            'value="large" data-i18n-source="Large (Pixel-based) · 412×915">Large (Pixel-based) · 412×915',
            'value="foldable" data-i18n-source="Foldable unfolded · 708×823">Foldable unfolded · 708×823',
            'value="tablet-standard" data-i18n-source="10-inch tablet · standard · 800×1280">10-inch tablet · standard · 800×1280',
            'value="tablet-s4" data-i18n-source="Galaxy Tab S4 · 712×1138">Galaxy Tab S4 · 712×1138',
            'value="tablet-s9" data-i18n-source="Galaxy Tab S9 · 640×1024">Galaxy Tab S9 · 640×1024',
        ):
            assert option in html
        assert "const PREVIEW_PRESETS={small:{width:360,height:800}" in html
        assert "'tablet-standard':{width:800,height:1280,device:'tablet'}" in html
        assert "'tablet-s4':{width:712,height:1138,device:'tablet'}" in html
        assert "'tablet-s9':{width:640,height:1024,device:'tablet'}" in html
        assert 'phone[data-device="tablet"]' in html and '.phone[data-device="tablet"] .phone-top{display:none}' in html
        assert 'width:calc(var(--preview-width,390px) + 12px)' in html
        assert "const availW=Math.max(1,phoneWrap.clientWidth),availH=Math.max(1,window.innerHeight-170),scale=Math.min(1,availW/phone.offsetWidth,availH/phone.offsetHeight)" in html
        assert "phone.dataset.device=preset.device||'phone'" in html
        assert "previewLandscape?{width:preset.height,height:preset.width}:preset" in html
        assert "width:var(--preview-width,390px)" in html
        assert "height:var(--preview-height,844px)" in html
        assert "previewFrame.style.width=" in html and "previewFrame.style.height=" in html
        assert "phoneWrap.style.height=" in html and "transform:scale(var(--phone-scale,1))" in html
        assert 'id="previewEmpty"' in html and 'id="previewNote"' in html
        assert "iframe CSS viewport" in html and "390×844 Portrait frame" in html
        assert "preview-live" in html and "schedulePreview(180)" in html and "await file.text()" in html
        assert "url.port=String(previewPort);url.pathname='/preview-live'" in html
        assert "function langUrl(input,lang=currentLang){const u=new URL(input,location.href);u.searchParams.set('lang',lang);return (u.origin!==location.origin?u.origin:'')+u.pathname+u.search+u.hash}" in html
        assert "await fetch(previewSubmitUrl(),{method:'POST',headers:{'Content-Type':'text/plain;charset=UTF-8'}" in html
        assert "await langFetch(previewSubmitUrl()" not in html
        assert "fileInput.addEventListener('change',()=>{const file=fileInput.files[0]||null;setFileChip($('fileName'),file);selectTab('file',false);schedulePreview(0);scheduleInspection(0)})" in html
        assert "htmlText.addEventListener('input',()=>{schedulePreview(180);scheduleInspection(180)})" in html
        assert "langFetch('/api/inspect'" in html
        assert 'id="inspectCard"' in html and 'id="inspectInfoDetails"' in html
        assert "inspect-warning[data-severity=\"error\"]" in html
        assert "inspect-warning[data-severity=\"warn\"]" in html
        assert "inspect-warning[data-severity=\"info\"]" in html
        assert "infoDetails.hidden=informational.length===0" in html
        assert 'id="mediaAutoplaySuggestion"' in html
        assert "panel.hidden=!(status||warnings.length||mediaAutoplayDetected||virtualDpadSuggested)" in html
        assert 'id="htmlBrowseButton"' in html and 'id="iconBrowseButton"' in html
        assert 'id="projectFolderBrowseButton"' in html and 'id="projectZipBrowseButton"' in html
        assert '"Choose project folder":"프로젝트 폴더 선택"' in html
        assert '"Choose project ZIP":"프로젝트 ZIP 선택"' in html
        assert '<button class="file-button" id="projectFolderBrowseButton"' in html
        assert '<button class="file-button" id="projectZipBrowseButton"' in html
        assert 'data-i18n-source="Choose project folder"' in html
        assert 'data-i18n-source="Choose project ZIP"' in html
        assert i18n_module.translate("Choose project folder", "en") == "Choose project folder"
        assert i18n_module.translate("Choose project folder", "ko") == "프로젝트 폴더 선택"
        assert i18n_module.translate("Choose project ZIP", "en") == "Choose project ZIP"
        assert i18n_module.translate("Choose project ZIP", "ko") == "프로젝트 ZIP 선택"
        assert "$('projectFolderBrowseButton').addEventListener('click',()=>projectFolderInput.click())" in html
        assert "$('projectZipBrowseButton').addEventListener('click',()=>projectZipInput.click())" in html
        assert "apk.versionCode" in html and "apk.versionName" in html
        assert "for(const warning of report.warnings||[])" in html
        assert "Browse…" not in html and "No file selected." not in html
        assert 'id="glyph"' in html
        assert "grid-template-columns:minmax(0,1fr)" in html
        assert ".layout>*{min-width:0}" in html
        assert "new ResizeObserver(fitPhonePreview)" in html
        assert "calc((100vw - 58px)/390)" not in html
        assert "new TextEncoder().encode($('htmlText').value).byteLength" in html
        assert html.index("if(htmlSize>MAX_HTML_BYTES)") < html.index("langFetch('/api/jobs'")
        assert MAX_HTML_BYTES == 30 * 1024 * 1024
        assert MAX_REQUEST_BYTES == 100 * 1024 * 1024 + 8 * 1024 * 1024 + 2 * 1024 * 1024
        assert "up to 30 MB" in html and "Reduce the HTML input to 30 MB or less." in html

    ui_origin = ui_origin_from_host("127.0.0.1", 9000)
    assert ui_origin == "http://127.0.0.1:9000"
    csp = preview_csp(ui_origin)
    assert "frame-ancestors http://127.0.0.1:9000;" in csp
    assert "http://localhost:9000" not in csp
    assert "http://[::1]:9000" not in csp
    assert "frame-ancestors 'none'" not in csp
    assert "connect-src https:" in csp
    assert "base-uri 'none'" in csp
    assert ui_origin_from_host("::1", 9000) == "http://[::1]:9000"
    ipv6_loopback_csp = preview_csp("http://[::1]:9000")
    assert "frame-ancestors 'none'" in ipv6_loopback_csp
    assert "http://[::1]:9000" not in ipv6_loopback_csp
    assert "frame-ancestors 'none'" in preview_csp("http://127.0.0.1:9000/path")


def test_inspection_warning_strong_labels_refresh_on_language_change() -> None:
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")

    assert "label.dataset.warningSeverity=severity" in html
    assert "label.dataset.warningConfidence=confidence" in html
    assert "label.dataset.warningCode=warning.code||'WARN'" in html
    assert "document.querySelectorAll('strong[data-warning-severity]')" in html
    assert "localize(template).replace('{confidence}',localize(confidence))" in html
    assert '"medium":"중간"' in html
    assert '"medium":"보통"' not in html


def test_live_preview_post_uses_only_simple_content_type_header() -> None:
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    request = html[html.index("await fetch(previewSubmitUrl()") :]
    headers = re.search(r"headers:\{([^}]*)\}", request)

    assert headers is not None
    assert headers.group(1) == "'Content-Type':'text/plain;charset=UTF-8'"


def test_public_root_has_no_token_and_install_guide_data_is_authenticated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata = {
        "package": "app.c2a.template",
        "permissions": [{"name": "android.permission.INTERNET", "maxSdkVersion": None}],
        "allowBackup": True,
    }
    monkeypatch.setattr("c2a.web.server.template_apk_metadata", lambda: metadata)
    monkeypatch.setattr("c2a.web.server.lan_ips", lambda: {"192.168.1.12"})
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "installGuideCard" in root.text
        assert '<html lang="en">' in root.text
        assert 'id="langEn"' in root.text and 'id="langKo"' in root.text
        assert "1. Features used by the app" in root.text
        assert "2. Download and install" in root.text
        assert "3. Play Protect warnings" in root.text
        assert "Technical details" in root.text
        assert "This app connects to the internet to display web pages." in root.text
        assert "Install from a computer (for developers)" in root.text
        assert root.text.count('<details class="technical-details"><summary>Technical details</summary>') == 2
        assert "Build an APK, then click Send to phone to create a temporary 10-minute download-only share." in root.text
        assert 'id="shareNotice"' in root.text
        assert root.text.index('id="shareNotice"') < root.text.index('id="sharePanel"')
        assert "c2a serve --host 0.0.0.0" not in root.text
        assert "/guide/images/install-source-setting.svg" in root.text
        assert "/guide/images/install-confirmation-play-protect.svg" in root.text
        assert "illustrative diagram created for documentation" in root.text
        assert "TechBone 원문" not in root.text
        assert "Samsung 공식 경로" not in root.text
        assert "READ_EXTERNAL_STORAGE" in root.text
        assert "permissionCaveat" in root.text
        assert "adb install -r &lt;file&gt;" in root.text
        assert "url.searchParams.set('attempt'" in root.text
        assert TOKEN not in root.text
        visible = _VisibleTextParser()
        visible.feed(root.text)
        visible_text = " ".join(visible.visible)
        assert "APK installation guide" in visible_text
        assert "Get the APK on a phone" in visible_text
        for technical_term in (
            "aapt2 dump badging",
            "maxSdkVersion",
            "SAF",
            "MediaStore",
            "allowBackup=true",
            "DownloadManager",
        ):
            assert technical_term not in visible_text

        unauthenticated = client.get("/api/guide", headers=_headers())
        assert unauthenticated.status_code == 401
        assert unauthenticated.json()["error"] == "E0008"

        redeemed = client.get("/?t=" + TOKEN, follow_redirects=False)
        assert redeemed.status_code == 303
        assert "t=" not in redeemed.headers["location"]
        guide = client.get("/api/guide", headers=_headers())
        assert guide.status_code == 200
        data = guide.json()
        assert data["apk"] == metadata
        assert data["permissionsSource"] == "aapt2 dump badging"
        assert data["connection"] == {
            "bindHost": "127.0.0.1",
            "port": 9000,
            "previewPort": 8788,
            "lanEnabled": False,
            "addresses": [],
            "urls": [],
        }
        assert "token" not in data["connection"]
        assert TOKEN not in guide.text

        source_guide = client.get("/guide/images/install-source-setting.svg")
        assert source_guide.status_code == 200
        assert source_guide.headers["content-type"].startswith("image/svg+xml")
        assert "Chrome" in source_guide.text
        protect_guide = client.get("/guide/images/install-confirmation-play-protect.svg")
        assert protect_guide.status_code == 200
        assert protect_guide.headers["content-type"].startswith("image/svg+xml")
        assert "Play Protect" in protect_guide.text
        blocked_path = client.get("/guide/images/../../server.py")
        assert blocked_path.status_code == 404


def test_public_route_factory_uses_server_facade_helpers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guide_file = tmp_path / "custom-guide.svg"
    guide_file.write_text("<svg>patched guide</svg>", encoding="utf-8")
    calls: list[str] = []

    def patched_image_path(filename: str) -> Path | None:
        calls.append(filename)
        return guide_file if filename == "custom.svg" else None

    monkeypatch.setattr(server_module, "guide_image_path", patched_image_path)
    monkeypatch.setattr(server_module, "read_ui_scale_setting", lambda: 75)
    monkeypatch.setattr(
        server_module,
        "template_apk_metadata",
        lambda: {"package": "patched.template", "permissions": [], "allowBackup": False},
    )
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path)
    with TestClient(app, base_url=BASE) as client:
        image = client.get("/guide/images/custom.svg")
        assert image.status_code == 200
        assert image.text == "<svg>patched guide</svg>"
        assert calls == ["custom.svg"]

        scale = client.get("/api/ui-scale", headers=_headers(Authorization=f"Bearer {TOKEN}"))
        assert scale.status_code == 200
        assert scale.json() == {"scale": 75}

        guide = client.get("/api/guide", headers=_headers(Authorization=f"Bearer {TOKEN}"))
        assert guide.status_code == 200
        assert guide.json()["apk"]["package"] == "patched.template"


def test_preview_server_returns_html_as_static_text_with_dynamic_csp(tmp_path: Path) -> None:
    job_id = "a" * 32
    preview = tmp_path / job_id / "preview"
    preview.mkdir(parents=True)
    payload = b"<html><script>parent.document.title</script></html>"
    (preview / "index.html").write_bytes(payload)
    server = PreviewServer(
        "127.0.0.1", 0, tmp_path, "http://127.0.0.1:9000",
        allowed_hosts={"127.0.0.1:9000", "localhost:9000", "[::1]:9000", "192.168.1.12:9000"},
        session_id=PREVIEW_SESSION,
    )
    server.start()
    try:
        port = server.httpd.server_address[1]
        url = f"http://127.0.0.1:{port}/preview/{job_id}/"
        with urlopen(Request(url, headers={"Cookie": f"c2a_sess={PREVIEW_SESSION}"})) as response:
            assert response.read() == payload
            csp = response.headers["Content-Security-Policy"]
            assert "frame-ancestors http://127.0.0.1:9000" in csp
            assert "http://localhost:9000" in csp
            assert "http://[::1]:9000" not in csp
            assert "http://192.168.1.12:9000" in csp
            assert response.headers["Content-Type"].startswith("text/html")

        for headers in ({}, {"Cookie": "c2a_sess=other-session"},
                        {"Cookie": f"c2a_sess={PREVIEW_SESSION}", "Host": f"evil.example:{port}"}):
            with pytest.raises(HTTPError) as denied:
                urlopen(Request(url, headers=headers))
            assert denied.value.code == 403
    finally:
        server.close()


def test_preview_rejects_negative_chunk_size_and_malformed_host_port(tmp_path: Path) -> None:
    server = PreviewServer(
        "127.0.0.1", 0, tmp_path, "http://127.0.0.1:9000",
        allowed_hosts={"127.0.0.1:9000"}, session_id=PREVIEW_SESSION,
    )
    server.start()
    try:
        port = server.httpd.server_address[1]
        with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
            connection.sendall(
                b"POST /preview-live HTTP/1.1\r\n"
                + f"Host: 127.0.0.1:{port}\r\n".encode()
                + b"Origin: http://127.0.0.1:9000\r\n"
                + f"Cookie: c2a_sess={PREVIEW_SESSION}\r\n".encode()
                + b"Content-Type: text/plain\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n-1\r\n"
            )
            response = connection.recv(4096)
        assert b"400" in response.split(b"\r\n", 1)[0]
        assert _canonical_host("127.0.0.1:" + "9" * 5000) is None
        assert _canonical_host("[::1]:999999999999") is None
    finally:
        server.close()


def test_preview_server_accepts_live_html_only_from_ui_origin(tmp_path: Path) -> None:
    ui_origin = "http://127.0.0.1:9000"
    server = PreviewServer(
        "127.0.0.1", 0, tmp_path, ui_origin,
        allowed_hosts={"127.0.0.1:9000"}, session_id=PREVIEW_SESSION,
    )
    server.start()
    try:
        port = server.httpd.server_address[1]
        url = f"http://127.0.0.1:{port}/preview-live"
        payload = b"<html><body><main>Live preview</main></body></html>"
        request = Request(
            url,
            data=payload,
            headers={
                "Origin": ui_origin,
                "Content-Type": "text/plain;charset=UTF-8",
                "Cookie": f"c2a_sess={PREVIEW_SESSION}",
            },
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)
            assert response.status == 201
            assert response.headers["Access-Control-Allow-Origin"] == ui_origin
            assert response.headers["Vary"] == "Origin"
        preview_id = result["id"]
        assert len(preview_id) == 32
        preview_file = tmp_path / preview_id / "preview" / "index.html"
        preview_html = preview_file.read_bytes()
        assert b"Live preview" in preview_html
        assert b'body.style.setProperty("zoom"' in preview_html

        iframe_url = f"http://127.0.0.1:{port}/preview/{preview_id}/?lang=ko"
        with urlopen(Request(iframe_url, headers={"Cookie": f"c2a_sess={PREVIEW_SESSION}"})) as iframe_response:
            assert iframe_response.status == 200
            assert iframe_response.headers["Content-Type"].startswith("text/html")
            assert b"Live preview" in iframe_response.read()

        forged = Request(
            url,
            data=payload,
            headers={
                "Origin": "http://evil.example",
                "Content-Type": "text/plain",
                "Cookie": f"c2a_sess={PREVIEW_SESSION}",
            },
            method="POST",
        )
        with pytest.raises(HTTPError) as denied:
            urlopen(forged)
        assert denied.value.code == 403

        for cookie in (None, "c2a_sess=other-session"):
            headers = {"Origin": ui_origin, "Content-Type": "text/plain"}
            if cookie is not None:
                headers["Cookie"] = cookie
            missing_or_wrong_session = Request(url, data=payload, headers=headers, method="POST")
            with pytest.raises(HTTPError) as denied_session:
                urlopen(missing_or_wrong_session)
            assert denied_session.value.code == 403
    finally:
        server.close()


def test_preview_live_html_obeys_total_stored_byte_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import c2a.web.preview as preview_module

    monkeypatch.setattr(preview_module, "_MAX_STORED_BYTES", 5)
    monkeypatch.setattr("c2a.web.jobs._with_preview_fit", lambda html: html)
    server = PreviewServer(
        "127.0.0.1", 0, tmp_path, "http://127.0.0.1:9000",
        allowed_hosts={"127.0.0.1:9000"}, session_id=PREVIEW_SESSION,
    )
    server.start()
    try:
        port = server.httpd.server_address[1]
        url = f"http://127.0.0.1:{port}/preview-live"
        headers = {
            "Origin": "http://127.0.0.1:9000",
            "Content-Type": "text/plain",
            "Cookie": f"c2a_sess={PREVIEW_SESSION}",
        }
        with urlopen(Request(url, data=b"abc", headers=headers, method="POST")) as response:
            assert response.status == 201
        with pytest.raises(HTTPError) as limited:
            urlopen(Request(url, data=b"def", headers=headers, method="POST"))
        assert limited.value.code == 413
        assert sum(path.stat().st_size for path in tmp_path.glob("*/preview/index.html")) == 3
    finally:
        server.close()


def test_json_and_multipart_jobs_stream_events_report_and_apk(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=2, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        json_job = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": "<html><body>one</body></html>", "name": "JSON test", "options": {"orientation": "portrait"}},
        )
        assert json_job.status_code == 202
        job_id = json_job.json()["id"]
        deadline = time.monotonic() + 5
        running = client.get(f"/api/jobs/{job_id}", headers=_headers()).json()
        while time.monotonic() < deadline and running["progress"] < 10:
            time.sleep(0.01)
            running = client.get(f"/api/jobs/{job_id}", headers=_headers()).json()
        assert running["status"] == "running"
        assert running["progress"] == 10
        done = _wait_done(client, job_id)
        assert done["status"] == "done"
        captured = json.loads((tmp_path / "jobs" / job_id / "out" / "captured.json").read_text())
        assert captured["engine"] == "c"
        assert captured["name"] == "JSON test"
        assert captured["offline_bundle"] is False
        preview_html = (tmp_path / "jobs" / job_id / "preview" / "index.html").read_bytes()
        assert b"body.style.setProperty(\"zoom\"" in preview_html
        events = client.get(f"/api/jobs/{job_id}/events", headers=_headers())
        assert events.status_code == 200
        assert "event: step" in events.text and "event: done" in events.text
        report = client.get(f"/api/jobs/{job_id}/report", headers=_headers())
        assert report.status_code == 200
        assert report.json()["warnings"][0]["code"] == "CLEARTEXT_CDN"
        assert report.json()["apk"]["versionCode"] == 1
        assert report.json()["apk"]["versionName"] == "1.0"
        assert report.json()["offline"]["enabled"] is False
        apk = client.get(f"/api/jobs/{job_id}/apk", headers=_headers())
        assert apk.status_code == 200
        assert apk.headers["content-type"] == "application/vnd.android.package-archive"
        assert "attachment" in apk.headers["content-disposition"].lower()
        assert apk.content == b"signed-apk"
        retry = client.get(
            f"/api/jobs/{job_id}/apk?attempt=retry-1",
            headers=_headers(Range="bytes=0-2"),
        )
        assert retry.status_code == 200
        assert retry.headers["accept-ranges"] == "none"
        assert retry.content == b"signed-apk"

        multipart_job = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            files={"icon": ("icon.png", b"png", "image/png")},
            data={"html": "<html>two</html>", "name": "Multipart test", "options": '{"jsx":"off"}'},
        )
        assert multipart_job.status_code == 202
        multipart_id = multipart_job.json()["id"]
        assert _wait_done(client, multipart_id)["status"] == "done"
        captured_multipart = json.loads((tmp_path / "jobs" / multipart_id / "out" / "captured.json").read_text())
        assert captured_multipart["name"] == "Multipart test"
        assert captured_multipart["emoji"] is None
        assert captured_multipart["glyph"] is None
        assert captured_multipart["offline_bundle"] is False
        assert Path(captured_multipart["icon"]).read_bytes() == b"png"

        offline_job = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={
                "html": '<script src="https://cdnjs.cloudflare.com/app.js"></script>',
                "name": "Opt-in offline test",
                "options": {"offline_bundle": True, "font_failure_policy": "warn-fallback"},
            },
        )
        assert offline_job.status_code == 202
        opt_in_id = offline_job.json()["id"]
        assert _wait_done(client, opt_in_id)["report"]["offline"]["enabled"] is True
        opt_in_report = client.get(f"/api/jobs/{opt_in_id}/report", headers=_headers())
        assert opt_in_report.json()["offline"]["enabled"] is True
        captured_offline = json.loads((tmp_path / "jobs" / opt_in_id / "out" / "captured.json").read_text())
        assert captured_offline["font_failure_policy"] == "warn-fallback"


def test_offline_bundle_failure_is_exposed_in_job_snapshot_without_apk(
    tmp_path: Path,
) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_offline_failure_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        response = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={
                "html": '<script src="https://cdnjs.cloudflare.com/app.js"></script>',
                "name": "Offline failure",
                "options": {"offline_bundle": True},
            },
        )
        assert response.status_code == 202
        job_id = response.json()["id"]
        snapshot = _wait_done(client, job_id)
        assert snapshot["status"] == "error"
        assert snapshot["report"]["offline"]["unresolved"][0]["reason"] == "mock HTTP error"
        assert not list((tmp_path / "jobs" / job_id / "out").glob("*.apk"))
        events = client.get(f"/api/jobs/{job_id}/events", headers=_headers())
        assert '"offlineReport"' in events.text
        assert "mock HTTP error" in events.text


def test_font_failure_policy_payload_is_validated() -> None:
    assert server_module._options_from_payload({"font_failure_policy": "warn-fallback"}) == {"font_failure_policy": "warn-fallback"}
    with pytest.raises(C2AError, match="font_failure_policy"):
        server_module._options_from_payload({"font_failure_policy": "ignore"})
    with pytest.raises(C2AError, match="font_failure_policy"):
        server_module._options_from_payload({"font_failure_policy": 1})


def test_desktop_window_options_are_not_accepted_as_apk_build_options() -> None:
    for key in ("transparent", "always_on_top", "frameless"):
        with pytest.raises(C2AError, match="Unsupported options"):
            server_module._options_from_payload({key: True})


def test_offline_bundle_ui_controls_are_unchecked_and_explain_cdn_access() -> None:
    html = (ROOT / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    for identifier in ("offlineBundle", "desktopOfflineBundle"):
        match = re.search(rf'<input id="{identifier}"[^>]*>', html)
        assert match is not None
        assert "checked" not in match.group(0)
    assert "c2a connects to allowlisted CDNs" in html
    assert "Tailwind Play CDN is for development only" in html
    assert "external images and media are not bundled and may not work offline" in html
    assert "offline_bundle:$('offlineBundle').checked" in html
    assert "form.append('offline_bundle',String($('desktopOfflineBundle').checked))" in html
    assert "font_failure_policy:$('fontFailurePolicy').value" in html
    assert "form.append('font_failure_policy',$('desktopFontFailurePolicy').value)" in html
    assert "Google Fonts failure policy" in html
    assert "OFL, Apache 2.0, and Ubuntu Font Licence" in html
    assert "function renderOfflineWarnings" in html


def test_api_glyph_mapping_and_cli_icon_source_exclusivity(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=2, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        headers = {"Origin": BASE, "Sec-Fetch-Site": "same-origin"}
        glyph_job = client.post(
            "/api/jobs",
            headers=headers,
            json={"html": "<html>glyph</html>", "name": "Glyph test", "options": {"glyph": "A"}},
        )
        assert glyph_job.status_code == 202
        assert _wait_done(client, glyph_job.json()["id"])["status"] == "done"
        captured = json.loads(
            (tmp_path / "jobs" / glyph_job.json()["id"] / "out" / "captured.json").read_text()
        )
        assert captured["glyph"] == "A"
        assert captured["emoji"] is None
        assert captured["icon"] is None

        both_text_sources = client.post(
            "/api/jobs",
            headers=headers,
            json={
                "html": "<html>invalid</html>",
                "name": "Conflicting text icons",
                "options": {"emoji": "🎨", "glyph": "A"},
            },
        )
        assert both_text_sources.status_code == 422
        assert both_text_sources.json()["error"] == "E0104"

        uploaded_icon_and_emoji = client.post(
            "/api/jobs",
            headers=headers,
            files={
                "file": ("input.html", b"<html>invalid</html>", "text/html"),
                "icon": ("icon.png", b"png", "image/png"),
            },
            data={"options": '{"emoji":"🎨"}'},
        )
        assert uploaded_icon_and_emoji.status_code == 422
        assert uploaded_icon_and_emoji.json()["error"] == "E0104"


def test_html_upload_limit_accepts_30mb_paste_and_rejects_over_limit(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        prefix, suffix = "<html><body>", "</body></html>"
        html = prefix + "x" * (MAX_HTML_BYTES - len(prefix) - len(suffix)) + suffix
        accepted = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": html, "name": "pasted at limit"},
        )
        assert accepted.status_code == 202
        assert _wait_done(client, accepted.json()["id"])["status"] == "done"

        uploaded = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            files={"file": ("at-limit.html", html.encode("utf-8"), "text/html")},
            data={"name": "uploaded at limit"},
        )
        assert uploaded.status_code == 202
        assert _wait_done(client, uploaded.json()["id"])["status"] == "done"

        response = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            json={"html": "x" * (MAX_HTML_BYTES + 1), "name": "large"},
        )
        assert response.status_code == 413
        assert response.json()["error"] == "E0703"

        oversized_upload = client.post(
            "/api/jobs",
            headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"},
            files={"file": ("over-limit.html", b"x" * (MAX_HTML_BYTES + 1), "text/html")},
            data={"name": "large upload"},
        )
        assert oversized_upload.status_code == 413
        assert oversized_upload.json()["error"] == "E0703"


def test_chunked_jobs_body_over_limit_is_rejected_during_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("c2a.web.server.MAX_REQUEST_BYTES", 64)
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        response = client.post(
            "/api/jobs",
            headers={
                "Origin": BASE,
                "Sec-Fetch-Site": "same-origin",
                "Content-Type": "application/json",
                "Transfer-Encoding": "chunked",
            },
            content=iter((b'{"html":"', b"x" * 128, b'","name":"large"}')),
        )

        assert response.status_code == 413
        assert response.json()["error"] == "E0703"


def test_chunked_json_and_multipart_html_limits_are_enforced_during_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("c2a.web.server.MAX_HTML_BYTES", 64)
    monkeypatch.setattr("c2a.web.server.MAX_REQUEST_BYTES", 256)
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        shared_headers = {"Origin": BASE, "Sec-Fetch-Site": "same-origin", "Transfer-Encoding": "chunked"}

        json_response = client.post(
            "/api/jobs",
            headers={**shared_headers, "Content-Type": "application/json"},
            content=iter((b'{"html":"', b"x" * 65, b'","name":"large"}')),
        )
        assert json_response.status_code == 413
        assert json_response.json()["error"] == "E0703"

        prefix = b'--b\r\nContent-Disposition: form-data; name="file"; filename="large.html"\r\n\r\n'
        suffix = b"\r\n--b--\r\n"
        multipart_response = client.post(
            "/api/jobs",
            headers={**shared_headers, "Content-Type": "multipart/form-data; boundary=b"},
            content=iter((prefix, b"x" * 32, b"x" * 33, suffix)),
        )
        assert multipart_response.status_code == 413
        assert multipart_response.json()["error"] == "E0703"

        paste_prefix = b'--b\r\nContent-Disposition: form-data; name="html"\r\n\r\n'
        paste_response = client.post(
            "/api/jobs",
            headers={**shared_headers, "Content-Type": "multipart/form-data; boundary=b"},
            content=iter((paste_prefix, b"x" * 65, suffix)),
        )
        assert paste_response.status_code == 413
        assert paste_response.json()["error"] == "E0703"


def test_server_ui_csp_helper_preserves_exact_output_and_ipv6_authority() -> None:
    assert server_module._ui_csp("127.0.0.1", 8788) == (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self' http://127.0.0.1:8788; "
        "frame-src http://127.0.0.1:8788; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    assert "connect-src 'self' http://[::1]:9001" in server_module._ui_csp("::1", 9001)
