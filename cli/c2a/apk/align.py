"""External verification of APK ZIP data alignment."""

from __future__ import annotations

from pathlib import Path

from ..errors import C2AError
from .tools import find_tool, run_tool


def verify_alignment(apk: str | Path, *, align: int = 4, zipalign: str | Path | None = None) -> str:
    path = Path(apk)
    if not path.is_file():
        raise C2AError("E0407", f"The APK to check alignment does not exist: {path}", "Check the ZIP writer output path.")
    executable = find_tool("zipalign", zipalign)
    result = run_tool([executable, "-c", "-v", str(align), str(path)])
    output = (result.stdout + "\n" + result.stderr).strip()
    if result.returncode != 0:
        raise C2AError("E0407", f"zipalign alignment validation failed: {output[-1600:]}", "Check 4-byte alignment of STORED entries.")
    return output
