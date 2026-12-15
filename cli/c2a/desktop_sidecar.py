"""Desktop sidecar entrypoint: run the existing c2a web UI without a Python install."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .i18n import ensure_utf8_streams

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = frozenset({"en", "ko"})


def normalize_language(value: str | None) -> str | None:
    """Return a supported language code, or None for an unusable override."""
    if value is None:
        return None
    normalized = value.strip().lower().replace("_", "-").split("-", 1)[0]
    return normalized if normalized in SUPPORTED_LANGUAGES else None


def resolve_language(override: str | None = None, environ: dict[str, str] | None = None) -> str:
    """Resolve CLI/API override first, then C2A_LANG, and finally English."""
    env = os.environ if environ is None else environ
    return normalize_language(override) or normalize_language(env.get("C2A_LANG")) or DEFAULT_LANGUAGE


def default_c2a_home(
    platform_name: str | None = None,
    environ: dict[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Return the desktop app data root without changing the CLI's ~/.c2a default."""
    env = os.environ if environ is None else environ
    user_home = Path.home() if home is None else Path(home)
    system = platform_name or sys.platform
    if system == "win32" or system == "nt":
        local_app_data = env.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else user_home / "AppData" / "Local"
        return base / "c2a"
    if system == "darwin":
        return user_home / "Library" / "Application Support" / "c2a"
    xdg_data_home = env.get("XDG_DATA_HOME")
    if xdg_data_home:
        configured = Path(xdg_data_home).expanduser()
        if configured.is_absolute():
            return configured / "c2a"
    return user_home / ".local" / "share" / "c2a"


def _set_desktop_home() -> Path:
    os.environ.setdefault("C2A_HOME", str(default_c2a_home()))
    root = Path(os.environ["C2A_HOME"]).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _listen_socket(host: str, port: int) -> socket.socket:
    for _ in range(128):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((host, port))
            actual = int(listener.getsockname()[1])
            if port == 0 and actual in {8787, 8788}:
                listener.close()
                continue
            listener.listen(128)
            return listener
        except BaseException:
            listener.close()
            raise
    raise OSError("Could not select a temporary API port without using the default serve ports")


def _preview_port(host: str, requested: int, excluded: set[int]) -> int:
    if requested:
        return requested
    for _ in range(128):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind((host, 0))
            candidate = int(probe.getsockname()[1])
        finally:
            probe.close()
        if candidate not in excluded:
            return candidate
    raise OSError("Could not select a temporary preview port without using the default serve ports")


def _windows_parent_pid() -> int | None:
    """Prefer the Tauri PID over getppid(), which may identify a onefile bootloader."""
    configured = os.environ.get("C2A_PARENT_PID")
    if configured is None:
        pid = os.getppid()
    else:
        try:
            pid = int(configured)
        except ValueError:
            return None
    return pid if pid > 0 else None


def _watch_windows_parent(stop_requested: threading.Event) -> threading.Thread | None:
    """Signal shutdown when the Windows desktop process that launched us exits."""
    if sys.platform not in {"win32", "nt"}:
        return None

    import ctypes

    parent_pid = _windows_parent_pid()
    if parent_pid is None:
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    open_process = kernel32.OpenProcess
    open_process.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    open_process.restype = ctypes.c_void_p
    wait_for_single_object = kernel32.WaitForSingleObject
    wait_for_single_object.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    wait_for_single_object.restype = ctypes.c_uint32
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [ctypes.c_void_p]
    close_handle.restype = ctypes.c_int

    # SYNCHRONIZE and INFINITE from WinBase.h.
    process_handle = open_process(0x00100000, 0, parent_pid)
    if not process_handle:
        return None

    def wait_for_parent() -> None:
        try:
            if wait_for_single_object(process_handle, 0xFFFFFFFF) == 0:
                stop_requested.set()
        finally:
            close_handle(process_handle)

    watcher = threading.Thread(target=wait_for_parent, name="c2a-windows-parent-watch", daemon=True)
    watcher.start()
    return watcher


