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


def test_p4_web_options_profile_restore_and_manual_autoplay_suggestion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    profile = profiles.create_profile(
        "app.c2a.p4uitestxx",
        "P4 UI test",
        {"keep_screen_on": True, "media_autoplay": True},
    )
    port = _free_port()
    token = "p4-playwright-test-token"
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
                page.locator("#profileSelect").select_option(profile["profile_id"])
                page.locator("#advancedOptions summary").click()
                assert page.locator("#keepScreenOn").is_checked()
                assert page.locator("#mediaAutoplay").is_checked()
                initial = page.evaluate("makeOptions()")
                assert initial["keep_screen_on"] is True
                assert initial["media_autoplay"] is True
                assert "keep_screen_on" not in initial["explicit_option_keys"]
                assert "media_autoplay" not in initial["explicit_option_keys"]

                page.locator("#keepScreenOn").uncheck()
                page.locator("#mediaAutoplay").uncheck()
                explicit_false = page.evaluate("makeOptions()")
                assert explicit_false["keep_screen_on"] is False
                assert explicit_false["media_autoplay"] is False
                assert {"keep_screen_on", "media_autoplay"}.issubset(
                    set(explicit_false["explicit_option_keys"])
                )

                page.locator("#pasteTab").click()
                with page.expect_response(lambda response: "/api/inspect" in response.url) as no_autoplay_info:
                    page.locator("#htmlText").fill("<html><body><audio controls></audio></body></html>")
                no_autoplay = no_autoplay_info.value.json()
                assert no_autoplay["mediaAutoplay"] is False
                page.wait_for_timeout(300)
                assert page.locator("#mediaAutoplaySuggestion").is_hidden()

                with page.expect_response(lambda response: "/api/inspect" in response.url) as autoplay_info:
                    page.locator("#htmlText").fill("<html><body><audio autoplay></audio></body></html>")
                autoplay = autoplay_info.value.json()
                assert autoplay["mediaAutoplay"] is True
                page.locator("#mediaAutoplaySuggestion").wait_for(state="visible")
                page.locator("#enableMediaAutoplay").click()
                accepted = page.evaluate("makeOptions()")
                assert accepted["media_autoplay"] is True
                assert "media_autoplay" in accepted["explicit_option_keys"]
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
