"""Pure formatting helpers for build reports."""

from __future__ import annotations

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
