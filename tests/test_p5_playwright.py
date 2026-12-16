from __future__ import annotations

import io
import json
import shutil
import socket
import threading
import time
import zipfile
from pathlib import Path

import pytest
import uvicorn
from c2a.web.jobs import JobManager
from c2a.web.server import create_app
from fastapi.testclient import TestClient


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


def test_p5_project_upload_reaches_device_plan_confirmation_without_silent_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    entry_html = b"<html><title>Project build install</title></html>"
    observed_html: list[bytes] = []

    def fake_plan(options, serial, *, allow_downgrade=False):
        observed_html.append(Path(options.input_path).read_bytes())
        return {
            "serial": serial,
            "model": "Pixel_8",
            "package": "app.c2a.playwrighttest",
            "deviceVersionCode": None,
            "localNextVersionCode": 1,
            "versionCode": options.version_code or 1,
            "versionCodeSource": "local next versionCode",
            "requiresDowngrade": False,
            "allowDowngrade": allow_downgrade,
            "packageSalt": None,
            "createdAt": time.time(),
        }

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr("c2a.web.server.toolchain_module.toolchain_status", lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None})
    monkeypatch.setattr(
        "c2a.web.server.adb_module.status",
        lambda: {
            "available": True,
            "path": "/opt/android/platform-tools/adb",
            "source": "system",
            "devices": [{"serial": "USB-P5", "status": "device", "model": "Pixel_8"}],
        },
    )
    monkeypatch.setattr("c2a.web.server.adb_module.plan_build", fake_plan)
    port = _free_port()
    token = "p5-project-device-plan-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", entry_html)
        archive.writestr("assets/app.js", "window.ready=true")

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page_errors: list[str] = []
                plan_requests: list[str] = []
                dialogs: list[str] = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))

                def record_request(request) -> None:
                    if request.method == "POST" and request.url.split("?", 1)[0].endswith("/api/device/plan"):
                        plan_requests.append(request.headers.get("content-type", ""))

                page.on("request", record_request)
                def dismiss_confirmation(dialog) -> None:
                    dialogs.append(dialog.message)
                    dialog.dismiss()

                page.on("dialog", dismiss_confirmation)
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator('#adbDeviceSelect option[value="USB-P5"]').wait_for(state="attached")
                page.locator("#newAppButton").click()
                page.locator("#adbDeviceSelect").select_option("USB-P5")
                page.locator("#projectZip").set_input_files(
                    {"name": "project.zip", "mimeType": "application/zip", "buffer": archive_buffer.getvalue()}
                )
                page.locator('#entrySelect option[value="index.html"]').wait_for(state="attached", timeout=8000)
                assert page.locator("#entrySelect").input_value() == "index.html"
                assert not page.locator("#buildInstallButton").is_disabled()
                page.evaluate("projectEntry=''; document.querySelector('#entrySelect').value=''")
                page.locator("#buildInstallButton").click()
                assert page.locator("#adbStatusMessage").inner_text() == "Choose an HTML entry file before building."
                assert "Choose an HTML entry file before building." in page.locator("#log .error").inner_text()
                page.evaluate("projectEntry='index.html'; document.querySelector('#entrySelect').value='index.html'")

                with (
                    page.expect_event("dialog", timeout=10000),
                    page.expect_response(
                        lambda response: response.request.method == "POST" and "/api/device/plan" in response.url,
                        timeout=10000,
                    ) as response_info,
                ):
                    page.locator("#buildInstallButton").click()
                assert response_info.value.status == 200
                assert dialogs and "app.c2a.playwrighttest" in dialogs[0]
                assert "USB-P5" in dialogs[0]
                assert plan_requests and plan_requests[0].startswith("multipart/form-data;")
                assert observed_html == [entry_html]
                assert page_errors == []
                assert page.locator("#log .error").count() == 1
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_p5_korean_sse_keeps_machine_status_and_localizes_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    manager = JobManager(tmp_path / "jobs", max_workers=1)
    monkeypatch.setattr(manager, "_dispatch_locked", lambda: None)
    app = create_app(host="127.0.0.1", port=9000, token="p5-sse-token", job_manager=manager)
    try:
        with TestClient(app, base_url="http://127.0.0.1:9000") as client:
            client.get("/?t=p5-sse-token", headers={"Host": "127.0.0.1:9000"}, follow_redirects=False)
            response = client.post(
                "/api/jobs?lang=ko",
                headers={"Host": "127.0.0.1:9000", "Origin": "http://127.0.0.1:9000", "Sec-Fetch-Site": "same-origin"},
                json={"html": "<html></html>", "name": "Korean SSE", "lang": "ko"},
            )
            assert response.status_code == 202
            job = manager._jobs[response.json()["id"]]
            with manager._condition:
                job.status = "error"
                manager._publish_locked(
                    job,
                    "error",
                    status="error",
                    code="E0001",
                    message="Warning E0104: resolve this warning.",
                )
                manager._publish_locked(job, "done", step="done", status="error", progress=0)

            with client.stream("GET", f"/api/jobs/{job.id}/events") as stream:
                body = "".join(stream.iter_text())
            events = [json.loads(line.removeprefix("data: ")) for line in body.splitlines() if line.startswith("data: ")]
            assert any(event.get("status") == "error" and event.get("message") == "경고 E0104를 해결하세요." for event in events)
            assert any(event.get("status") == "error" for event in events)
    finally:
        manager.close()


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
                {"serial": "R3KL20DQZMN", "status": "device", "model": "SM_S942N", "product": "m1sksx", "transport": "3"},
                {"serial": "USB-ONE", "status": "device", "model": "Pixel_8"},
                {"serial": "USB-TWO", "status": "device", "model": "Galaxy_S24"},
                {"serial": "USB-LOCKED", "status": "unauthorized", "model": "Galaxy_A"},
                {"serial": "USB-OFFLINE", "status": "offline", "model": "Galaxy_B"},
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
                assert page.locator("#adbDeviceSelect option").count() == 6
                windows_device = page.locator('#adbDeviceSelect option[value="R3KL20DQZMN"]')
                assert not windows_device.is_disabled()
                assert "SM_S942N" in windows_device.inner_text()
                assert "device" in windows_device.inner_text()
                assert page.locator('#adbDeviceSelect option[value="USB-LOCKED"]').is_disabled()
                assert "unauthorized" in page.locator('#adbDeviceSelect option[value="USB-LOCKED"]').inner_text()
                assert page.locator('#adbDeviceSelect option[value="USB-OFFLINE"]').is_disabled()
                assert "offline" in page.locator('#adbDeviceSelect option[value="USB-OFFLINE"]').inner_text()
                assert page.evaluate("localize('unauthorized','ko')") == "USB 디버깅 승인 필요"
                assert page.evaluate("localize('offline','ko')") == "오프라인"
                assert page.locator("#buildInstallButton").is_disabled()
                page.locator("#adbDeviceSelect").select_option("R3KL20DQZMN")
                assert not page.locator("#buildInstallButton").is_disabled()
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


