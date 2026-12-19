from __future__ import annotations

import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

from c2a.errors import C2AError
from c2a.web.desktop_jobs import DesktopJobManager
from c2a.web.server import create_app
from fastapi.testclient import TestClient
from PIL import Image

TOKEN = "p2-desktop-test-token"
BASE = "http://127.0.0.1:9000"


def _headers() -> dict[str, str]:
    return {"Host": "127.0.0.1:9000", "Authorization": f"Bearer {TOKEN}"}


def test_desktop_multipart_project_preserves_assets_and_icon_in_download(
    tmp_path: Path,
) -> None:
    calls: list[dict[str, object]] = []

    def fake_export(project_files, entry_path, output_path, icon_bytes=None, **kwargs):
        calls.append({
            "files": dict(project_files), "entry": entry_path, "icon": icon_bytes,
            "offline_bundle": kwargs.get("offline_bundle", False),
            "transparent": kwargs.get("transparent", False),
            "always_on_top": kwargs.get("always_on_top", False),
            "frameless": kwargs.get("frameless", False),
        })
        output_path.mkdir(parents=True)
        (output_path / "app" / "www" / "assets").mkdir(parents=True)
        (output_path / "app" / "www" / "index.html").write_bytes(project_files[entry_path])
        (output_path / "app" / "www" / "assets" / "app.js").write_bytes(project_files["assets/app.js"])
        (output_path / "app" / "desktop.json").write_text(
            '{"id":"demo","name":"Desktop Demo","entry":"index.html"}\n',
            encoding="utf-8",
        )
        return SimpleNamespace(output_path=output_path)

    manager = DesktopJobManager(tmp_path / "jobs", export_callable=fake_export)
    app = create_app(
        host="127.0.0.1",
        port=9000,
        token=TOKEN,
        storage_root=tmp_path / "web",
        desktop_job_manager=manager,
    )
    icon_buffer = io.BytesIO()
    Image.new("RGBA", (8, 8), "blue").save(icon_buffer, format="PNG")
    html = b"<html><head><title>Desktop Demo</title></head><body></body></html>"
    javascript = b"window.ready=true;"
    with TestClient(app, base_url=BASE) as client:
        response = client.post(
            "/api/desktop/jobs",
            headers=_headers(),
            data={
                "entry": "index.html",
                "name": "Desktop Demo",
                "desktop_id": "demo",
                "platform": "windows",
                "format": "folder",
                "lang": "en",
                "transparent": "true",
                "always_on_top": "false",
                "frameless": "true",
            },
            files=[
                ("project_file", ("index.html", html, "text/html")),
                ("project_file", ("assets/app.js", javascript, "text/javascript")),
                ("icon", ("icon.png", icon_buffer.getvalue(), "image/png")),
            ],
        )
        assert response.status_code == 202
        job_id = response.json()["id"]
        manager.wait(job_id, timeout=10)
        status = client.get(f"/api/desktop/jobs/{job_id}", headers=_headers())
        assert status.status_code == 200
        assert status.json()["status"] == "done"
        download = client.get(f"/api/desktop/jobs/{job_id}/download", headers=_headers())
        assert download.status_code == 200
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert archive.read("output/app/www/index.html") == html
            assert archive.read("output/app/www/assets/app.js") == javascript
            assert json_from_bytes(archive.read("output/app/desktop.json"))["entry"] == "index.html"
    assert calls[0]["files"]["assets/app.js"] == javascript
    assert calls[0]["icon"] == icon_buffer.getvalue()
    assert calls[0]["offline_bundle"] is False
    assert calls[0]["transparent"] is True
    assert calls[0]["always_on_top"] is False
    assert calls[0]["frameless"] is True


