from __future__ import annotations

import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from c2a import profiles
from c2a.web.preview import PreviewServer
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
                page.get_by_text("not selected").wait_for(timeout=10000)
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


def test_tablet_preview_rotates_fits_narrow_viewports_and_does_not_change_build_options(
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
    preview_port = _free_port()
    while preview_port == port:
        preview_port = _free_port()
    token = "tablet-preview-test-token"
    storage_root = tmp_path / "web"
    app = create_app(
        host="127.0.0.1",
        port=port,
        preview_port=preview_port,
        token=token,
        storage_root=storage_root,
    )
    preview_server = PreviewServer(
        host="127.0.0.1",
        port=preview_port,
        storage_root=storage_root,
        ui_origin=f"http://127.0.0.1:{port}",
        allowed_hosts=app.state.allowed_hosts,
        session_id=app.state.session_id,
    )
    preview_server.start()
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
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                build_requests: list[str] = []
                page.on(
                    "request",
                    lambda request: build_requests.append(request.url)
                    if request.method == "POST" and "/api/jobs" in request.url
                    else None,
                )
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill("<!doctype html><html><body><h1>Tablet preview</h1></body></html>")
                preview_deadline = time.monotonic() + 10
                while time.monotonic() < preview_deadline:
                    preview_src = page.locator("#previewFrame").get_attribute("src")
                    if preview_src and "/preview/" in preview_src:
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail("live preview iframe did not load")
                page.frame_locator("#previewFrame").locator("body").wait_for(timeout=10000)
                build_options_before = page.evaluate("makeOptions()")

                def check_state(width: int, height: int) -> None:
                    state = page.evaluate(
                        """() => {
                            const phone=document.querySelector('.phone');
                            const wrap=document.querySelector('.phone-wrap');
                            const style=getComputedStyle(phone);
                            const matrix=style.transform.match(/^matrix[(]([^,]+)/);
                            return {
                                device:phone.dataset.device,
                                offsetWidth:phone.offsetWidth,
                                offsetHeight:phone.offsetHeight,
                                width:wrap.clientWidth,
                                wrapHeight:wrap.getBoundingClientRect().height,
                                frameHeight:phone.getBoundingClientRect().height,
                                scale:Number(style.getPropertyValue('--phone-scale')),
                                transformScale:matrix?Number(matrix[1]):1,
                                notchDisplay:getComputedStyle(phone.querySelector('.phone-top')).display,
                                cameraContent:getComputedStyle(phone,'::before').content,
                                orientation:document.querySelector('#orientation').value,
                                options:makeOptions()
                            };
                        }"""
                    )
                    frame_size = page.frame_locator("#previewFrame").locator("body").evaluate(
                        "body => ({width:window.innerWidth,height:window.innerHeight})"
                    )
                    assert frame_size == {"width": width, "height": height}
                    assert state["device"] == "tablet"
                    assert state["notchDisplay"] == "none"
                    assert state["cameraContent"] not in {"none", "normal", ""}
                    assert abs(state["wrapHeight"] - state["offsetHeight"] * state["scale"]) < 1
                    assert abs(state["frameHeight"] - state["wrapHeight"]) < 1
                    assert abs(state["transformScale"] - state["scale"]) < 0.002
                    expected_scale = min(
                        1,
                        state["width"] / state["offsetWidth"],
                        (page.evaluate("window.innerHeight") - 170) / state["offsetHeight"],
                    )
                    assert abs(state["scale"] - expected_scale) < 0.002
                    assert state["orientation"] == "auto"
                    assert state["options"] == build_options_before
                    note_gap = page.locator("#previewNote").evaluate(
                        "note => note.getBoundingClientRect().top-document.querySelector('.phone-wrap').getBoundingClientRect().bottom"
                    )
                    assert 8 <= note_gap <= 12

                cases = (
                    ("tablet-standard", 800, 1280),
                    ("tablet-s4", 712, 1138),
                    ("tablet-s9", 640, 1024),
                )
                for preset, width, height in cases:
                    page.locator("#previewPreset").select_option(preset)
                    check_state(width, height)
                    page.locator("#previewRotate").click()
                    check_state(height, width)
                    page.locator("#previewRotate").click()
                    check_state(width, height)

                page.set_viewport_size({"width": 360, "height": 600})
                page.wait_for_timeout(100)
                check_state(640, 1024)
                assert page.evaluate("makeOptions()") == build_options_before
                assert build_requests == []
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        preview_server.close()
