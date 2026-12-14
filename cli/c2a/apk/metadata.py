"""Read APK metadata from aapt2 badging and the packaged binary manifest."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from ..errors import C2AError
from .axml import read_manifest_values
from .tools import find_tool, run_tool

_PACKAGE_RE = re.compile(
    r"^package:\s+name='([^']+)'\s+versionCode='([^']*)'\s+versionName='(.*?)'(?=\s+(?:platformBuildVersionName|platformBuildVersionCode|compileSdkVersion|compileSdkVersionCodename)=|$)",
    re.MULTILINE,
)
_PERMISSION_RE = re.compile(
    r"^uses-permission:\s+name='([^']+)'(?:\s+maxSdkVersion='(\d+)')?",
    re.MULTILINE,
)
_MIN_SDK_RE = re.compile(r"^minSdkVersion:'(\d+)'", re.MULTILINE)
_TARGET_SDK_RE = re.compile(r"^targetSdkVersion:'(\d+)'", re.MULTILINE)


def parse_badging(output: str) -> dict[str, Any]:
    """Parse package, version, SDK levels, and every permission printed by badging."""
    package = _PACKAGE_RE.search(output)
    if package is None:
        raise ValueError("aapt2 dump badging has no package/version entries.")
    permissions = [
        {"name": name, "maxSdkVersion": int(max_sdk) if max_sdk else None}
        for name, max_sdk in _PERMISSION_RE.findall(output)
    ]
    min_sdk = _MIN_SDK_RE.search(output)
    target_sdk = _TARGET_SDK_RE.search(output)
    return {
        "package": package.group(1),
        "versionCode": int(package.group(2)),
        "versionName": package.group(3),
        "minSdk": int(min_sdk.group(1)) if min_sdk else None,
        "targetSdk": int(target_sdk.group(1)) if target_sdk else None,
        "permissions": permissions,
    }


def read_allow_backup(apk_path: str | Path) -> bool:
    """Read android:allowBackup from the APK's final AndroidManifest.xml."""
    with zipfile.ZipFile(apk_path) as archive:
        values = read_manifest_values(archive.read("AndroidManifest.xml"))
    value = values.get("allowBackup")
    if not isinstance(value, bool):
        raise C2AError("E0506", "The final APK manifest has no boolean allowBackup value.", "Check the binary AndroidManifest.xml.")
    return value


def read_apk_metadata(apk_path: str | Path) -> dict[str, Any]:
    """Return metadata as reported by aapt2 plus the final manifest backup flag."""
    path = Path(apk_path)
    tool = find_tool("aapt2")
    result = run_tool([tool, "dump", "badging", str(path)])
    output = (result.stdout + "\n" + result.stderr).strip()
    if result.returncode != 0:
        raise ValueError(f"aapt2 dump badging failed: {output[-800:]}")
    metadata = parse_badging(output)
    metadata["allowBackup"] = read_allow_backup(path)
    return metadata
