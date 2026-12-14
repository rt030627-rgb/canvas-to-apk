"""Canonical package, repository, bundled-template, and tool paths."""

from __future__ import annotations

import os
import re
import shutil
import sys
from importlib.resources import files as _files
from pathlib import Path

from .errors import C2AError


def pkg_root() -> Path:
    """Return the installed package root (the editable source tree in P1)."""
    return Path(_files("c2a"))


def repo_root() -> Path:
    """Return the repository root for ``cli/c2a/paths.py``."""
    return Path(__file__).resolve().parents[2]


def resource(*parts: str) -> Path:
    """Return a path to a package-bundled asset, independent of cwd."""
    return pkg_root().joinpath(*parts)


def template_apk() -> Path:
    """Find the template APK: env override, checkout, then package data."""
    env = os.environ.get("C2A_TEMPLATE")
    candidates = [
        Path(env).expanduser() if env else None,
        repo_root() / "template" / "template.apk",
        resource("templates", "template.apk"),
    ]
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            return candidate.resolve()
    raise C2AError(
        "E0003",
        "No template APK available",
        "python tools/bake_template.py",
    )


def template_manifest() -> Path:
    """Find the contract manifest, preferring the APK's own sibling file."""
    env = os.environ.get("C2A_TEMPLATE_MANIFEST")
    try:
        apk_sibling = template_apk().parent / "manifest.json"
    except C2AError:
        apk_sibling = None
    candidates = [
        Path(env).expanduser() if env else None,
        apk_sibling,
        resource("templates", "manifest.json"),
    ]
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            return candidate.resolve()
    raise C2AError(
        "E0003",
        "Template manifest.json is missing",
        "python tools/bake_template.py",
    )


def managed_tools_root() -> Path:
    """Return the managed tool directory under the validated C2A_HOME."""
    # Lazy import avoids the state -> paths import cycle.
    from .state import home_dir

    return home_dir() / "tools"


def _windows(platform_name: str | None = None) -> bool:
    name = platform_name or sys.platform
    return name == "nt" or name.startswith("win")


def executable_names(name: str, *, platform_name: str | None = None) -> tuple[str, ...]:
    """Return native executable spellings, including Windows .exe files."""
    if name == "apksigner":
        if _windows(platform_name):
            return ("apksigner.jar", "apksigner.exe", "apksigner.bat", "apksigner")
        return ("apksigner.jar", "apksigner", "apksigner.sh")
    if name.lower().endswith((".jar", ".exe", ".bat", ".sh")):
        return (name,)
    if _windows(platform_name):
        return (f"{name}.exe", name)
    return (name,)


def _usable_tool(path: Path, *, platform_name: str | None = None) -> bool:
    return path.is_file() and (
        path.suffix.lower() == ".jar" or _windows(platform_name) or os.access(path, os.X_OK)
    )


def _unique_paths(paths: list[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = os.path.normcase(str(path.resolve()))
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _version_key(path: Path) -> tuple[int, ...]:
    parts = re.findall(r"\d+", path.name)
    return tuple(int(part) for part in parts) or (0,)


def _sdk_roots() -> list[Path]:
    roots: list[Path] = []
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(key)
        if value:
            candidate = Path(value).expanduser()
            if candidate.is_dir():
                roots.append(candidate)
    return _unique_paths(roots)


def _apksigner_jar_near(launcher: Path) -> Path | None:
    parent = launcher.parent
    candidates = (parent / "lib" / "apksigner.jar", parent / "apksigner.jar")
    return next((path for path in candidates if path.is_file()), None)


def system_tool_candidates(name: str, *, platform_name: str | None = None) -> list[Path]:
    """Find Android SDK / PATH tools before considering the managed install."""
    candidates: list[Path] = []
    names = executable_names(name, platform_name=platform_name)
    for sdk in _sdk_roots():
        build_tools = sdk / "build-tools"
        versions = sorted(
            (path for path in build_tools.glob("*") if path.is_dir()),
            key=_version_key,
            reverse=True,
        )
        for version in versions:
            if name == "apksigner":
                jar = version / "lib" / "apksigner.jar"
                if jar.is_file():
                    candidates.append(jar)
            for tool_name in names:
                path = version / tool_name
                if path.is_file():
                    candidates.append(path)
    for tool_name in names:
        if tool_name.endswith(".jar"):
            continue
        found = shutil.which(tool_name)
        if found:
            launcher = Path(found)
            if name == "apksigner":
                jar = _apksigner_jar_near(launcher)
                if jar is not None:
                    candidates.append(jar)
            candidates.append(launcher)
    return [path for path in _unique_paths(candidates) if _usable_tool(path, platform_name=platform_name)]


def managed_tool_candidates(name: str, *, platform_name: str | None = None) -> list[Path]:
    """Find tools installed below C2A_HOME/tools, without using PATH."""
    root = managed_tools_root()
    build_roots = [
        root / "android-build-tools" / "36.0.0",
        root / "build-tools" / "36.0.0",
    ]
    names = executable_names(name, platform_name=platform_name)
    candidates: list[Path] = []
    for build_root in build_roots:
        for tool_name in names:
            path = build_root / tool_name
            if path.is_file():
                candidates.append(path)
        if name == "apksigner":
            jar = build_root / "lib" / "apksigner.jar"
            if jar.is_file():
                candidates.append(jar)
    return [path for path in _unique_paths(candidates) if _usable_tool(path, platform_name=platform_name)]


def tool_candidates(
    name: str,
    *,
    include_managed: bool = True,
    platform_name: str | None = None,
) -> list[Path]:
    """Return system candidates first and managed candidates second."""
    candidates = system_tool_candidates(name, platform_name=platform_name)
    if include_managed:
        candidates.extend(managed_tool_candidates(name, platform_name=platform_name))
    return _unique_paths(candidates)


def java_candidates(*, include_managed: bool = True, platform_name: str | None = None) -> list[Path]:
    """Find a system Java first, then the managed JRE's native executable."""
    names = ("java.exe", "java") if _windows(platform_name) else ("java",)
    candidates: list[Path] = []
    for name in names:
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if include_managed:
        for name in names:
            path = managed_tools_root() / "jre" / "bin" / name
            if path.is_file():
                candidates.append(path)
    return _unique_paths(candidates)