def _wait_until_healthy(
    *,
    server: Any,
    server_thread: threading.Thread,
    host: str,
    port: int,
    token: str,
    timeout: float = 20.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    url = f"http://{host}:{port}/api/health"
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("The c2a HTTP server exited before it was ready")
        if server.started:
            request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
            try:
                with urllib.request.urlopen(request, timeout=0.5) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if response.status == 200 and payload.get("ok") is True:
                    return payload
                raise RuntimeError(f"Bundled template health check failed: {payload!r}")
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
                pass
        time.sleep(0.05)
    raise TimeoutError("Timed out waiting for the c2a HTTP health check")


def run_sidecar(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    preview_port: int = 0,
    token: str | None = None,
    lang: str | None = None,
    ready_timeout: float = 20.0,
) -> int:
    """Start c2a's existing FastAPI/preview stack and stop it on process termination."""
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("The desktop sidecar can only bind to a loopback address")
    if not 0 <= port <= 65535 or not 0 <= preview_port <= 65535:
        raise ValueError("Ports must be in the range 0-65535")
    selected_language = resolve_language(lang)
    os.environ["C2A_LANG"] = selected_language

    home = _set_desktop_home()
    from .web.preview import PreviewServer, ui_origin_from_host
    from .web.server import create_app

    api_socket = _listen_socket("127.0.0.1", port)
    api_port = int(api_socket.getsockname()[1])
    access_token = token or secrets.token_urlsafe(32)
    storage_root = home / "web" / "jobs"
    app = create_app(
        host="127.0.0.1",
        port=api_port,
        preview_port=preview_port,
        token=access_token,
        storage_root=storage_root,
    )
    ui_origin = ui_origin_from_host("127.0.0.1", api_port)
    selected_preview_port = _preview_port("127.0.0.1", preview_port, {api_port, 8787, 8788})
    preview = PreviewServer(
        "127.0.0.1",
        selected_preview_port,
        app.state.storage_root,
        ui_origin,
        allowed_hosts=app.state.allowed_hosts,
        session_id=app.state.session_id,
    )
    actual_preview_port = int(preview.httpd.server_address[1])
    app.state.preview_port = actual_preview_port

    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="error", access_log=False)
    )
    server_thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [api_socket]},
        name="c2a-desktop-http",
        daemon=True,
    )
    stop_requested = threading.Event()
    _watch_windows_parent(stop_requested)

    def request_stop(_signum: int, _frame: Any) -> None:
        stop_requested.set()

    previous_handlers: dict[int, Any] = {}
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            previous_handlers[signum] = signal.signal(signum, request_stop)
        except (ValueError, OSError):
            continue

    preview.start()
    server_thread.start()
    try:
        health = _wait_until_healthy(
            server=server,
            server_thread=server_thread,
            host="127.0.0.1",
            port=api_port,
            token=access_token,
            timeout=ready_timeout,
        )
        ready = {
            "event": "ready",
            "pid": os.getpid(),
            "url": f"http://127.0.0.1:{api_port}/?t={access_token}",
            "apiPort": api_port,
            "previewPort": actual_preview_port,
            "template": health.get("template"),
            "c2aHome": str(home),
        }
        print(json.dumps(ready, separators=(",", ":")), flush=True)
        while not stop_requested.wait(0.2):
            if not server_thread.is_alive():
                return_code = 1
                break
        else:
            return_code = 0
        server.should_exit = True
        server_thread.join(timeout=10)
        if server_thread.is_alive():
            server.force_exit = True
            server_thread.join(timeout=2)
        if not server_thread.is_alive():
            print(json.dumps({"event": "stopped", "pid": os.getpid()}, separators=(",", ":")), flush=True)
        return return_code
    finally:
        stop_requested.set()
        server.should_exit = True
        if server_thread.is_alive():
            server_thread.join(timeout=10)
        app.state.close_resources()
        preview.close()
        api_socket.close()
        for signum, previous in previous_handlers.items():
            try:
                signal.signal(signum, previous)
            except (ValueError, OSError):
                pass


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_streams()
    parser = argparse.ArgumentParser(description="c2a desktop web sidecar")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="API port; 0 selects an available port")
    parser.add_argument("--preview-port", type=int, default=0, help="preview port; 0 selects an available port")
    parser.add_argument("--token", help="desktop session token")
    parser.add_argument("--lang", help="UI language override (en or ko)")
    args = parser.parse_args(argv)
    try:
        return run_sidecar(
            host=args.host,
            port=args.port,
            preview_port=args.preview_port,
            token=args.token,
            lang=args.lang,
        )
    except Exception as exc:  # noqa: BLE001 - report a concise machine-readable startup failure
        print(json.dumps({"event": "error", "error": str(exc)}, ensure_ascii=False), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