def test_desktop_api_opt_in_success_and_failure_keep_offline_reports(tmp_path: Path) -> None:
    calls: list[bool] = []
    failure_report = {
        "enabled": True,
        "user_agent": "Chrome/131.0.0.0",
        "unresolved": [{"url": "https://cdnjs.cloudflare.com/missing.js", "reason": "mock failure"}],
        "warnings": [],
        "downloads": [],
    }

    def fake_export(project_files, entry_path, output_path, *, offline_bundle=False, **_kwargs):
        calls.append(offline_bundle)
        if len(calls) == 2:
            error = C2AError("E0201", "Offline bundle failed.")
            error.offline_report = failure_report
            raise error
        output_path.mkdir(parents=True)
        return SimpleNamespace(
            output_path=output_path,
            offline_report={"enabled": offline_bundle, "warnings": [], "downloads": []},
        )

    manager = DesktopJobManager(tmp_path / "jobs", export_callable=fake_export)
    app = create_app(
        host="127.0.0.1",
        port=9000,
        token=TOKEN,
        storage_root=tmp_path / "web",
        desktop_job_manager=manager,
    )
    with TestClient(app, base_url=BASE) as client:
        first = client.post(
            "/api/desktop/jobs",
            headers=_headers(),
            json={
                "html": "<html><body>ok</body></html>",
                "name": "Offline desktop",
                "desktop_id": "offline",
                "platform": "windows",
                "format": "folder",
                "offline_bundle": True,
            },
        )
        assert first.status_code == 202
        first_id = first.json()["id"]
        assert manager.wait(first_id, timeout=10).status == "done"
        first_snapshot = client.get(f"/api/desktop/jobs/{first_id}", headers=_headers()).json()
        assert first_snapshot["report"]["offline"]["enabled"] is True

        second = client.post(
            "/api/desktop/jobs",
            headers=_headers(),
            json={
                "html": "<html><body>fail</body></html>",
                "name": "Offline desktop failure",
                "desktop_id": "offline-fail",
                "platform": "windows",
                "format": "folder",
                "offline_bundle": True,
            },
        )
        assert second.status_code == 202
        second_id = second.json()["id"]
        assert manager.wait(second_id, timeout=10).status == "error"
        second_snapshot = client.get(f"/api/desktop/jobs/{second_id}", headers=_headers()).json()
        assert second_snapshot["report"]["offline"]["unresolved"] == failure_report["unresolved"]
        assert not (manager.get(second_id).directory / "output").exists()
    assert calls == [True, True]


def json_from_bytes(data: bytes) -> dict[str, str]:
    import json

    return json.loads(data)


