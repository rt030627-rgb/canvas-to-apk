from __future__ import annotations

import re
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from c2a.web.server import create_app

ROOT = Path(__file__).resolve().parents[1]
ANDROID_PACKAGE = ROOT / "shell/app/src/main/java/app/c2a/k3f9x2m8q1"
KEYBOARD_ONLY_HTML = (
    '<html><body><div id="game" tabindex="0"></div><script>'
    'document.getElementById("game");'
    'addEventListener("keydown",e=>{game.textContent=e.key})'
    '</script></body></html>'
)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _read_js_constant(name: str) -> str:
    source = (ANDROID_PACKAGE / "VirtualDpad.kt").read_text(encoding="utf-8")
    match = re.search(
        rf"internal const val {name} = \"\"\"(.*?)\"\"\"",
        source,
        re.DOTALL,
    )
    if match is not None:
        return match.group(1)
    match = re.search(rf'internal const val {name}\s*=\s*"([^"\n]*)"', source)
    if match is None:
        raise AssertionError(f"Could not find Kotlin string constant {name}")
    return match.group(1)


def _start_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    port = _free_port()
    token = "virtual-dpad-playwright-token"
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
    return port, token, server, thread


def _launch_browser():
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")
    playwright = playwright_api.sync_playwright().start()
    browser = playwright.chromium.launch(
        headless=True,
        executable_path=browser_path,
        args=["--no-sandbox"],
    )
    return playwright, browser


