import sys
import threading
from pathlib import Path
from types import SimpleNamespace

from c2a import desktop_sidecar
from c2a.desktop_sidecar import default_c2a_home
from c2a.web import preview as preview_module
from c2a.web import server as server_module
from c2a.web.guide import guide_payload

ROOT = Path(__file__).resolve().parents[1]


def test_desktop_home_uses_local_appdata_on_windows() -> None:
    root = default_c2a_home("win32", {"LOCALAPPDATA": "/users/test/AppData/Local"}, Path("/users/test"))
    assert root == Path("/users/test/AppData/Local/c2a")


def test_desktop_home_uses_xdg_data_home_on_linux() -> None:
    root = default_c2a_home("linux", {"XDG_DATA_HOME": "/tmp/c2a-xdg"}, Path("/home/test"))
    assert root == Path("/tmp/c2a-xdg/c2a")


def test_desktop_home_ignores_relative_xdg_data_home() -> None:
    root = default_c2a_home("linux", {"XDG_DATA_HOME": "relative/path"}, Path("/home/test"))
    assert root == Path("/home/test/.local/share/c2a")


def test_windows_parent_watcher_is_not_loaded_on_linux(monkeypatch) -> None:
    stop_requested = threading.Event()
    monkeypatch.setattr(desktop_sidecar.sys, "platform", "linux")

    assert desktop_sidecar._watch_windows_parent(stop_requested) is None
    assert not stop_requested.is_set()


def test_windows_parent_pid_prefers_tauri_pid_over_onefile_bootloader(monkeypatch) -> None:
    monkeypatch.setenv("C2A_PARENT_PID", "12345")
    monkeypatch.setattr(desktop_sidecar.os, "getppid", lambda: 67890)
    assert desktop_sidecar._windows_parent_pid() == 12345


def test_windows_parent_pid_rejects_invalid_tauri_value(monkeypatch) -> None:
    monkeypatch.setenv("C2A_PARENT_PID", "not-a-pid")
    monkeypatch.setattr(desktop_sidecar.os, "getppid", lambda: 67890)
    assert desktop_sidecar._windows_parent_pid() is None


def test_guide_payload_keeps_serve_preview_default_port() -> None:
    payload = guide_payload(
        bind_host="127.0.0.1",
        port=8787,
        apk_metadata=None,
    )
    assert payload["connection"]["previewPort"] == 8788
    assert payload["connection"]["lanEnabled"] is False
    assert payload["connection"]["urls"] == []


def test_guide_payload_accepts_ephemeral_preview_port() -> None:
    payload = guide_payload(
        bind_host="127.0.0.1",
        port=49152,
        preview_port=49153,
        apk_metadata=None,
    )
    assert payload["connection"]["port"] == 49152
    assert payload["connection"]["previewPort"] == 49153


def test_sidecar_passes_api_session_and_host_allowlist_to_preview_server(
    monkeypatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}
    state = SimpleNamespace(
        storage_root=tmp_path / "jobs",
        allowed_hosts={"127.0.0.1:38123"},
        session_id="sidecar-session",
        close_resources=lambda: captured.update(close_resources_called=True),
    )

    class FakeSocket:
        def getsockname(self):
            return ("127.0.0.1", 38123)

        def close(self):
            return None

    class FakePreviewServer:
        def __init__(self, host, port, storage_root, ui_origin, **kwargs):
            captured.update(
                host=host,
                port=port,
                storage_root=storage_root,
                ui_origin=ui_origin,
                **kwargs,
            )
            self.httpd = SimpleNamespace(server_address=(host, port))

        def start(self):
            return None

        def close(self):
            return None

    class FakeServer:
        def __init__(self, _config):
            self.should_exit = False
            self.force_exit = False

        def run(self, **_kwargs):
            return None

    monkeypatch.setattr(desktop_sidecar, "_set_desktop_home", lambda: tmp_path)
    monkeypatch.setattr(desktop_sidecar, "_listen_socket", lambda *_args: FakeSocket())
    monkeypatch.setattr(desktop_sidecar, "_preview_port", lambda *_args: 38124)
    monkeypatch.setattr(desktop_sidecar, "_watch_windows_parent", lambda *_args: None)
    monkeypatch.setattr(server_module, "create_app", lambda **_kwargs: SimpleNamespace(state=state))
    monkeypatch.setattr(preview_module, "PreviewServer", FakePreviewServer)
    monkeypatch.setattr(desktop_sidecar, "_wait_until_healthy", lambda **_kwargs: {"template": "ok"})
    monkeypatch.setitem(
        sys.modules,
        "uvicorn",
        SimpleNamespace(Config=lambda *_args, **_kwargs: object(), Server=FakeServer),
    )

    desktop_sidecar.run_sidecar(token="sidecar-token")

    assert captured["session_id"] == "sidecar-session"
    assert captured["allowed_hosts"] == {"127.0.0.1:38123"}
    assert captured["close_resources_called"] is True


def test_windows_release_and_installer_hooks_keep_process_cleanup_contract() -> None:
    main_rs = (ROOT / "desktop/src-tauri/src/main.rs").read_text(encoding="utf-8")
    hooks = (ROOT / "desktop/src-tauri/nsis-hooks.nsh").read_text(encoding="utf-8")
    fallback = (ROOT / "desktop/ui/index.html").read_text(encoding="utf-8")

    assert main_rs.startswith('#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]')
    assert '.env("C2A_LANG", desktop_language())' in main_rs
    assert '.env("PYTHONUTF8", "1")' in main_rs
    assert '.env("PYTHONIOENCODING", "utf-8")' in main_rs
    assert 'append_language_override(&mut parsed, desktop_language_override().as_deref());' in main_rs
    assert '.append_pair("lang", language)' in main_rs
    assert "new URLSearchParams(location.search).get('lang')" in fallback
    assert "target.searchParams.set('lang',lang)" in fallback
    assert "window.c2aNavigateToUi=navigateToUi" in fallback
    assert "!macro NSIS_HOOK_PREINSTALL" in hooks
    assert "taskkill.exe /IM c2a-desktop.exe /T /F" in hooks
    assert "taskkill.exe /IM c2a-sidecar.exe /T /F" in hooks
