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
            f"패키지 형식이 올바르지 않습니다: {package!r}",
            "app.c2a. + 소문자 또는 숫자 10자(첫 글자는 소문자)를 사용하세요",
        )
    return package


def validate_app_name(name: str) -> str:
    if not isinstance(name, str) or not 1 <= len(name) <= 40 or any(ch in name for ch in "\r\n\x00"):
        raise C2AError("E0108", "앱 이름은 줄바꿈 없이 1~40자여야 합니다", "--name 값을 확인하세요")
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
        raise C2AError("E0108", f"versionCode 값이 올바르지 않습니다: {version_code!r}", "1 이상의 32-bit 정수를 사용하세요")
    if version_name is not None and (
        not isinstance(version_name, str) or not version_name or "\x00" in version_name
    ):
        raise C2AError("E0108", "versionName은 비어 있지 않은 문자열이어야 합니다", "--version-name 값을 확인하세요")
    if allow_backup is not None and not isinstance(allow_backup, bool):
        raise C2AError("E0108", "allowBackup은 bool이어야 합니다", "true 또는 false를 사용하세요")
    return _patch_axml(
        data,
        package=package,
        name=name,
        version_code=version_code,
        version_name=version_name,
        orientation=orientation,
        allow_backup=allow_backup,
    )
