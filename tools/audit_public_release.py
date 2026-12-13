#!/usr/bin/env python3
"""Audit the files Git would track or expose as unignored release candidates."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_APKS = {
    Path("template/template.apk"),
    Path("cli/c2a/templates/template.apk"),
}
ALLOWED_LARGE_FILES = {
    Path("cli/c2a/icon/fonts/NotoColorEmoji.ttf"),
    Path("cli/c2a/icon/fonts/NotoSansKR-Bold.ttf"),
}
SENSITIVE_SUFFIXES = {".p12", ".pfx", ".jks", ".keystore", ".pem", ".key"}
SENSITIVE_NAMES = {"master.key", "id_rsa", "id_ed25519"}
PERSONAL_PATH_PATTERNS = [
    re.compile(r"/home/" + r"ubuntu(?:/|$)"),
    re.compile(r"/Users/[A-Za-z0-9._-]+(?:/|$)"),
    re.compile(r"[A-Za-z]:\\Users\\(?!Public\\|<you>\\|yourname\\|username\\)[^\\\s]+", re.IGNORECASE),
]
SECRET_PATTERNS = [
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{24,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token)\b"
        r"\s*[:=]\s*['\"][A-Za-z0-9_./+=-]{24,}['\"]"
    ),
]
IGNORE_PROBES = [
    "dist/public-audit-probe.whl",
    "build/public-audit-probe.bin",
    "desktop/src-tauri/target/release/public-audit-probe",
    "desktop/node_modules/public-audit-probe.js",
    "desktop/src-tauri/binaries/c2a-sidecar-public-audit-probe",
    "evidence/public-audit-probe.log",
    "out/public-audit-probe.apk",
    "shell/app/build/outputs/apk/public-audit-probe.apk",
    "keys/public-audit-probe.p12",
    "keys/public-audit-probe.keystore",
    "master.key",
]


def git_output(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def candidate_paths() -> list[Path]:
    raw = git_output("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    return sorted({Path(item.decode("utf-8", errors="surrogateescape")) for item in raw.split(b"\0") if item})


def inspect_path(path: Path) -> list[str]:
    problems: list[str] = []
    if path.name in SENSITIVE_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES:
        problems.append(f"sensitive signing/key file: {path.as_posix()}")
    if path.suffix.lower() == ".apk" and path not in ALLOWED_APKS:
        problems.append(f"non-template APK candidate: {path.as_posix()}")
    full_path = ROOT / path
    if not full_path.is_file():
        return problems
    if full_path.stat().st_size > 5 * 1024 * 1024 and path not in ALLOWED_LARGE_FILES:
        problems.append(f"unapproved file over 5 MiB: {path.as_posix()} ({full_path.stat().st_size} bytes)")
    data = full_path.read_bytes()
    if b"\0" in data:
        return problems
    text = data.decode("utf-8", errors="ignore")
    for pattern in PERSONAL_PATH_PATTERNS:
        if pattern.search(text):
            problems.append(f"hard-coded personal path ({pattern.pattern}): {path.as_posix()}")
            break
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            problems.append(f"credential/private-key pattern ({pattern.pattern}): {path.as_posix()}")
    return problems


def main() -> int:
    try:
        candidates = candidate_paths()
        tracked = git_output("ls-files", "--cached", "-z").split(b"\0")
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"AUDIT ERROR: {exc}", file=sys.stderr)
        return 2

    tracked_count = sum(bool(item) for item in tracked)
    problems = [problem for path in candidates for problem in inspect_path(path)]
    large_files = [
        f"{path.as_posix()} ({(ROOT / path).stat().st_size} bytes)"
        for path in candidates
        if (ROOT / path).is_file() and (ROOT / path).stat().st_size > 5 * 1024 * 1024
    ]
    failed_probes = []
    for probe in IGNORE_PROBES:
        result = subprocess.run(
            ["git", "check-ignore", "--quiet", "--", probe],
            cwd=ROOT,
            check=False,
        )
        if result.returncode != 0:
            failed_probes.append(probe)

    print(f"Repository: {ROOT}")
    print(f"Git index entries: {tracked_count}")
    print(f"Tracked or unignored candidate files: {len(candidates)}")
    print(f"Unapproved APKs, signing files, personal paths, or credential patterns: {len(problems)}")
    print(f"Large (>5 MiB) candidates: {len(large_files)}")
    for item in large_files:
        print(f"  LARGE (reviewed asset): {item}")
    print(f"Required ignore-rule probes passed: {len(IGNORE_PROBES) - len(failed_probes)}/{len(IGNORE_PROBES)}")
    for problem in problems:
        print(f"FAIL: {problem}")
    for path in failed_probes:
        print(f"FAIL: required path is not ignored: {path}")

    if problems or failed_probes:
        print("FAIL: public release audit failed")
        return 1
    print("PASS: public release audit passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
