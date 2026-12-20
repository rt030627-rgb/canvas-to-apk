import io
import queue
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "desktop" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import common_smoke
import smoke_sidecar
import smoke_sidecar_setup


def _pumped(helper) -> list[tuple[str, str | None]]:
    messages: queue.Queue[tuple[str, str | None]] = queue.Queue()
    helper("stdout", io.StringIO("first\r\nsecond\nthird\r"), messages)
    return [messages.get_nowait() for _ in range(4)]


def test_stream_pump_preserves_lines_and_strips_all_line_endings() -> None:
    expected = [
        ("stdout", "first"),
        ("stdout", "second"),
        ("stdout", "third"),
        ("stdout", None),
    ]

    assert _pumped(common_smoke.pump) == expected
    assert _pumped(smoke_sidecar._pump) == expected
    assert _pumped(smoke_sidecar_setup.pump) == expected


def test_launcher_child_and_pid_helpers_handle_current_and_child_processes() -> None:
    current_pid = __import__("os").getpid()
    assert common_smoke.is_launcher_child(current_pid, current_pid)
    assert smoke_sidecar._is_launcher_child(current_pid, current_pid)
    assert smoke_sidecar_setup.is_launcher_child(current_pid, current_pid)
    assert common_smoke.pid_alive(current_pid)
    assert smoke_sidecar._pid_alive(current_pid)
    assert smoke_sidecar_setup.pid_alive(current_pid)

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        assert common_smoke.is_launcher_child(child.pid, current_pid)
        assert smoke_sidecar._is_launcher_child(child.pid, current_pid)
        assert smoke_sidecar_setup.is_launcher_child(child.pid, current_pid)
        assert common_smoke.pid_alive(child.pid)
        assert smoke_sidecar._pid_alive(child.pid)
        assert smoke_sidecar_setup.pid_alive(child.pid)
    finally:
        child.terminate()
        child.wait(timeout=5)

    missing_pid = child.pid
    assert not common_smoke.pid_alive(missing_pid)
    assert not smoke_sidecar._pid_alive(missing_pid)
    assert not smoke_sidecar_setup.pid_alive(missing_pid)
