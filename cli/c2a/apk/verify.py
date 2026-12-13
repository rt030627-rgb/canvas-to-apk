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
        raise C2AError("E0506", f"검증할 APK가 없습니다: {path}", "서명 출력 경로를 확인하세요")
    signer = find_tool("apksigner", apksigner)
    signer_result = run_tool([signer, "verify", "--print-certs", "-v", str(path)])
    signature_output = (signer_result.stdout + "\n" + signer_result.stderr).strip()
    if signer_result.returncode != 0:
        raise C2AError("E0506", f"apksigner 검증 실패: {signature_output[-1600:]}", "APK 서명 단계와 파일 무결성을 확인하세요")
    schemes = {int(version): match.lower() == "true" for version, match in _SCHEME_RE.findall(signature_output)}
    v2 = schemes.get(2, False)
    v3 = schemes.get(3, False)
    if (require_v2 and not v2) or (require_v3 and not v3):
        raise C2AError("E0506", f"APK 서명 스킴이 요구 조건을 충족하지 않습니다 (v2={v2}, v3={v3})", "P1-4는 v2와 v3 서명을 요구합니다")

    aapt = find_tool("aapt2", aapt2)
    badging_result = run_tool([aapt, "dump", "badging", str(path)])
    badging_output = (badging_result.stdout + "\n" + badging_result.stderr).strip()
    if badging_result.returncode != 0:
        raise C2AError("E0506", f"aapt2 dump badging 실패: {badging_output[-1600:]}", "바이너리 매니페스트와 리소스 테이블을 확인하세요")
    match = _PACKAGE_RE.search(badging_output)
    if not match:
        raise C2AError("E0506", "aapt2 dump badging 결과에서 package/version을 찾지 못했습니다", "APK 매니페스트의 package와 버전 속성을 확인하세요")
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