def test_desktop_api_passes_and_validates_font_and_window_options(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []

    def fake_export(project_files, entry_path, output_path, *, font_failure_policy="strict", transparent=False, always_on_top=False, frameless=False, **_kwargs):
        calls.append({
            "font_failure_policy": font_failure_policy,
            "transparent": transparent,
            "always_on_top": always_on_top,
            "frameless": frameless,
        })
        output_path.mkdir(parents=True)
        return SimpleNamespace(output_path=output_path)

    manager = DesktopJobManager(tmp_path / "jobs", export_callable=fake_export)
    app = create_app(
        host="127.0.0.1", port=9000, token=TOKEN, storage_root=tmp_path / "web",
        desktop_job_manager=manager,
    )
    with TestClient(app, base_url=BASE) as client:
        response = client.post(
            "/api/desktop/jobs", headers=_headers(),
            json={
                "html": "<html><body>font</body></html>", "name": "Font policy",
                "desktop_id": "font-policy", "platform": "windows", "format": "folder",
                "font_failure_policy": "warn-fallback",
                "transparent": True, "always_on_top": True, "frameless": True,
            },
        )
        assert response.status_code == 202
        assert manager.wait(response.json()["id"], timeout=10).status == "done"
        invalid = client.post(
            "/api/desktop/jobs", headers=_headers(),
            json={
                "html": "<html></html>", "name": "Invalid policy", "desktop_id": "bad-policy",
                "platform": "windows", "format": "folder", "font_failure_policy": "ignore",
            },
        )
        assert invalid.status_code == 422
        invalid_window_option = client.post(
            "/api/desktop/jobs", headers=_headers(),
            json={
                "html": "<html></html>", "name": "Invalid window", "desktop_id": "bad-window",
                "platform": "windows", "format": "folder", "frameless": "true",
            },
        )
        assert invalid_window_option.status_code == 422
    assert calls == [{
        "font_failure_policy": "warn-fallback",
        "transparent": True,
        "always_on_top": True,
        "frameless": True,
    }]


def test_desktop_json_single_html_request_is_supported(tmp_path: Path) -> None:
    def fake_export(project_files, entry_path, output_path, **_kwargs):
        if output_path.name.endswith(".tar.gz"):
            output_path.write_bytes(b"fake tar.gz")
        else:
            output_path.mkdir(parents=True)
            (output_path / "app").mkdir()
            (output_path / "app" / "entry.txt").write_text(entry_path, encoding="utf-8")
        return SimpleNamespace(output_path=output_path)

    manager = DesktopJobManager(tmp_path / "jobs", export_callable=fake_export)
    app = create_app(
        host="127.0.0.1",
        port=9000,
        token=TOKEN,
        storage_root=tmp_path / "web",
        desktop_job_manager=manager,
    )
    with TestClient(app, base_url=BASE) as client:
        response = client.post(
            "/api/desktop/jobs",
            headers=_headers(),
            json={
                "html": "<html><body>single</body></html>",
                "name": "Single",
                "desktop_id": "single",
                "platform": "linux",
                "format": "tar.gz",
                "lang": "en",
            },
        )
        assert response.status_code == 202
        job_id = response.json()["id"]
        manager.wait(job_id, timeout=10)
        status = client.get(f"/api/desktop/jobs/{job_id}", headers=_headers())
        assert status.json()["status"] == "done", status.json()


def test_desktop_id_ui_warns_that_apps_can_share_webview_storage() -> None:
    html = (Path(__file__).resolve().parents[1] / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    english = "Different apps with the same desktop ID share WebView storage (including localStorage). Use a different ID for each app to keep their data separate."
    korean = "desktop ID가 같은 서로 다른 앱은 WebView 저장소(localStorage 등)를 공유합니다. 앱별 데이터를 분리하려면 각 앱에 서로 다른 ID를 사용하세요."
    assert f'data-i18n-source="{english}"' in html
    assert korean in html


def test_desktop_widget_ui_is_separate_from_apk_and_warns_about_opaque_backgrounds() -> None:
    html = (Path(__file__).resolve().parents[1] / "cli" / "c2a" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    for identifier in ("desktopTransparent", "desktopAlwaysOnTop", "desktopFrameless"):
        field = html.split(f'id="{identifier}"', 1)[1].split(">", 1)[0]
        assert "checked" not in field
    english = "Transparent windows can still look opaque when the HTML body or page paints an opaque background. These options affect desktop export only, not Android APKs."
    korean = "HTML body 또는 페이지가 불투명 배경을 그리면 투명 창도 불투명하게 보일 수 있습니다. 이 옵션은 데스크톱 내보내기에만 적용되며 Android APK에는 영향을 주지 않습니다."
    assert f'data-i18n-source="{english}"' in html
    assert korean in html
    assert "data-tauri-drag-region" in desktop_export_module_source()


def desktop_export_module_source() -> str:
    from c2a import desktop_export

    return Path(desktop_export.__file__).read_text(encoding="utf-8")


def test_desktop_job_rejects_exporter_result_without_a_path(tmp_path: Path) -> None:
    manager = DesktopJobManager(tmp_path / "jobs", export_callable=lambda **_kwargs: object())
    try:
        job = manager.submit(
            html="<html><body>demo</body></html>",
            name="Demo",
            desktop_id="demo",
            platform="windows",
            format="zip",
            lang="en",
        )
        manager.wait(job.id, timeout=10)
        assert job.status == "error"
        assert job.error == {"code": "E0506", "message": "Desktop exporter returned an invalid output path."}
    finally:
        manager.close()


def test_desktop_job_rejects_exporter_result_outside_job_directory(tmp_path: Path) -> None:
    outside = tmp_path / "outside.zip"
    outside.write_bytes(b"not a desktop export")
    manager = DesktopJobManager(tmp_path / "jobs", export_callable=lambda **_kwargs: outside)
    try:
        job = manager.submit(
            html="<html><body>demo</body></html>",
            name="Demo",
            desktop_id="demo",
            platform="windows",
            format="zip",
            lang="en",
        )
        manager.wait(job.id, timeout=10)
        assert job.status == "error"
        assert job.error == {"code": "E0506", "message": "Desktop exporter returned an invalid output path."}
    finally:
        manager.close()
