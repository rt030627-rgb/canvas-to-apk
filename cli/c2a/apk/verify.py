"""APK signature, package metadata, and certificate verification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..errors import C2AError
from .tools import find_tool, run_tool

_PACKAGE_RE = re.compile(
    r"^package:\s+name='([^']+)'\s+versionCode='([^']*)'\s+versionName='(.*?)'(?=\s+(?:platformBuildVersionName|platformBuildVersionCode|compileSdkVersion|compileSdkVersionCodename)=|$)",
    re.MULTILINE,
)
_CERT_RE = re.compile(r"Signer #\d+ certificate SHA-256 digest:\s*([0-9a-fA-F]+)")
_SCHEME_RE = re.compile(r"Verified using v([23]) scheme \(APK Signature Scheme v[23]\):\s*(true|false)", re.IGNORECASE)


@dataclass(frozen=True)
class ApkVerification:
    path: Path
    package: str
    version_code: str
    version_name: str
    v2: bool
    v3: bool
    certificate_sha256: tuple[str, ...]
    signature_output: str
    badging_output: str


def verify_apk(
    apk: str | Path,
    *,
    apksigner: str | Path | None = None,
    aapt2: str | Path | None = None,
    require_v2: bool = True,
    require_v3: bool = True,
) -> ApkVerification:
    path = Path(apk)
    if not path.is_file():
        raise C2AError("E0506", f"The APK to verify does not exist: {path}", "Check the signed output path.")
    signer = find_tool("apksigner", apksigner)
    signer_result = run_tool([signer, "verify", "--print-certs", "-v", str(path)])
    signature_output = (signer_result.stdout + "\n" + signer_result.stderr).strip()
    if signer_result.returncode != 0:
        raise C2AError("E0506", f"apksigner verification failed: {signature_output[-1600:]}", "Check the APK signing step and file integrity.")
    schemes = {int(version): match.lower() == "true" for version, match in _SCHEME_RE.findall(signature_output)}
    v2 = schemes.get(2, False)
    v3 = schemes.get(3, False)
    if (require_v2 and not v2) or (require_v3 and not v3):
        raise C2AError("E0506", f"APK signature schemes do not meet requirements (v2={v2}, v3={v3})", "P1-4 requires v2 and v3 signatures.")

    aapt = find_tool("aapt2", aapt2)
    badging_result = run_tool([aapt, "dump", "badging", str(path)])
    badging_output = (badging_result.stdout + "\n" + badging_result.stderr).strip()
    if badging_result.returncode != 0:
        raise C2AError("E0506", f"APK metadata aapt2 dump badging failed: {badging_output[-1600:]}", "Check the binary manifest and resource table.")
    match = _PACKAGE_RE.search(badging_output)
    if not match:
        raise C2AError("E0506", "Could not find package/version in the aapt2 dump badging output.", "Check the package and version attributes in the APK manifest.")
    certificates = tuple(value.lower() for value in _CERT_RE.findall(signature_output))
    return ApkVerification(
        path=path,
        package=match.group(1),
        version_code=match.group(2),
        version_name=match.group(3),
        v2=v2,
        v3=v3,
        certificate_sha256=certificates,
        signature_output=signature_output,
        badging_output=badging_output,
    )
