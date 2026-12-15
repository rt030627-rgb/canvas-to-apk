from __future__ import annotations

import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from c2a.web.server import create_app


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _serve(app, port: int):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            return server, thread
        time.sleep(0.05)
    server.should_exit = True
    thread.join(timeout=5)
    pytest.fail("c2a UI server did not start")


def test_p5_chromium_device_selection_version_warning_and_license_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr("c2a.web.server.toolchain_module.toolchain_status", lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None})
    monkeypatch.setattr(
        "c2a.web.server.adb_module.status",
        lambda: {
            "available": True,
            "path": "/opt/android/platform-tools/adb",
            "source": "system",
            "devices": [
                {"serial": "USB-ONE", "status": "device", "model": "Pixel_8"},
                {"serial": "USB-TWO", "status": "device", "model": "Galaxy_S24"},
                {"serial": "USB-LOCKED", "status": "unauthorized", "model": "Galaxy_A"},
            ],
        },
    )
    port = _free_port()
    token = "p5-playwright-ui-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator("#adbDeviceCard").wait_for(state="visible")
                assert page.locator("#adbDeviceSelect").input_value() == ""
                assert page.locator("#adbDeviceSelect option").count() == 4
                assert page.locator('#adbDeviceSelect option[value="USB-LOCKED"]').is_disabled()
                assert page.locator("#buildInstallButton").is_disabled()
                page.locator("#adbDeviceSelect").select_option("USB-TWO")
                assert not page.locator("#buildInstallButton").is_disabled()

                page.locator("#newAppButton").click()
                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill("<html><title>Version test</title></html>")
                page.locator("#advancedInstallOptions summary").click()
                page.locator("#versionCodeInput").fill("4")
                page.route(
                    "**/api/device/plan**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"warning":{"code":"VERSION_DOWNGRADE"},"plan":{"versionCode":4,"deviceVersionCode":8}}',
                    ),
                )
                with page.expect_response(lambda response: "/api/device/plan" in response.url):
                    page.locator("#buildInstallButton").click()
                page.locator("#adbStatusMessage").filter(has_text="VERSION_DOWNGRADE").wait_for()
                assert "VERSION_DOWNGRADE" in page.locator("#adbStatusMessage").inner_text()
                assert page.locator("#buildButton").is_enabled()

                consent_page = browser.new_page()
                consent_page.route(
                    "**/api/toolchain/status**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"toolchain":{"ready":false,"missing":["zipalign"]},"setup":null}',
                    ),
                )
                consent_page.route(
                    "**/api/adb/status**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"adb":{"available":false,"devices":[]},"setup":null}',
                    ),
                )
                submitted_consent: list[dict] = []

                def setup_route(route):
                    submitted_consent.append(route.request.post_data_json)
                    route.fulfill(status=202, content_type="application/json", body='{"id":"setup-1","status":"queued"}')

                consent_page.route("**/api/toolchain/setup**", setup_route)
                consent_page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                consent_page.locator("#toolchainSetupCard").wait_for(state="visible")
                setup_button = consent_page.locator("#toolchainSetupButton")
                assert setup_button.is_disabled()
                consent_page.locator("#toolchainLicenseConsent").check()
                assert not setup_button.is_disabled()
                with consent_page.expect_response(lambda response: "/api/toolchain/setup" in response.url):
                    setup_button.click()
                assert submitted_consent == [{"accept_licenses": True}]
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
