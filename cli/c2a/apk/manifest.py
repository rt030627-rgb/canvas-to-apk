"""Validated Android manifest values for the P1-4 repacker."""

from __future__ import annotations

import re

from ..errors import C2AError
from .axml import patch_manifest as _patch_axml

PACKAGE_RE = re.compile(r"^app\.c2a\.[a-z][a-z0-9]{9}$")


def validate_package(package: str) -> str:
    if not isinstance(package, str) or not PACKAGE_RE.fullmatch(package):
        raise C2AError(
            "E0109",
            f"Invalid package format: {package!r}",
            "Use app.c2a. + 10 lowercase letters or digits (starting with a lowercase letter).",
        )
    return package


def validate_app_name(name: str) -> str:
    if not isinstance(name, str) or not 1 <= len(name) <= 40 or any(ch in name for ch in "\r\n\x00"):
        raise C2AError("E0108", "The app name must be 1–40 characters without line breaks.", "Check the --name value.")
    return name


def patch(
    data: bytes,
    *,
    package: str | None = None,
    name: str | None = None,
    version_code: int | None = None,
    version_name: str | None = None,
    orientation: str | int | None = None,
    allow_backup: bool | None = None,
) -> bytes:
    """Patch contract values and rebase app-id-scoped permission/authority names."""
    if package is not None:
        validate_package(package)
    if name is not None:
        validate_app_name(name)
    if version_code is not None and (
        isinstance(version_code, bool) or not isinstance(version_code, int) or not 1 <= version_code <= 0x7FFFFFFF
    ):
        raise C2AError("E0108", f"Invalid versionCode: {version_code!r}", "Use a 32-bit integer of at least 1.")
    if version_name is not None and (
        not isinstance(version_name, str) or not version_name or "\x00" in version_name
    ):
        raise C2AError("E0108", "versionName must be a non-empty string.", "Check the --version-name value.")
    if allow_backup is not None and not isinstance(allow_backup, bool):
        raise C2AError("E0108", "allowBackup must be a bool.", "Use true or false.")
    return _patch_axml(
        data,
        package=package,
        name=name,
        version_code=version_code,
        version_name=version_name,
        orientation=orientation,
        allow_backup=allow_backup,
    )
