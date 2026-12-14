#!/usr/bin/env python3
"""Build the c2a Python runtime as a Tauri externalBin sidecar."""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BINARIES = REPO / "desktop" / "src-tauri" / "binaries"
ENTRY = REPO / "desktop" / "sidecar_entry.py"


def native_target() -> str:
    machine = platform.machine().lower()
    if sys.platform == "win32":
        return "x86_64-pc-windows-msvc" if machine in {"amd64", "x86_64"} else "aarch64-pc-windows-msvc"
    if sys.platform == "darwin":
        return "aarch64-apple-darwin" if machine in {"arm64", "aarch64"} else "x86_64-apple-darwin"
    if sys.platform.startswith("linux"):
        return "aarch64-unknown-linux-gnu" if machine in {"aarch64", "arm64"} else "x86_64-unknown-linux-gnu"
    raise SystemExit(f"Unsupported build host: {sys.platform}/{machine}")


def validate_native_target(target: str) -> None:
    host = native_target()
    if target != host:
        raise SystemExit(
            f"PyInstaller does not cross-compile: requested target {target}, current Python host {host}. "
            "Run this script on the target OS/architecture."
        )


def build(target: str) -> Path:
    validate_native_target(target)
    BINARIES.mkdir(parents=True, exist_ok=True)
    work = REPO / "desktop" / "build" / "pyinstaller" / target
    dist = REPO / "desktop" / "build" / "pyinstaller-dist" / target
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(dist, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    dist.mkdir(parents=True, exist_ok=True)

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "c2a-sidecar",
        "--distpath",
        str(dist),
        "--workpath",
        str(work),
        "--specpath",
        str(work),
        "--paths",
        str(REPO / "cli"),
        "--collect-all",
        "c2a",
        "--collect-all",
        "fastapi",
        "--collect-all",
        "starlette",
        "--collect-all",
        "uvicorn",
        "--collect-all",
        "multipart",
        "--collect-all",
        "PIL",
        "--collect-all",
        "cryptography",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        str(ENTRY),
    ]
    command.insert(-1, "--console")

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO / "cli"), env.get("PYTHONPATH", "")]))
    print(f"target={target}", flush=True)
    print(f"python={sys.executable} ({platform.python_version()})", flush=True)
    print("command=" + " ".join(command), flush=True)
    subprocess.run(command, cwd=REPO, env=env, check=True)

    built = dist / ("c2a-sidecar.exe" if "windows" in target else "c2a-sidecar")
    if not built.is_file():
        raise SystemExit(f"PyInstaller output was not found: {built}")
    suffix = ".exe" if "windows" in target else ""
    destination = BINARIES / f"c2a-sidecar-{target}{suffix}"
    shutil.copy2(built, destination)
    destination.chmod(0o755) if os.name != "nt" else None
    print(f"built={destination}", flush=True)
    print(f"bytes={destination.stat().st_size}", flush=True)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=native_target(), help="Tauri Rust target triple; must match the native build host")
    args = parser.parse_args()
    build(args.target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
