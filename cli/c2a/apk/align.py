"""External verification of APK ZIP data alignment."""

from __future__ import annotations

from pathlib import Path

from ..errors import C2AError
from .tools import find_tool, run_tool


def verify_alignment(apk: str | Path, *, align: int = 4, zipalign: str | Path | None = None) -> str:
    path = Path(apk)
    if not path.is_file():
        raise C2AError("E0407", f"정렬 검증 대상 APK가 없습니다: {path}", "ZIP writer 출력 경로를 확인하세요")
    executable = find_tool("zipalign", zipalign)
    result = run_tool([executable, "-c", "-v", str(align), str(path)])
    output = (result.stdout + "\n" + result.stderr).strip()
    if result.returncode != 0:
        raise C2AError("E0407", f"zipalign 정렬 검증 실패: {output[-1600:]}", "STORED 엔트리의 4바이트 정렬을 확인하세요")
    return output
