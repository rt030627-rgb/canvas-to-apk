from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAIN_ACTIVITY = ROOT / "shell/app/src/main/java/app/c2a/k3f9x2m8q1/MainActivity.kt"
BACK_SCRIPT_RE = re.compile(r'(?m)^internal const val BACK_HANDLER_SCRIPT = """(.*?)"""', re.DOTALL)


@pytest.mark.parametrize(
    ("handler_mode", "dialog_open", "expected_result", "expected_close_count"),
    [
        ("missing", True, True, 1),
        ("handled", True, True, 0),
        ("unhandled", True, True, 1),
        ("missing", False, False, 0),
    ],
)
def test_back_script_consumes_open_dialog_when_no_handler_handles_back(
    handler_mode: str,
    dialog_open: bool,
    expected_result: bool,
    expected_close_count: int,
) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to execute the Android back-handler script")

    source = MAIN_ACTIVITY.read_text(encoding="utf-8")
    match = BACK_SCRIPT_RE.search(source)
    assert match is not None, "MainActivity must define BACK_HANDLER_SCRIPT as a Kotlin raw string"
    script = match.group(1)
    harness = f"""
let handlerCalls = 0;
let closeCalls = 0;
global.window = {{}};
if ({json.dumps(handler_mode)} !== "missing") {{
  window.__c2a = {{ _back() {{ handlerCalls += 1; return {json.dumps(handler_mode == "handled")}; }} }};
}}
const dialog = {{ close() {{ closeCalls += 1; }} }};
global.document = {{ querySelector(selector) {{
  if (selector !== "dialog[open]") throw new Error(`unexpected selector: ${{selector}}`);
  return {json.dumps(dialog_open)} ? dialog : null;
}} }};
const result = eval({json.dumps(script)});
process.stdout.write(JSON.stringify({{ result, handlerCalls, closeCalls }}));
"""
    completed = subprocess.run([node, "-e", harness], capture_output=True, text=True, check=False)

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result == {
        "result": expected_result,
        "handlerCalls": 0 if handler_mode == "missing" else 1,
        "closeCalls": expected_close_count,
    }
