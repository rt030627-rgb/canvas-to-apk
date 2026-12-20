"""Shared helpers for desktop sidecar smoke scripts."""
from __future__ import annotations

import os
from pathlib import Path


def pump(name: str, stream, messages) -> None:
    for line in stream:
        messages.put((name, line.rstrip("\r\n")))
    messages.put((name, None))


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
