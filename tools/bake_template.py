#!/usr/bin/env python3
"""Build an unsigned c2a template APK and record its observed ZIP contract."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
APK_OUTPUT = ROOT / "shell/app/build/outputs/apk/release/app-release-unsigned.apk"
TEMPLATE_DIR = ROOT / "template"
TEMPLATE_APK = TEMPLATE_DIR / "template.apk"
MANIFEST_JSON = TEMPLATE_DIR / "manifest.json"
ANDROID_BUILD_TOOLS = "36.0.0"
MAIN_ACTIVITY_TOKEN = "app/c2a/k3f9x2m8q1/MainActivity"
DENSITIES = ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")
REQUIRED_ENTRIES = (
    "AndroidManifest.xml",
    "resources.arsc",
    "assets/index.html",
    "assets/c2a_config.json",
    "res/mipmap-anydpi-v26/ic_launcher.xml",
)
SIGNATURE_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")


class TemplateError(Exception):
    """A template build or layout contract error."""


def _sdk_dir() -> Path:
    candidates: list[str] = []
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(key):
            candidates.append(os.environ[key])
    local_properties = ROOT / "shell/local.properties"
    if local_properties.is_file():
        for line in local_properties.read_text(encoding="utf-8").splitlines():
            if line.startswith("sdk.dir="):
                candidates.append(line.partition("=")[2].replace("\\:", ":").replace("\\\\", "\\"))
    candidates.extend((str(Path.home() / "Android/Sdk"), "/opt/android-sdk", "/usr/local/android-sdk"))
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.is_dir():
            return path
    raise TemplateError("Android SDK not found; set ANDROID_HOME or shell/local.properties")


def _aapt2() -> Path:
    path = _sdk_dir() / "build-tools" / ANDROID_BUILD_TOOLS / "aapt2"
    if not path.is_file():
        raise TemplateError(f"aapt2 not found: {path}")
    return path


def _package_from_apk(apk: Path) -> str:
    result = subprocess.run(
        [str(_aapt2()), "dump", "badging", str(apk)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise TemplateError(f"aapt2 dump badging failed: {result.stderr.strip()}")
    match = re.search(r"^package: name='([^']+)'", result.stdout, re.MULTILINE)
    if not match:
        raise TemplateError("E0405: package name not observable in AndroidManifest.xml")
    return match.group(1)


def _local_data_offset(apk: Path, info: zipfile.ZipInfo) -> int:
    with apk.open("rb") as stream:
        stream.seek(info.header_offset)
        header = stream.read(30)
    if len(header) != 30 or struct.unpack_from("<I", header)[0] != 0x04034B50:
        raise TemplateError(f"E0405: invalid local ZIP header for {info.filename}")
    filename_length, extra_length = struct.unpack_from("<HH", header, 26)
    return info.header_offset + 30 + filename_length + extra_length


def _entry_method(info: zipfile.ZipInfo) -> str:
    return {zipfile.ZIP_STORED: "stored", zipfile.ZIP_DEFLATED: "deflate"}.get(
        info.compress_type, f"method-{info.compress_type}"
    )


def _entry_manifest(apk: Path) -> list[dict[str, Any]]:
    with zipfile.ZipFile(apk, "r") as archive:
        result: list[dict[str, Any]] = []
        for info in archive.infolist():
            offset = _local_data_offset(apk, info)
            entry: dict[str, Any] = {
                "name": info.filename,
                "method": _entry_method(info),
                "size": info.file_size,
                "csize": info.compress_size,
                "offset": offset,
            }
            if info.filename == "resources.arsc":
                entry["align4"] = offset % 4 == 0
            result.append(entry)
        return result


def signature_residue(apk: Path) -> list[str]:
    """List recognized v1 signature artifacts in META-INF."""
    with zipfile.ZipFile(apk, "r") as archive:
        found = []
        for name in archive.namelist():
            normalized = name.replace("\\", "/")
            if not normalized.upper().startswith("META-INF/"):
                continue
            basename = normalized.rsplit("/", 1)[-1].upper()
            if basename == "MANIFEST.MF" or basename.endswith(SIGNATURE_SUFFIXES):
                found.append(name)
        return found


def has_v2_v3_signing_block(apk: Path) -> bool:
    """Detect the APK Signature Scheme block immediately before the ZIP central directory."""
    with zipfile.ZipFile(apk, "r") as archive:
        cd_offset = archive.start_dir
    if cd_offset < 24:
        return False
    with apk.open("rb") as stream:
        stream.seek(cd_offset - 24)
        footer = stream.read(24)
    return len(footer) == 24 and footer[8:] == b"APK Sig Block 42"


def _remove_signature_residue(source: Path, destination: Path) -> list[str]:
    residue = signature_residue(source)
    if not residue:
        shutil.copyfile(source, destination)
        return []
    with zipfile.ZipFile(source, "r") as src, zipfile.ZipFile(destination, "w") as dst:
        dst.comment = src.comment
        for info in src.infolist():
            normalized = info.filename.replace("\\", "/")
            basename = normalized.rsplit("/", 1)[-1].upper()
            is_signature = normalized.upper().startswith("META-INF/") and (
                basename == "MANIFEST.MF" or basename.endswith(SIGNATURE_SUFFIXES)
            )
            if not is_signature:
                dst.writestr(info, src.read(info.filename), compress_type=info.compress_type)
    return residue


def inspect_contract(apk: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Return observed APK entries, observed contract, and E0405 layout errors."""
    with zipfile.ZipFile(apk, "r") as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        name_set = set(names)
        problems: list[str] = []
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            problems.append(f"duplicate ZIP entries: {', '.join(duplicates)}")
        for name in REQUIRED_ENTRIES:
            if name not in name_set:
                problems.append(f"missing required entry: {name}")
        icon_legacy = [f"res/mipmap-{density}-v4/ic_launcher.png" for density in DENSITIES]
        icon_foreground = [f"res/mipmap-{density}-v4/ic_launcher_foreground.png" for density in DENSITIES]
        icon_background = [f"res/mipmap-{density}-v4/ic_launcher_background.png" for density in DENSITIES]
        for label, expected in (
            ("legacy", icon_legacy),
            ("foreground", icon_foreground),
            ("background", icon_background),
        ):
            missing = [name for name in expected if name not in name_set]
            if missing:
                problems.append(f"missing {label} launcher icons: {', '.join(missing)}")
        dex_names = sorted(name for name in names if re.fullmatch(r"classes(?:\d+)?\.dex", name))
        if not dex_names:
            problems.append("missing classes*.dex entries")
        dex_matches = [name for name in dex_names if MAIN_ACTIVITY_TOKEN.encode("utf-8") in archive.read(name)]
        if not dex_matches:
            problems.append(f"MainActivity token absent from DEX: {MAIN_ACTIVITY_TOKEN}")

    package = _package_from_apk(apk)
    contract: dict[str, Any] = {
        "manifest": "AndroidManifest.xml",
        "assetsEntry": "assets/index.html",
        "configEntry": "assets/c2a_config.json",
        "adaptiveXml": "res/mipmap-anydpi-v26/ic_launcher.xml",
        "iconForeground": [name for name in icon_foreground if name in name_set],
        "iconBackground": [name for name in icon_background if name in name_set],
        "iconLegacy": [name for name in icon_legacy if name in name_set],
        "dexContains": [MAIN_ACTIVITY_TOKEN] if dex_matches else [],
    }
    return _entry_manifest(apk), {"packageTemplate": package, **contract}, problems