def test_p5_terminal_failure_and_install_status_survive_availability_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    port = _free_port()
    token = "p5-terminal-status-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)
    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route(
                    "**/api/toolchain/status**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "toolchain": {"ready": True, "missing": [], "tools": {}, "metadata": None},
                                "setup": {"status": "done", "progress": 100, "message": "The build tools are installed."},
                            }
                        ),
                    ),
                )
                page.route(
                    "**/api/adb/status**",
                    lambda route: route.fulfill(status=200, content_type="application/json", body='{"adb":{"available":false,"devices":[]},"setup":null}'),
                )
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                assert page.locator("#statusText").inner_text() == "Installation complete"
                page.evaluate("$('statusText').dataset.terminal='true'; $('statusText').textContent='Failed'; updateBuildAvailability()")
                assert page.locator("#statusText").inner_text() == "Failed"
                page.evaluate("$('statusText').dataset.terminal='true'; $('statusText').textContent='Installed on USB-ONE.'; updateBuildAvailability()")
                assert page.locator("#statusText").inner_text() == "Installed on USB-ONE."
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)



def test_p5_korean_sse_failure_is_rendered_in_dom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "ko")
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    port = _free_port()
    token = "p5-korean-dom-error-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route(
                    "**/api/adb/status**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"adb":{"available":false,"devices":[]},"setup":null}',
                    ),
                )
                page.route(
                    "**/api/inspect**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"metadata":{"warnings":[]},"profileSuggestions":[]}',
                    ),
                )

                def jobs_route(route) -> None:
                    if route.request.method == "POST":
                        route.fulfill(
                            status=202,
                            content_type="application/json",
                            body='{"id":"korean-dom-error-job","status":"queued"}',
                        )
                        return
                    events = (
                        'event: error\n'
                        'data: {"status":"error","code":"E0001","message":"작업 실패"}\n\n'
                        'event: done\n'
                        'data: {"status":"error","progress":0}\n\n'
                    )
                    route.fulfill(
                        status=200,
                        headers={"Cache-Control": "no-cache", "Content-Type": "text/event-stream"},
                        body=events,
                    )

                page.route("**/api/jobs**", jobs_route)
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator("#newAppButton").click()
                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill("<html><title>KO failure</title></html>")

                with page.expect_response(
                    lambda response: response.request.method == "POST"
                    and response.url.split("?")[0].endswith("/api/jobs")
                ):
                    page.locator("#buildButton").click()

                status = page.locator("#statusText")
                status.filter(has_text="실패").wait_for(timeout=5000)
                assert status.inner_text() == "실패"
                assert status.get_attribute("data-terminal") == "true"
                page.evaluate("updateBuildAvailability()")
                assert status.inner_text() == "실패"
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_p6_refresh_lists_preserves_only_valid_selection_and_shows_bilingual_guide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    port = _free_port()
    token = "p6-refresh-guide-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)
    profile_calls = 0
    adb_calls = 0
    profile = {
        "profile_id": "p6-profile-one",
        "package_id": "app.c2a.p6profileone",
        "display_name": "Profile One",
        "options": {},
    }

    def profile_route(route):
        nonlocal profile_calls
        profile_calls += 1
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"profiles": [profile], "recoveryCandidates": []}),
        )

    def adb_route(route):
        nonlocal adb_calls
        adb_calls += 1
        device_status = "offline" if adb_calls >= 4 else "device"
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "adb": {
                        "available": True,
                        "path": "/opt/android/platform-tools/adb",
                        "source": "system",
                        "devices": [
                            {"serial": "USB-P6", "status": device_status, "model": "Test_Phone"},
                        ],
                    },
                    "setup": None,
                }
            ),
        )

    def jobs_route(route):
        path = route.request.url.split("?", 1)[0]
        if path.endswith("/api/jobs"):
            route.fulfill(status=202, content_type="application/json", body='{"id":"job-p6"}')
        elif path.endswith("/api/jobs/job-p6/report"):
            route.fulfill(status=200, content_type="application/json", body="{}")
        else:
            route.continue_()

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.add_init_script(
                    """window.EventSource=class{constructor(url){this.url=url;this.handlers={};window.__lastEventSource=this;}
                    addEventListener(name,handler){this.handlers[name]=handler;} close(){this.closed=true;}
                    async emit(name,value){return await this.handlers[name]({data:JSON.stringify(value)});}};"""
                )
                page.route("**/api/profiles*", profile_route)
                page.route("**/api/adb/status**", adb_route)
                page.route("**/api/jobs**", jobs_route)
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator('#profileSelect option[value="p6-profile-one"]').wait_for(state="attached")
                page.locator('#adbDeviceSelect option[value="USB-P6"]').wait_for(state="attached")
                assert page.locator("#profileSelect").input_value() == ""

                page.locator("#profileSelect").select_option("p6-profile-one")
                page.locator("#adbDeviceSelect").select_option("USB-P6")
                with page.expect_response(lambda response: "/api/profiles" in response.url):
                    page.locator("#profilesRefreshButton").click()
                with page.expect_response(lambda response: "/api/adb/status" in response.url):
                    page.locator("#adbRefreshButton").click()
                assert page.locator("#profileSelect").input_value() == "p6-profile-one"
                assert page.locator("#adbDeviceSelect").input_value() == "USB-P6"

                page.locator("#quickGuideButton").click()
                page.locator("#quickGuidePanel").wait_for(state="visible")
                assert page.locator("#quickGuideButton").get_attribute("aria-expanded") == "true"
                page.locator("#langKo").click()
                page.get_by_text("빠른 안내", exact=True).wait_for()
                assert page.locator("#quickGuideButton").inner_text() == "가이드"

                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill("<html><title>P6</title><body>demo</body></html>")
                with page.expect_response(lambda response: "/api/jobs" in response.url and response.request.method == "POST"):
                    page.locator("#buildButton").click()
                page.evaluate("window.reportCard=()=>{};window.showPreviewFrame=()=>{}")
                page.wait_for_function("Boolean(window.__lastEventSource)")
                result = page.evaluate(
                    "async()=>await window.__lastEventSource.emit('done',{status:'done',progress:100})"
                )
                assert result is None
                assert profile_calls == 3
                assert adb_calls == 3
                assert page.locator("#profileSelect").input_value() == "p6-profile-one"
                assert page.locator("#adbDeviceSelect").input_value() == "USB-P6"

                with page.expect_response(lambda response: "/api/adb/status" in response.url):
                    page.locator("#adbRefreshButton").click()
                assert page.locator("#adbDeviceSelect").input_value() == ""
                assert page.locator('#adbDeviceSelect option[value="USB-P6"]').is_disabled()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)



