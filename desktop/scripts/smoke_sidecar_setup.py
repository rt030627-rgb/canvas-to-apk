#!/usr/bin/env python3
"""Exercise the desktop sidecar's actual UI setup endpoint under a temporary XDG home."""
from __future__ import annotations

import http.cookiejar
import json
import os
import queue
import re
import signal
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

REPO = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"


def pump(name: str, stream, messages: queue.Queue[tuple[str, str | None]]) -> None:
    for line in stream:
        messages.put((name, line.rstrip("\r\n")))
    messages.put((name, None))


def safe(value: str) -> str:
    return re.sub(r"([?&]t=)[^&\s]+", r"\1<redacted>", value)


def is_launcher_child(pid: int, launcher_pid: int) -> bool:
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


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    return Path(f"/proc/{pid}").exists()


def main() -> int:
    binary = REPO / "desktop" / "src-tauri" / "binaries" / f"c2a-sidecar-{TARGET}"
    if os.name == "nt":
        binary = binary.with_suffix(".exe")
    if not binary.is_file():
        raise SystemExit(f"사이드카 실행 파일이 없습니다: {binary}")

    temporary_root = Path.home() / ".local" / "share"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c2a-desktop-setup-smoke-", dir=temporary_root) as temporary:
        xdg_root = Path(temporary) / "xdg-data"
        expected_home = xdg_root / "c2a"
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
            threading.Thread(target=pump, args=(name, stream, messages), daemon=True).start()

        ready: dict[str, object] | None = None
        stopped = False
        sidecar_pid: int | None = None
        try:
            startup_deadline = time.monotonic() + 45
            while time.monotonic() < startup_deadline and ready is None:
                try:
                    channel, line = messages.get(timeout=0.5)
                except queue.Empty:
                    if process.poll() is not None:
                        break
                    continue
                if channel != "stdout" or not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("event") == "error":
                    raise RuntimeError("sidecar startup error: " + safe(str(event.get("error", "unknown"))))
                if event.get("event") == "ready":
                    ready = event
            if ready is None:
                raise TimeoutError(f"사이드카 준비 실패(exit={process.poll()})")

            pid = int(ready["pid"])
            sidecar_pid = pid
            api_port = int(ready["apiPort"])
            if not 1 <= api_port <= 65535:
                raise AssertionError(f"사이드카 API 포트가 유효 범위를 벗어났습니다: {api_port}")
            if not is_launcher_child(pid, process.pid):
                raise AssertionError(f"사이드카 PID가 실행 파일 자식이 아닙니다: launcher={process.pid}, sidecar={pid}")
            if Path(str(ready["c2aHome"])) != expected_home:
                raise AssertionError(f"사이드카 C2A_HOME 경로 불일치: expected={expected_home}")

            cookies = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
            ui_response = opener.open(str(ready["url"]), timeout=10)
            ui_body = ui_response.read()
            ui_base = urlunsplit((*urlsplit(ui_response.geturl())[:2], "", "", ""))
            if ui_response.status != 200 or b"c2a" not in ui_body.lower():
                raise AssertionError("인증 토큰 URL로 기존 c2a UI를 열지 못했습니다")

            setup_request = urllib.request.Request(
                f"{ui_base}/api/toolchain/setup",
                data=b"",
                headers={"Origin": ui_base},
                method="POST",
            )
            with opener.open(setup_request, timeout=15) as response:
                queued = json.loads(response.read().decode("utf-8"))
                if response.status != 202 or queued.get("status") not in {"queued", "running"}:
                    raise AssertionError(f"setup endpoint가 요청을 받지 않았습니다: {queued}")
            print(f"UI_SETUP_ACCEPTED pid={pid} setup_id={queued.get('id')} status={queued.get('status')}", flush=True)

            last_progress: tuple[object, object] | None = None
            setup_snapshot: dict[str, object] | None = None
            deadline = time.monotonic() + 900
            while time.monotonic() < deadline:
                with opener.open(f"{ui_base}/api/toolchain/status", timeout=15) as response:
                    snapshot = json.loads(response.read().decode("utf-8"))
                setup = snapshot.get("setup") or {}
                if setup.get("id") == queued.get("id"):
                    progress = (setup.get("progress"), setup.get("message"))
                    if progress != last_progress:
                        print(f"UI_SETUP_PROGRESS percent={progress[0]} message={progress[1]}", flush=True)
                        last_progress = progress
                    if setup.get("status") == "error":
                        raise RuntimeError(f"UI setup failed: {setup.get('error')} {setup.get('message')}")
                    if setup.get("status") == "done":
                        setup_snapshot = snapshot
                        break
                time.sleep(1)
            if setup_snapshot is None:
                raise TimeoutError("UI 도구 설치가 15분 안에 끝나지 않았습니다")

            toolchain = setup_snapshot.get("toolchain") or {}
            metadata = toolchain.get("metadata") or {}
            tools_root = expected_home / "tools"
            required_tool = tools_root / "android-build-tools" / "36.0.0" / ("aapt2.exe" if os.name == "nt" else "aapt2")
            if not toolchain.get("ready") or not tools_root.is_dir() or not required_tool.is_file():
                raise AssertionError(f"설치 후 도구 인식/저장이 확인되지 않았습니다: {toolchain}")
            if metadata.get("buildTools", {}).get("version") != "36.0.0":
                raise AssertionError(f"Build Tools metadata 확인 실패: {metadata}")
            print(f"XDG_TOOLS_INSTALLED path={tools_root} aapt2={required_tool.is_file()}", flush=True)
            print(f"TOOLCHAIN_REDISCOVERED ready={toolchain.get('ready')} source={toolchain.get('source')} build_tools={metadata.get('buildTools', {}).get('version')}", flush=True)

            with opener.open(f"{ui_base}/api/toolchain/status", timeout=15) as response:
                after = json.loads(response.read().decode("utf-8"))
            if not (after.get("toolchain") or {}).get("ready"):
                raise AssertionError("setup 후 재조회에서 toolchain ready가 false입니다")
            print("UI_STATUS_RECHECK_OK", flush=True)

            process.send_signal(signal.SIGTERM)
            exit_code = process.wait(timeout=20)
            drain_deadline = time.monotonic() + 3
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
            pid_deadline = time.monotonic() + 3
            while time.monotonic() < pid_deadline and pid_alive(pid):
                time.sleep(0.1)
            if exit_code != 0 or not stopped or process.poll() is None or pid_alive(pid):
                raise AssertionError(
                    f"사이드카 종료 검증 실패: launcher_exit={exit_code}, stopped={stopped}, sidecar_alive={pid_alive(pid)}"
                )
            print(f"SIDECAR_SETUP_TERMINATED pid={pid} exit={exit_code} stopped_event=ok", flush=True)
            return 0
        finally:
            if process.poll() is None:
                if sidecar_pid is not None and pid_alive(sidecar_pid):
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