def _arsc_status(apk: Path) -> tuple[bool, bool, int | None]:
    with zipfile.ZipFile(apk, "r") as archive:
        infos = [info for info in archive.infolist() if info.filename == "resources.arsc"]
        if len(infos) != 1:
            return False, False, None
        info = infos[0]
        offset = _local_data_offset(apk, info)
        return info.compress_type == zipfile.ZIP_STORED, offset % 4 == 0, offset


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    wrapper = ROOT / "shell/gradlew"
    if not wrapper.is_file():
        print(f"Gradle wrapper not found: {wrapper}", file=sys.stderr)
        return 3
    try:
        result = subprocess.run(
            ["./shell/gradlew", "-p", "shell", ":app:assembleRelease"],
            cwd=ROOT,
            check=False,
        )
    except OSError as exc:
        print(f"Gradle launch failed: {exc}", file=sys.stderr)
        return 3
    if result.returncode:
        return 3
    if not APK_OUTPUT.is_file():
        print(f"Release APK not found: {APK_OUTPUT}", file=sys.stderr)
        return 3

    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    temp_apk = TEMPLATE_DIR / ".template.apk.tmp"
    temp_json = TEMPLATE_DIR / ".manifest.json.tmp"
    try:
        removed = _remove_signature_residue(APK_OUTPUT, temp_apk)
        if signature_residue(temp_apk) or has_v2_v3_signing_block(temp_apk):
            raise TemplateError("template still contains APK signing material")
        stored, aligned, arsc_offset = _arsc_status(temp_apk)
        if not stored:
            raise TemplateError("E0404: resources.arsc is not STORED")
        if not aligned:
            raise TemplateError(f"E0404: resources.arsc data offset is not 4-byte aligned (offset={arsc_offset})")
        entries, contract, layout_errors = inspect_contract(temp_apk)
        if layout_errors:
            raise TemplateError("E0405: " + "; ".join(layout_errors))
        size = temp_apk.stat().st_size
        manifest: dict[str, Any] = {
            "schema": 1,
            "builtAt": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
            "sha256": _sha256(temp_apk),
            "bytes": size,
            "packageTemplate": contract.pop("packageTemplate"),
            "entries": entries,
            "contract": contract,
        }
        temp_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp_apk, TEMPLATE_APK)
        os.replace(temp_json, MANIFEST_JSON)
    except (OSError, zipfile.BadZipFile, TemplateError) as exc:
        temp_apk.unlink(missing_ok=True)
        temp_json.unlink(missing_ok=True)
        print(f"FAIL {exc}", file=sys.stderr)
        return 3

    print(f"Template APK: {TEMPLATE_APK.relative_to(ROOT)} ({size} bytes)")
    print(f"Manifest: {MANIFEST_JSON.relative_to(ROOT)}")
    print(f"Removed signature residue: {len(removed)} {removed}")
    print(f"E0404 resources.arsc: STORED, data offset={arsc_offset}, align4={aligned}")
    print(f"E0405 ZIP entry layout: OK (15 launcher PNGs, AndroidManifest.xml, {len([e for e in entries if e['name'].endswith('.dex')])} DEX file(s))")
    print(f"packageTemplate: {manifest['packageTemplate']}")
    print(f"sha256: {manifest['sha256']}")
    print("APK signing material: absent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