def test_keyboard_only_shows_suggestion_without_enabling_virtual_dpad(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port, token, server, thread = _start_server(tmp_path, monkeypatch)
    try:
        playwright, browser = _launch_browser()
        try:
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
            page.locator("#advancedOptions summary").click()
            assert page.locator("#virtualDpad").is_checked() is False
            assert page.evaluate("makeOptions().virtual_dpad") is False

            page.locator("#pasteTab").click()
            with page.expect_response(lambda response: "/api/inspect" in response.url) as inspection:
                page.locator("#htmlText").fill(KEYBOARD_ONLY_HTML)
            payload = inspection.value.json()
            assert payload["virtualDpadSuggestion"] is True
            assert any(item["code"] == "KEYBOARD_ONLY" for item in payload["warnings"])
            page.locator("#virtualDpadSuggestion").wait_for(state="visible")
            assert page.locator("#virtualDpad").is_checked() is False
            assert page.evaluate("makeOptions().virtual_dpad") is False

            page.locator("#enableVirtualDpad").click()
            assert page.locator("#virtualDpad").is_checked() is True
            options = page.evaluate("makeOptions()")
            assert options["virtual_dpad"] is True
            assert "virtual_dpad" in options["explicit_option_keys"]
        finally:
            browser.close()
            playwright.stop()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_overlay_dispatches_keyboard_events_and_never_synthesizes_pointer_or_mouse_events() -> None:
    playwright, browser = _launch_browser()
    try:
        page = browser.new_page()
        page.set_content("<!doctype html><html><body><main>game</main></body></html>")
        page.evaluate(
            """() => {
              window.docKeys=[]; window.winKeys=[]; window.pointerMouse=[];
              const record=e=>({type:e.type,key:e.key,code:e.code,keyCode:e.keyCode,which:e.which,
                repeat:e.repeat,bubbles:e.bubbles,cancelable:e.cancelable,isTrusted:e.isTrusted});
              document.addEventListener('keydown',e=>docKeys.push(record(e)));
              document.addEventListener('keyup',e=>docKeys.push(record(e)));
              window.addEventListener('keydown',e=>winKeys.push(record(e)));
              window.addEventListener('keyup',e=>winKeys.push(record(e)));
              ['pointerdown','pointerup','pointercancel','pointerleave','mousedown','mouseup'].forEach(
                type=>window.addEventListener(type,e=>pointerMouse.push(type)));
            }"""
        )
        page.add_script_tag(content=_read_js_constant("VIRTUAL_DPAD_SCRIPT"))

        button_count = page.locator("#c2a-virtual-dpad button").count()
        assert button_count == 6
        assert page.locator("#c2a-virtual-dpad button[aria-label]").count() == 6
        sizes = page.locator("#c2a-virtual-dpad button").evaluate_all(
            "buttons=>buttons.map(button=>({width:parseFloat(getComputedStyle(button).width),height:parseFloat(getComputedStyle(button).height),minWidth:parseFloat(getComputedStyle(button).minWidth),minHeight:parseFloat(getComputedStyle(button).minHeight)}))"
        )
        assert all(item["width"] >= 48 and item["height"] >= 48 for item in sizes)
        assert all(item["minWidth"] >= 48 and item["minHeight"] >= 48 for item in sizes)
        assert "safe-area-inset-bottom" in page.locator("#c2a-virtual-dpad-style").text_content()
        style = page.locator("#c2a-virtual-dpad").evaluate(
            "element=>({userSelect:getComputedStyle(element).userSelect,touchAction:getComputedStyle(element).touchAction})"
        )
        assert style == {"userSelect": "none", "touchAction": "none"}
        context_menu = page.locator("#c2a-virtual-dpad").dispatch_event("contextmenu")
        assert context_menu is None  # The contextmenu event is canceled in the DOM handler below.
        assert page.evaluate(
            """() => {const event=new Event('contextmenu',{bubbles:true,cancelable:true});
              document.querySelector('#c2a-virtual-dpad').dispatchEvent(event);return event.defaultPrevented;}"""
        ) is True

        mappings = [
            ("up", "ArrowUp", "ArrowUp", 38),
            ("down", "ArrowDown", "ArrowDown", 40),
            ("left", "ArrowLeft", "ArrowLeft", 37),
            ("right", "ArrowRight", "ArrowRight", 39),
            ("space", " ", "Space", 32),
            ("enter", "Enter", "Enter", 13),
        ]
        for index, (name, key, code, legacy) in enumerate(mappings, start=1):
            selector = f'#c2a-virtual-dpad [data-key="{name}"]'
            page.locator(selector).dispatch_event("pointerdown", {"pointerId": index, "button": 0})
            page.locator(selector).dispatch_event("pointerup", {"pointerId": index, "button": 0})
            document_events = page.evaluate("docKeys.slice(-2)")
            window_events = page.evaluate("winKeys.slice(-2)")
            assert [event["type"] for event in document_events] == ["keydown", "keyup"]
            assert document_events == window_events
            for event in document_events:
                assert event["key"] == key
                assert event["code"] == code
                assert event["keyCode"] == legacy
                assert event["which"] == legacy
                assert event["repeat"] is False
                assert event["bubbles"] is True
                assert event["cancelable"] is True
                assert event["isTrusted"] is False

        assert page.evaluate("pointerMouse.filter(type=>type.startsWith('mouse')).length") == 0
        assert page.evaluate("pointerMouse.filter(type=>type.startsWith('pointer')).length") == 12
    finally:
        browser.close()
        playwright.stop()


def test_pointer_and_lifecycle_cancellation_release_all_pressed_keys() -> None:
    playwright, browser = _launch_browser()
    try:
        page = browser.new_page()
        page.set_content("<html><body></body></html>")
        page.evaluate("window.released=[];document.addEventListener('keyup',e=>released.push(e.code))")
        page.add_script_tag(content=_read_js_constant("VIRTUAL_DPAD_SCRIPT"))
        released_before = page.evaluate("released.length")

        for index, event_type in enumerate(("pointerup", "pointercancel", "pointerleave"), start=1):
            button = page.locator('#c2a-virtual-dpad [data-key="left"]')
            button.dispatch_event("pointerdown", {"pointerId": index, "button": 0})
            button.dispatch_event(event_type, {"pointerId": index, "button": 0})
            assert page.evaluate("released.length") == released_before + index
            assert page.evaluate("released[released.length-1]") == "ArrowLeft"

        lifecycle_events = ("blur", "visibilitychange", "orientationchange", "resize", "native-pause", "native-resume")
        for index, event_type in enumerate(lifecycle_events, start=10):
            button = page.locator('#c2a-virtual-dpad [data-key="enter"]')
            button.dispatch_event("pointerdown", {"pointerId": index, "button": 0})
            if event_type == "visibilitychange":
                page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
            elif event_type in {"native-pause", "native-resume"}:
                page.evaluate(_read_js_constant("VIRTUAL_DPAD_RELEASE_SCRIPT"))
            elif event_type == "blur":
                page.evaluate("window.dispatchEvent(new Event('blur'))")
            else:
                page.evaluate("eventType=>window.dispatchEvent(new Event(eventType))", event_type)
            assert page.evaluate("released[released.length-1]") == "Enter"
            button.dispatch_event("pointerup", {"pointerId": index, "button": 0})
            assert page.evaluate("released.filter(code=>code==='Enter').length") == index - 9
    finally:
        browser.close()
        playwright.stop()
