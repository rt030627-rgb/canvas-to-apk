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


def test_ui_scale_persists_and_header_never_overlaps_on_narrow_hidpi_viewport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    port = _free_port()
    token = "ui-scale-playwright-token"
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
                headless=True, executable_path=browser_path, args=["--no-sandbox"]
            )
            try:
                context = browser.new_context(
                    viewport={"width": 360, "height": 820}, device_scale_factor=1.5
                )
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{port}/?t={token}&desktop=1", wait_until="domcontentloaded")
                page.locator("#uiScale").wait_for()
                for _ in range(100):
                    if page.locator("#uiScale").input_value() == "100":
                        break
                    page.wait_for_timeout(50)
                assert page.locator("#uiScale option").evaluate_all("items => items.map(item => item.value)") == ["50", "75", "100"]

                initial_android_zoom = page.locator("#zoom").input_value()
                page.locator("#uiScale").select_option("50")
                assert "zoom: 50%" in (page.locator("html").get_attribute("style") or "")
                assert page.locator("#zoom").input_value() == initial_android_zoom
                assert page.locator("#previewFrame").evaluate("element => element.getBoundingClientRect().width") > 0

                for language in ("en", "ko"):
                    if language == "ko":
                        page.locator("#langKo").click()
                        assert page.locator(".header-scale label").inner_text() == "화면 배율"
                    else:
                        page.locator("#langEn").click()
                    assert page.locator("header").evaluate("element => element.scrollWidth <= element.clientWidth")
                    boxes = page.evaluate(
                        """() => ['.header-title','.header-subtitle','.header-right'].map(selector => {
                            const r=document.querySelector(selector).getBoundingClientRect();
                            return {left:r.left,right:r.right,top:r.top,bottom:r.bottom};
                        })"""
                    )
                    for left, right in ((0, 1), (0, 2), (1, 2)):
                        overlaps_x = boxes[left]["left"] < boxes[right]["right"] and boxes[right]["left"] < boxes[left]["right"]
                        overlaps_y = boxes[left]["top"] < boxes[right]["bottom"] and boxes[right]["top"] < boxes[left]["bottom"]
                        assert not (overlaps_x and overlaps_y)

                for _ in range(100):
                    if (tmp_path / "c2a-home" / "ui-scale").exists() and (tmp_path / "c2a-home" / "ui-scale").read_text(encoding="ascii") == "50\n":
                        break
                    page.wait_for_timeout(50)
                page.reload(wait_until="domcontentloaded")
                for _ in range(100):
                    if page.locator("#uiScale").input_value() == "50":
                        break
                    page.wait_for_timeout(50)
                assert "zoom: 50%" in (page.locator("html").get_attribute("style") or "")
                assert (tmp_path / "c2a-home" / "ui-scale").read_text(encoding="ascii") == "50\n"

                page.evaluate(
                    "path => window.dispatchEvent(new CustomEvent('c2a:download-result', {detail: {success: true, path}}))",
                    "C:/Downloads/c2a.zip",
                )
                assert "C:/Downloads/c2a.zip" in page.locator("#downloadToast").inner_text()
                page.evaluate(
                    "() => window.dispatchEvent(new CustomEvent('c2a:download-result', {detail: {success: false, path: null}}))"
                )
                assert "Download did not complete" in page.locator("#downloadToast").inner_text()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
