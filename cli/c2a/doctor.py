"""Environment and baked-template checks for ``c2a doctor``."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from PIL import ImageFont

from .apk.tools import find_java, find_tool, run_tool
from .errors import C2AError
from .paths import resource, template_apk, template_manifest
from .report import CheckResult


def _result(name: str, status: str, detail: str, code: str | None = None) -> CheckResult:
    return CheckResult(name=name, status=status, detail=detail, code=code)


def _version_text(command: Sequence[str]) -> tuple[int, str, str]:
    try:
        completed = run_tool(list(command), timeout=10)
        text = (completed.stdout + "\n" + completed.stderr).strip()
        return completed.returncode, text, ""
    except C2AError as exc:
        return 127, "", str(exc)


def _java_major(text: str) -> int | None:
    match = re.search(r'(?:version\s+)?["\']?(\d+)(?:\.(\d+))?', text, re.IGNORECASE)
    if not match:
        return None
    first = int(match.group(1))
    second = int(match.group(2) or 0)
    return second if first == 1 else first


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_templates(results: list[CheckResult]) -> None:
    try:
        apk = template_apk()
    except C2AError as exc:
        results.append(_result("template.apk", "error", exc.msg, exc.code))
        return
    results.append(_result("template.apk", "ok", str(apk)))
    try:
        manifest_path = template_manifest()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or "schema" not in manifest or "contract" not in manifest:
            raise ValueError("No schema or contract key in manifest.json")
        expected = manifest.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            raise ValueError("The sha256 value in manifest.json is incorrect.")
        actual = _sha256(apk)
        if actual.lower() != expected.lower():
            results.append(
                _result(
                    "template.sha256",
                    "error",
                    f"SHA-256 mismatch: manifest={expected.lower()}, actual={actual}",
                    "E0004",
                )
            )
        else:
            results.append(_result("template.sha256", "ok", actual))
        results.append(_result("template.manifest", "ok", str(manifest_path)))
    except C2AError as exc:
        results.append(_result("template.manifest", "error", exc.msg, exc.code))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        results.append(_result("template.manifest", "error", str(exc), "E0004"))


def collect_checks(*, fonts: bool = False) -> list[CheckResult]:
    results: list[CheckResult] = []

    py_version = sys.version_info
    if py_version >= (3, 11):
        results.append(_result("Python", "ok", f"{py_version.major}.{py_version.minor}.{py_version.micro}"))
    else:
        results.append(_result("Python", "error", "Python 3.11 or later is required.", "E0002"))

    for module_name, display in (("PIL", "Pillow"), ("cryptography", "cryptography")):
        try:
            module = importlib.import_module(module_name)
            version = getattr(module, "__version__", "Installed")
            results.append(_result(display, "ok", str(version)))
        except ImportError:
            results.append(_result(display, "error", f"The {display} package is not installed.", "E0005"))

    try:
        java_path = find_java()
    except C2AError:
        java_path = None
    java_code, java_output, java_error = (
        _version_text([java_path, "-version"]) if java_path else (127, "", "Java not installed")
    )
    if java_code != 127:
        major = _java_major(java_output)
        if major is not None and major >= 17:
            first_line = next((line.strip() for line in java_output.splitlines() if line.strip()), f"Java {major}")
            results.append(_result("Java", "ok", first_line))
        elif major is None:
            results.append(_result("Java", "error", f"Unable to parse version: {java_output or java_error}", "E0002"))
        else:
            results.append(_result("Java", "error", f"Java {major}; Java 17 or later is required", "E0002"))
    else:
        results.append(_result("Java", "error", "Java executable file not found", "E0001"))

    for tool, args in (("apksigner", ["--version"]), ("zipalign", ["-h"])):
        try:
            tool_path = find_tool(tool)
        except C2AError:
            results.append(_result(tool, "error", f"{tool} not found.", "E0001"))
            continue
        code, output, error = _version_text([tool_path, *args])
        if code == 127 or (code != 0 and tool != "zipalign"):
            results.append(_result(tool, "error", f"{tool}: execution failed: {output or error}", "E0001"))
        elif tool == "zipalign" and code != 0:
            results.append(_result(tool, "ok", "Executable file verified (the -h option is not supported in this version of Build Tools)"))
        else:
            detail = next((line.strip() for line in output.splitlines() if line.strip()), "Execution confirmed.")
            results.append(_result(tool, "ok", detail))

    for tool, args in (("aapt2", ["version"]), ("adb", ["version"]), ("esbuild", ["--version"])):
        try:
            tool_path = find_tool(tool) if tool == "aapt2" else shutil.which(tool)
        except C2AError:
            tool_path = None
        if not tool_path:
            results.append(_result(tool, "warn", f"{tool} not found."))
            continue
        code, output, error = _version_text([tool_path, *args])
        if code == 127 or code != 0:
            results.append(_result(tool, "warn", f"Could not execute {tool}: {output or error}"))
        else:
            detail = next((line.strip() for line in output.splitlines() if line.strip()), "Execution confirmed.")
            results.append(_result(tool, "ok", detail))

    _check_templates(results)

    fonts_dir = resource("icon", "fonts")
    required_fonts = {
        "NotoColorEmoji.ttf": 109,
        "NotoSansKR-Bold.ttf": 32,
        "DejaVuSans-Bold.ttf": 32,
    }
    required_licenses = (
        "LICENSE-NotoColorEmoji.txt",
        "LICENSE-NotoSansKR.txt",
        "LICENSE-DejaVu.txt",
    )
    missing: list[str] = []
    unusable: list[str] = []
    for filename, size in required_fonts.items():
        path = fonts_dir / filename
        if not path.is_file():
            missing.append(filename)
            continue
        try:
            ImageFont.truetype(str(path), size)
        except (OSError, ValueError) as exc:
            unusable.append(f"{filename} ({exc})")
    missing.extend(name for name in required_licenses if not (fonts_dir / name).is_file())
    if missing or unusable:
        details = []
        if missing:
            details.append("Missing " + ", ".join(missing))
        if unusable:
            details.append("read failed " + ", ".join(unusable))
        results.append(
            _result(
                "Font Manager",
                "error",
                f"Bundled fonts cannot be used ({'; '.join(details)})",
                "E0302",
            )
        )
    else:
        names = ", ".join(required_fonts)
        results.append(
            _result(
                "Font Manager",
                "ok",
                f"Verified fonts: {names}; {len(required_licenses)} licenses available" if fonts else "3 fonts and licenses available (details with --fonts)",
            )
        )

    android_home = os.environ.get("ANDROID_HOME")
    if android_home and Path(android_home).expanduser().is_dir():
        results.append(_result("ANDROID_HOME", "ok", str(Path(android_home).expanduser().resolve())))
    else:
        results.append(_result("ANDROID_HOME", "warn", "ANDROID_HOME is not set or the path does not exist."))
    return results


def exit_code_for(results: Sequence[CheckResult]) -> int:
    failures = [item for item in results if item.status == "error"]
    if not failures:
        return 0
    return max(C2AError(item.code or "E0001", item.detail).exit_code for item in failures)
