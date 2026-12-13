"""APK signing wrapper enforcing the P1-4 v2/v3 signing contract."""

from __future__ import annotations

from pathlib import Path

from ..errors import C2AError
from .tools import find_tool, run_tool


def sign_apk(
    unsigned_apk: str | Path,
    output_apk: str | Path,
    keystore: str | Path,
    password: str,
    *,
    alias: str = "c2a",
    min_sdk: int = 24,
    apksigner: str | Path | None = None,
) -> Path:
    source = Path(unsigned_apk)
    target = Path(output_apk)
    key = Path(keystore)
    if not source.is_file():
        raise C2AError("E0502", f"서명할 APK가 없습니다: {source}", "정렬된 unsigned APK 경로를 확인하세요")
    if not key.is_file():
        raise C2AError("E0502", f"PKCS12 키 저장소가 없습니다: {key}", "c2a 서명 키 생성 단계를 확인하세요")
    if not alias or not password or min_sdk < 24:
        raise C2AError("E0502", "서명 alias, 비밀번호 또는 minSdk 설정이 올바르지 않습니다", "P1-4 계약(alias=c2a, minSdk=24)을 확인하세요")
    if source.resolve() == target.resolve():
        raise C2AError("E0502", "서명 출력은 입력 APK와 다른 파일이어야 합니다", "unsigned APK를 별도 출력 파일로 서명하세요")
    target.parent.mkdir(parents=True, exist_ok=True)
    executable = find_tool("apksigner", apksigner)
    command = [
        executable,
        "sign",
        "--ks",
        str(key),
        "--ks-type",
        "PKCS12",
        "--ks-key-alias",
        alias,
        "--ks-pass",
        f"pass:{password}",
        "--key-pass",
        f"pass:{password}",
        "--v1-signing-enabled",
        "false",
        "--v2-signing-enabled",
        "true",
        "--v3-signing-enabled",
        "true",
        "--min-sdk-version",
        str(min_sdk),
        "--out",
        str(target),
        str(source),
    ]
    result = run_tool(command, timeout=120)
    if result.returncode != 0 or not target.is_file():
        target.unlink(missing_ok=True)
        detail = (result.stdout + "\n" + result.stderr).strip()
        raise C2AError("E0502", f"apksigner 서명 실패: {detail[-1600:]}", "PKCS12 키와 서명 도구의 오류를 확인하세요")
    return target
