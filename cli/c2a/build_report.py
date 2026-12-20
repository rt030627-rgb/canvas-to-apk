"""Pure formatting helpers for build reports."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from .patch import PatchResult


def report_patches(result: PatchResult) -> list[str]:
    """Return the stable human-readable patch summary for a patched document."""
    transform = result.report["transform"]
    patches = ["viewport upserted", "c2a-base injected", "c2a-prelude injected"]
    if transform["react"].get("mode") == "inject":
        patches.append("react umd injected")
    mode = transform["importmap"].get("mode")
    if mode in {"created", "merged"}:
        patches.append(f"importmap {mode}")
    return patches


def build_report(
    *,
    build_id: str,
    engine: str | None,
    package: str,
    package_salt: str | None,
    started_at: str,
    timings: dict[str, int | None],
    raw: bytes,
    input_path: str,
    analysis: Any,
    patched: Any,
    warnings: list[dict[str, str]],
    icon_info: dict[str, Any],
    apk_info: dict[str, Any] | None,
    profile_id: str | None = None,
    metadata_info: dict[str, Any] | None = None,
    offline_report: dict[str, Any] | None = None,
    patches_fn: Callable[[Any], list[str]] = report_patches,
) -> dict[str, Any]:
    """Assemble the stable build report without mutating build state."""
    transform_source = patched.report["transform"]
    transform = {
        "jsx": transform_source["jsx"],
        "react": transform_source["react"],
        "importmap": transform_source["importmap"],
        "selectable": transform_source["selectable"]["mode"],
        "viewport": transform_source["viewport"]["content"],
        "blockHash": transform_source["blockHash"],
    }
    return {
        "schema": 2,
        "build": {
            "id": build_id,
            "engine": engine,
            "package": package,
            "profileId": profile_id,
            "packageSalt": package_salt,
            "startedAt": started_at,
            "durMs": timings,
        },
        "input": {
            "path": input_path,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "title": analysis.analysis.title,
        },
        "metadata": metadata_info or {},
        "analysis": analysis.analysis.to_dict(),
        "transform": transform,
        "patches": patches_fn(patched),
        "offline": offline_report if offline_report is not None else patched.report["offline"],
        "warnings": warnings,
        "theme": patched.report["theme"],
        "icon": icon_info,
        "apk": apk_info,
    }
