from __future__ import annotations

import shutil
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from c2a.web import server as server_module
from c2a.web.preview import PreviewServer
from c2a.web.server import create_app

JOB_ID = "b" * 32
UI_TOKEN = "p3-playwright-ui-token"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_send_to_phone_address_selection_svg_qr_and_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_LANG", "en")
    port = _free_port()
    apk = tmp_path / "phone-test.apk"
    apk.write_bytes(b"browser-flow-apk")
    job = SimpleNamespace(
        status="done",
        apk_path=apk,
        report={"build": {"name": "P3 Browser App"}},
        name="P3 Browser App",
    )
    manager = SimpleNamespace(
        storage_root=tmp_path / "web",
        get=lambda job_id: job if job_id == JOB_ID else None,
        close=lambda: None,
    )
    monkeypatch.setattr(
        server_module,
        "lan_ips",
        lambda: {"192.168.1.12", "fd12:3456::12", "fe80::1", "127.0.0.1"},
    )
    monkeypatch.setattr(server_module, "preferred_lan_ip", lambda addresses: "fd12:3456::12")

    preview = PreviewServer(
        "127.0.0.1",
        0,
        tmp_path / "preview",
        f"http://127.0.0.1:{port}",
        allowed_hosts={f"127.0.0.1:{port}"},
        session_id="p3-preview-session",
    )
    preview.start()
    assert preview.httpd.server_address[0] == "127.0.0.1"
    app = create_app(
        host="127.0.0.1",
        port=port,
        preview_port=preview.httpd.server_address[1],
        token=UI_TOKEN,
        job_manager=manager,
        language_override="en",
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        preview.close()
        pytest.fail("c2a UI server did not start")

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                executable_path=browser_path,
                args=["--no-sandbox"],
            )
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/?t={UI_TOKEN}", wait_until="networkidle")
                page.evaluate(
                    """(jobId) => {
                        window.currentJobId = jobId;
                        reportCard({
                            build: {package: "app.c2a.p3browser1", versionCode: 1, versionName: "1.0"},
                            apk: {bytes: 17, permissions: [], permissionsSource: "aapt2 dump badging", allowBackup: true},
                            metadata: {}, warnings: [], offline: {hosts: []}, icon: {source: "default"}
                        });
                    }""",
                    JOB_ID,
                )
                start_button = page.locator("#shareStart")
                assert start_button.is_enabled()
                start_button.click()

                address_select = page.locator("#shareAddress")
                page.wait_for_function("document.querySelector('#shareAddress').options.length === 2")
                assert address_select.locator("option").all_text_contents() == ["192.168.1.12", "fd12:3456::12"]
                assert address_select.input_value() == "fd12:3456::12"
                page.select_option("#shareAddress", "192.168.1.12")
                page.wait_for_function(
                    """() => {
                        const image = document.querySelector('#shareQr');
                        return image && !image.hidden && image.complete && image.naturalWidth > 0
                            && image.src.startsWith('blob:')
                            && phoneShareUrl.includes('192.168.1.12');
                    }"""
                )
                rendered_qr = page.locator("#shareQr").evaluate(
                    "image => ({complete: image.complete, width: image.naturalWidth, height: image.naturalHeight})"
                )
                assert rendered_qr["complete"] is True
                assert rendered_qr["width"] > 0 and rendered_qr["height"] > 0
                assert page.locator("#shareAddress").input_value() == "192.168.1.12"
                assert page.locator("#shareStop").is_visible()
                assert page.locator("#shareSafety").is_visible()
                warning_text = page.locator("#shareSafety").inner_text()
                assert "plain HTTP" in warning_text
                assert "same Wi-Fi" in warning_text
                assert "private networks" in warning_text
                assert "AP/client isolation" in warning_text

                page.locator("#langKo").click()
                page.wait_for_timeout(250)
                korean_warning_text = page.locator("#shareSafety").inner_text()
                assert "평문 HTTP" in korean_warning_text
                assert "같은 Wi-Fi" in korean_warning_text
                assert "개인 네트워크" in korean_warning_text
                assert "게스트 Wi-Fi" in korean_warning_text
                page.locator("#langEn").click()
                page.wait_for_timeout(250)

                session = app.state.share_session
                assert session is not None
                secret_token = session.token
                full_url = page.evaluate("() => phoneShareUrl")
                progress_log = page.locator("#log").inner_text()
                assert secret_token not in progress_log
                assert full_url not in progress_log

                listener_port = session.port
                first_share_id = session.share_id
                page.reload(wait_until="networkidle")
                page.wait_for_function(
                    """() => !document.querySelector('#sharePanel').hidden
                        && !document.querySelector('#shareStop').hidden
                        && !document.querySelector('#shareQr').hidden
                        && document.querySelector('#shareQr').complete
                        && document.querySelector('#shareQr').naturalWidth > 0"""
                )
                assert page.evaluate("() => phoneShareId") == first_share_id
                assert page.locator("#shareQr").is_visible()
                page.locator("#shareStop").click()
                page.locator("#shareStop").wait_for(state="hidden")
                assert "Share stopped" in page.locator("#shareNotice").inner_text()
                assert app.state.share_session is None
                with pytest.raises(OSError):
                    socket.create_connection(("127.0.0.1", listener_port), timeout=0.2)

                page.evaluate(
                    """(jobId) => {
                        window.currentJobId = jobId;
                        reportCard({
                            build: {package: "app.c2a.p3browser1", versionCode: 1, versionName: "1.0"},
                            apk: {bytes: 17, permissions: [], permissionsSource: "aapt2 dump badging", allowBackup: true},
                            metadata: {}, warnings: [], offline: {hosts: []}, icon: {source: "default"}
                        });
                    }""",
                    JOB_ID,
                )
                orphan = page.evaluate(
                    """async (jobId) => {
                        const response = await langFetch(`/api/jobs/${jobId}/share`, {method: 'POST'});
                        return {status: response.status, payload: await response.json()};
                    }""",
                    JOB_ID,
                )
                assert orphan["status"] == 201
                with page.expect_response(
                    lambda response: response.url.split("?", 1)[0].endswith(f"/api/jobs/{JOB_ID}/share")
                    and response.request.method == "POST"
                ) as failed_start:
                    page.locator("#shareStart").click()
                assert failed_start.value.status == 409
                assert page.locator("#sharePanel").is_hidden()
                assert page.locator("#shareNotice").is_visible()
                assert "already active" in page.locator("#shareNotice").inner_text().lower()

                orphan_session = app.state.share_session
                assert orphan_session is not None
                orphan_port = orphan_session.port
                page.reload(wait_until="networkidle")
                page.wait_for_function(
                    """() => !document.querySelector('#sharePanel').hidden
                        && !document.querySelector('#shareStop').hidden
                        && !document.querySelector('#shareQr').hidden
                        && document.querySelector('#shareQr').complete
                        && document.querySelector('#shareQr').naturalWidth > 0"""
                )
                assert page.evaluate("() => phoneShareId") == orphan["payload"]["shareId"]
                page.locator("#shareStop").click()
                page.locator("#shareStop").wait_for(state="hidden")
                assert app.state.share_session is None
                with pytest.raises(OSError):
                    socket.create_connection(("127.0.0.1", orphan_port), timeout=0.2)
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        app.state.close_resources()
        preview.close()