def test_p5_new_app_build_completion_selects_profile_for_immediate_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    port = _free_port()
    token = "p5-new-app-immediate-install-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    package = "app.c2a.playwrightfreshapp"
    profile = {
        "profile_id": "p5-fresh-app-profile",
        "package_id": package,
        "display_name": "Fresh App",
        "options": {},
    }
    job_completed = False
    plans: list[dict] = []
    server, thread = _serve(app, port)

    def profiles_route(route) -> None:
        profiles = [profile] if job_completed else []
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"profiles": profiles, "recoveryCandidates": []}),
        )

    def adb_route(route) -> None:
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "adb": {
                        "available": True,
                        "path": "/opt/android/platform-tools/adb",
                        "source": "system",
                        "devices": [{"serial": "USB-P5-NEW", "status": "device", "model": "Pixel_8"}],
                    },
                    "setup": None,
                }
            ),
        )

    def jobs_route(route) -> None:
        nonlocal job_completed
        path = route.request.url.split("?", 1)[0]
        if route.request.method == "POST" and path.endswith("/api/jobs"):
            route.fulfill(status=202, content_type="application/json", body='{"id":"p5-new-app-job"}')
        elif path.endswith("/api/jobs/p5-new-app-job/report"):
            job_completed = True
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"build": {"name": "Fresh App", "package": package, "versionCode": 1}}),
            )
        else:
            route.continue_()

    def plan_route(route) -> None:
        plans.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "planId": "p5-fresh-plan",
                    "plan": {
                        "serial": "USB-P5-NEW",
                        "model": "Pixel_8",
                        "package": package,
                        "versionCode": 1,
                        "requiresDowngrade": False,
                    },
                }
            ),
        )

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page_errors: list[str] = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.add_init_script(
                    """window.EventSource=class{constructor(url){this.url=url;this.handlers={};window.__lastEventSource=this;}
                    addEventListener(name,handler){this.handlers[name]=handler;} close(){this.closed=true;}
                    async emit(name,value){return await this.handlers[name]({data:JSON.stringify(value)});}};"""
                )
                page.route("**/api/profiles**", profiles_route)
                page.route("**/api/adb/status**", adb_route)
                page.route("**/api/jobs**", jobs_route)
                page.route("**/api/device/plan**", plan_route)
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator('#adbDeviceSelect option[value="USB-P5-NEW"]').wait_for(state="attached")
                assert page.locator("#profileSelect").input_value() == ""

                page.locator("#newAppButton").click()
                assert page.locator("#newAppButton").inner_text() == "New app selected"
                page.locator("#pasteTab").click()
                page.locator("#htmlText").fill("<html><title>Fresh App</title></html>")
                page.locator("#adbDeviceSelect").select_option("USB-P5-NEW")
                with page.expect_response(
                    lambda response: response.request.method == "POST" and response.url.split("?")[0].endswith("/api/jobs")
                ):
                    page.locator("#buildButton").click()
                page.evaluate("window.reportCard=()=>{};window.showPreviewFrame=()=>{}")
                page.wait_for_function("Boolean(window.__lastEventSource)")
                page.evaluate(
                    "async()=>await window.__lastEventSource.emit('done',{status:'done',progress:100})"
                )
                page.wait_for_function(
                    "document.querySelector('#profileSelect').value === 'p5-fresh-app-profile'", timeout=8000
                )
                assert page.locator("#newAppButton").inner_text() == "Build as a new app"
                assert page.locator("#profileSelect").input_value() == "p5-fresh-app-profile"

                page.once("dialog", lambda dialog: dialog.dismiss())
                with (
                    page.expect_event("dialog", timeout=10000) as dialog_info,
                    page.expect_response(
                        lambda response: response.request.method == "POST" and "/api/device/plan" in response.url,
                        timeout=10000,
                    ) as plan_response,
                ):
                    page.locator("#buildInstallButton").click()
                dialog = dialog_info.value
                assert plan_response.value.status == 200
                assert package in dialog.message
                assert plans and plans[0]["options"]["profile_id"] == "p5-fresh-app-profile"
                assert page_errors == []
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_p5_build_install_without_profile_shows_error_in_status_and_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright_api = pytest.importorskip("playwright.sync_api")
    browser_path = shutil.which("chromium") or shutil.which("google-chrome")
    if browser_path is None:
        pytest.skip("Chromium is not installed")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    monkeypatch.setenv("C2A_LANG", "en")
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "missing": [], "tools": {}, "metadata": None},
    )
    port = _free_port()
    token = "p5-profile-selection-error-token"
    app = create_app(host="127.0.0.1", port=port, token=token, storage_root=tmp_path / "web")
    server, thread = _serve(app, port)

    try:
        with playwright_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=browser_path, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route(
                    "**/api/profiles**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"profiles":[],"recoveryCandidates":[]}',
                    ),
                )
                page.route(
                    "**/api/adb/status**",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"adb":{"available":true,"path":"/opt/android/platform-tools/adb","source":"system","devices":[{"serial":"USB-P5-EMPTY","status":"device","model":"Pixel_8"}]},"setup":null}',
                    ),
                )
                page.goto(f"http://127.0.0.1:{port}/?t={token}", wait_until="networkidle")
                page.locator('#adbDeviceSelect option[value="USB-P5-EMPTY"]').wait_for(state="attached")
                page.locator("#adbDeviceSelect").select_option("USB-P5-EMPTY")
                assert page.locator("#profileSelect").input_value() == ""
                assert page.locator("#newAppButton").inner_text() == "Build as a new app"

                page.locator("#buildInstallButton").click()
                expected = "Choose a profile or create a new app."
                assert page.locator("#adbStatusMessage").inner_text() == expected
                assert expected in page.locator("#log .error").inner_text()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
