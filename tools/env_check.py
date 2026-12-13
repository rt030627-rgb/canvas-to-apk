#!/usr/bin/env python3
"""Check the local tools required by the c2a build workflow."""
from __future__ import annotations

import importlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME") or (Path.home() / "Android" / "Sdk"))
BUILD_TOOLS = SDK / "build-tools" / "36.0.0"


def find_command(name: str, *fallbacks: Path) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def run_version(label: str, command: list[str], required: bool = True, success_codes: tuple[int, ...] = (0,)) -> bool:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        status = "NG" if required else "--"
        print(f"[{status}] {label}: {exc}")
        return not required
    output = (result.stdout + "\n" + result.stderr).strip()
    first_line = next((line.strip() for line in output.splitlines() if line.strip()), "(no version output)")
    if label == "zipalign -h" and "Usage: zipalign" in output:
        print(f"[OK] {label}: executable present; usage printed (build-tools 36.0.0 reports -h as unknown, exit={result.returncode})")
        return True
    if result.returncode in success_codes:
        print(f"[OK] {label}: {first_line}")
        return True
    status = "NG" if required else "--"
    print(f"[{status}] {label}: exit={result.returncode}; {first_line}")
    return not required


def check_module(module_name: str, label: str) -> bool:
    try:
        module = importlib.import_module(module_name)
        version = getattr(module, "__version__", "installed")
        print(f"[OK] {label}: {version}")
        return True
    except ImportError as exc:
        print(f"[NG] {label}: {exc}")
        return False


def main() -> int:
    failures = 0
    java = find_command("java")
    if java:
        ok = run_version("java -version (JDK 17)", [java, "-version"])
        if ok:
            version_output = subprocess.run([java, "-version"], capture_output=True, text=True, check=False).stderr
            match = re.search(r'version "(\d+)', version_output)
            if not match or int(match.group(1)) != 17:
                print("[NG] java major version must be exactly 17")
                ok = False
        failures += not ok
    else:
        print("[NG] java -version: command not found")
        failures += 1

    adb = find_command("adb", SDK / "platform-tools" / "adb")
    if adb:
        failures += not run_version("adb version", [adb, "version"])
    else:
        print("[NG] adb version: command not found")
        failures += 1

    for name, args, fallback in (
        ("apksigner", ["--version"], BUILD_TOOLS / "apksigner"),
        ("zipalign", ["-h"], BUILD_TOOLS / "zipalign"),
        ("aapt2", ["version"], BUILD_TOOLS / "aapt2"),
    ):
        executable = find_command(name, fallback)
        if executable:
            accepted = (0, 1, 2) if name == "zipalign" else (0,)
            failures += not run_version(f"{name} {' '.join(args)}", [executable, *args], success_codes=accepted)
        else:
            print(f"[NG] {name}: not found under PATH or {BUILD_TOOLS}")
            failures += 1

    failures += not run_version("python -V", [sys.executable, "-V"])
    failures += not check_module("PIL", "Pillow (PIL)")
    failures += not check_module("cryptography", "cryptography")

    esbuild = find_command("esbuild")
    if esbuild:
        run_version("esbuild --version", [esbuild, "--version"], required=False)
    else:
        print("[--] esbuild --version: not installed (not required in P0-0)")

    template = ROOT / "template.apk"
    if template.is_file():
        print(f"[OK] template.apk: {template}")
    else:
        print("[--] template.apk: not present (template bake is a later phase)")

    if failures:
        print(f"[NG] environment check failed: {failures} required check(s)")
        return 2
    print("[OK] environment check complete: 0 required failures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
