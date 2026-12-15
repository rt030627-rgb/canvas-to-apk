from __future__ import annotations

import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from c2a import profiles
from c2a.web.server import create_app


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_profile_suggestion_is_not_selected_and_title_xss_is_inert(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    port = _free_port()
    token = "p2-playwright-test-token"
    injected_name = '<img src=x onerror="window.__p2_xss=1">'
    profiles.create_profile("app.c2a.abcdefghij", injected_name)
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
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
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill(
                    '<html><head><title>&lt;img src=x onerror="window.__p2_xss=1"&gt;</title></head></html>'
                )
                page.wait_for_function(
                    "document.querySelector('#profileSuggestions').textContent.includes('not selected')",
                    timeout=10000,
                )
                result = page.evaluate(
                    """() => ({
                        selected: document.querySelector('#profileSelect').value,
                        appName: document.querySelector('#appName').value,
                        suggestion: document.querySelector('#profileSuggestions').textContent,
                        injected: window.__p2_xss === 1,
                        injectedNodeCount: document.querySelectorAll('#profileSuggestions img').length
                    })"""
                )
                assert result["selected"] == ""
                assert result["appName"] == injected_name
                assert "not selected" in result["suggestion"]
                assert result["injected"] is False
                assert result["injectedNodeCount"] == 0
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
