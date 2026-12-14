#!/usr/bin/env python3
"""Start the frozen sidecar on ephemeral ports and verify its shutdown path."""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import queue
import signal
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

REPO = Path(__file__).resolve().parents[2]
DEFAULT_TARGET = "x86_64-unknown-linux-gnu"


def _pump(name: str, stream, messages: queue.Queue[tuple[str, str | None]]) -> None:
    for line in stream:
        messages.put((name, line.rstrip("\r\n")))
    messages.put((name, None))


def _is_launcher_child(pid: int, launcher_pid: int) -> bool:
    if pid == launcher_pid:
        return True
    if os.name == "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    current = pid
    for _ in range(64):
        try:
            fields = Path(f"/proc/{current}/stat").read_text().rsplit(")", 1)[1].split()
            parent_pid = int(fields[1])
        except (OSError, IndexError, ValueError):
            return False
        if parent_pid == launcher_pid:
            return True
        if parent_pid <= 1 or parent_pid == current:
            return False
        current = parent_pid
    return False


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    return Path(f"/proc/{pid}").exists()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=DEFAULT_TARGET)
    args = parser.parse_args()
    binary = REPO / "desktop" / "src-tauri" / "binaries" / f"c2a-sidecar-{args.target}"
    if os.name == "nt":
        binary = binary.with_suffix(".exe")
    if not binary.is_file():
        raise SystemExit(f"Sidecar executable not found: {binary}")

    temporary_root = Path.home() / ".local" / "share"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c2a-desktop-smoke-", dir=temporary_root) as temporary:
        xdg_root = Path(temporary) / "xdg-data"
        env = os.environ.copy()
        env.pop("C2A_HOME", None)
        env["XDG_DATA_HOME"] = str(xdg_root)
        process = subprocess.Popen(
            [str(binary), "--host", "127.0.0.1", "--port", "0", "--preview-port", "0"],
            cwd=REPO,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None and process.stderr is not None
        messages: queue.Queue[tuple[str, str | None]] = queue.Queue()
        for name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
            threading.Thread(target=_pump, args=(name, stream, messages), daemon=True).start()

        ready: dict[str, object] | None = None
        stopped = False
        sidecar_pid: int | None = None
        deadline = time.monotonic() + 35
        try:
            while time.monotonic() < deadline and ready is None:
                try:
                    channel, line = messages.get(timeout=0.5)
                except queue.Empty:
                    if process.poll() is not None:
                        break
                    continue
                if not line:
                    continue
                if channel != "stdout":
                    print(f"stderr={line[:240]}")
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    print(f"stdout={line[:240]}")
                    continue
                if event.get("event") == "error":
                    raise RuntimeError(f"sidecar startup error: {event.get('error')}")
                if event.get("event") == "ready":
                    ready = event
            if ready is None:
                raise TimeoutError(f"Sidecar startup failed (exit={process.poll()})")

            pid = int(ready["pid"])
            sidecar_pid = pid
            api_port = int(ready["apiPort"])
            expected_home = xdg_root / "c2a"
            if not _is_launcher_child(pid, process.pid):
                raise AssertionError(f"Sidecar PID is not a child of the executable: launcher={process.pid}, sidecar={pid}")
            if Path(str(ready["c2aHome"])) != expected_home:
                raise AssertionError(f"Sidecar C2A_HOME path mismatch: expected={expected_home}")
            if ready.get("template") != "ok":
                raise AssertionError(f"Could not read PyInstaller template APK: {ready.get('template')}")

            cookies = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
            ui_response = opener.open(str(ready["url"]), timeout=5)
            ui_body = ui_response.read().decode("utf-8")
            csp = ui_response.headers.get("Content-Security-Policy", "")
            ui_base = urlunsplit((*urlsplit(ui_response.geturl())[:2], "", "", ""))
            if ui_response.status != 200 or "c2a" not in ui_body.lower():
                raise AssertionError("Could not open the existing c2a UI with its authenticated URL")

            with opener.open(f"{ui_base}/api/guide", timeout=5) as response:
                guide = json.loads(response.read().decode("utf-8"))
            preview_port = int(guide["connection"]["previewPort"])
            if api_port in {8787, 8788} or preview_port in {api_port, 8787, 8788}:
                raise AssertionError(f"Sidecar used a default serve port: api={api_port}, preview={preview_port}")
            if f"http://127.0.0.1:{preview_port}" not in csp:
                raise AssertionError(f"CSP does not allow the actual preview port: {csp}")

            preview_url = f"http://127.0.0.1:{preview_port}/preview-live"
            request = urllib.request.Request(
                preview_url,
                data=b"<!doctype html><html><body>sidecar smoke</body></html>",
                headers={"Content-Type": "text/plain", "Origin": ui_base},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                created = json.loads(response.read().decode("utf-8"))
                if response.status != 201:
                    raise AssertionError(f"Preview creation failed: HTTP {response.status}")
            with urllib.request.urlopen(f"http://127.0.0.1:{preview_port}/preview/{created['id']}/", timeout=5) as response:
                if response.status != 200 or b"sidecar smoke" not in response.read():
                    raise AssertionError("Could not read preview HTML")

            if not expected_home.is_dir() or not (expected_home / "web" / "jobs").is_dir():
                raise AssertionError(f"Sidecar C2A_HOME directory was not created: {expected_home}")
            safe_url = f"http://127.0.0.1:{api_port}/?t=<redacted>"
            print(f"SIDECAR_READY pid={pid} api_port={api_port} preview_port={preview_port} template=ok")
            print(f"UI_AUTH_OK url={safe_url} guide_preview_port={preview_port} csp=ok")
            print(f"PREVIEW_POST_GET_OK id={created['id']}")
            print(f"C2A_HOME_OK path={expected_home}")

            process.send_signal(signal.SIGTERM)
            exit_code = process.wait(timeout=15)
            drain_deadline = time.monotonic() + 2
            while time.monotonic() < drain_deadline:
                try:
                    channel, line = messages.get(timeout=0.2)
                except queue.Empty:
                    continue
                if channel == "stdout" and line:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if event.get("event") == "stopped":
                        stopped = True
                elif channel == "stderr" and line:
                    print(f"stderr={line[:240]}")
            pid_deadline = time.monotonic() + 3
            while time.monotonic() < pid_deadline and _pid_alive(pid):
                time.sleep(0.1)
            if exit_code != 0 or not stopped or process.poll() is None or _pid_alive(pid):
                raise AssertionError(
                    f"Sidecar shutdown verification failed: launcher_exit={exit_code}, stopped={stopped}, sidecar_alive={_pid_alive(pid)}"
                )
            print(f"SIDECAR_TERMINATED pid={pid} exit={exit_code} stopped_event=ok")
            return 0
        finally:
            if process.poll() is None:
                if sidecar_pid is not None and _pid_alive(sidecar_pid):
                    try:
                        os.kill(sidecar_pid, signal.SIGTERM)
                    except OSError:
                        pass
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
