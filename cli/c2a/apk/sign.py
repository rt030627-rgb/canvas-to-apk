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
        raise C2AError("E0502", f"The APK to sign does not exist: {source}", "Check the aligned unsigned APK path.")
    if not key.is_file():
        raise C2AError("E0502", f"PKCS#12 keystore does not exist: {key}", "Check the c2a signing-key generation step.")
    if not alias or not password or min_sdk < 24:
        raise C2AError("E0502", "The signing alias, password, or minSdk setting is invalid.", "Check the P1-4 contract (alias=c2a, minSdk=24).")
    if source.resolve() == target.resolve():
        raise C2AError("E0502", "The signed output must differ from the input APK.", "Sign the unsigned APK to a separate output file.")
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
        raise C2AError("E0502", f"apksigner signing failed: {detail[-1600:]}", "Check the PKCS12 key and signing-tool errors.")
    return target
