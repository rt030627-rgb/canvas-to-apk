"""Android Build Tools discovery and subprocess helpers."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..errors import C2AError
from ..paths import _apksigner_jar_near, java_candidates, tool_candidates


def find_tool(
    name: str,
    explicit: str | Path | None = None,
    *,
    include_managed: bool = True,
) -> str:
    """Find a system Android tool first, then its C2A_HOME managed copy."""
    if explicit is not None:
        candidate = Path(explicit).expanduser()
        if candidate.is_file():
            if name == "apksigner" and candidate.suffix.lower() in {".bat", ".cmd", ".sh"}:
                jar = _apksigner_jar_near(candidate)
                if jar is not None:
                    return str(jar)
            if candidate.suffix.lower() == ".jar" or os.name == "nt" or os.access(candidate, os.X_OK):
                return str(candidate)
        raise C2AError(
            "E0001",
            f"Could not execute Android tool: {candidate}",
            "Check the tool path or run c2a setup.",
        )
    candidates = tool_candidates(name, include_managed=include_managed)
    if candidates:
        return str(candidates[0])
    raise C2AError(
        "E0001",
        f"Android tool not found: {name}",
        "Check ANDROID_HOME/PATH or run c2a setup.",
    )


def find_java(*, include_managed: bool = True) -> str:
    """Find a Java 17+ executable, preferring system Java over managed JRE."""
    for candidate in java_candidates(include_managed=include_managed):
        try:
            result = subprocess.run(
                [str(candidate), "-version"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        text = result.stdout + "\n" + result.stderr
        match = re.search(r"(?:version\s+)?[\"']?(\d+)(?:\.(\d+))?", text, re.IGNORECASE)
        if result.returncode == 0 and match:
            first = int(match.group(1))
            major = int(match.group(2) or 0) if first == 1 else first
            if major >= 17:
                return str(candidate)
    raise C2AError(
        "E0001",
        "Java executable not found.",
        "Install Java 17 or later, or run c2a setup.",
    )


def _prepare_command(
    command: list[str],
    *,
    is_windows: bool | None = None,
    env: dict[str, str] | None = None,
) -> list[str]:
    if not command:
        raise ValueError("The Android tool command is empty.")
    windows = os.name == "nt" if is_windows is None else is_windows
    target = Path(command[0])
    suffix = target.suffix.lower()
    if suffix == ".jar":
        return [find_java(), "-jar", str(target), *command[1:]]
    if windows and suffix in {".bat", ".cmd"}:
        if target.stem.casefold() == "apksigner":
            jar = _apksigner_jar_near(target) if target.is_file() else None
            if jar is not None:
                return [find_java(), "-jar", str(jar), *command[1:]]
        if env is None:
            raise ValueError("Windows batch execution requires an isolated environment.")
        if any('"' in argument for argument in command):
            raise ValueError("Windows batch arguments cannot contain double quotes.")
        env["C2A_BATCH_TARGET"] = str(target)
        batch_parts = ['"%C2A_BATCH_TARGET%"']
        for index, argument in enumerate(command[1:]):
            variable = f"C2A_BATCH_ARG_{index:03d}"
            env[variable] = argument
            batch_parts.append(f'"%{variable}%"')
        batch_command = " ".join(batch_parts)
        return ["cmd.exe", "/d", "/s", "/c", f'"{batch_command}"']
    return list(command)


@dataclass(frozen=True)
class ToolOutput:
    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str


def run_tool(command: list[str], *, timeout: int = 120) -> ToolOutput:
    child_env = os.environ.copy()
    prepared = _prepare_command(command, env=child_env)
    try:
        result = subprocess.run(
            prepared, check=False, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            env=child_env if prepared[0].casefold() == "cmd.exe" else None,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise C2AError(
            "E0001",
            f"Execution failed for Android tool {Path(prepared[0]).name}: {exc}",
            "Check the Android SDK tools and Java runtime environment.",
        ) from exc
    return ToolOutput(tuple(prepared), result.returncode, result.stdout, result.stderr)
