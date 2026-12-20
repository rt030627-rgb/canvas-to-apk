from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .errors import C2AError
from .esm_graph import strongly_connected_components

CHROME_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MIB = 1024 * 1024


class BundleFailure(Exception):
    """A limit or fatal failure that invalidates the entire output."""


class _LimitsLike(Protocol):
    max_font_requests: int
    max_font_resource_bytes: int
    max_font_total_bytes: int
    max_module_depth: int
    max_module_requests: int
    max_module_resource_bytes: int
    max_module_total_bytes: int


class _BudgetLike(Protocol):
    downloaded_bytes: int
    request_count: int
    started: float


class _ModuleResourceLike(Protocol):
    requested_url: str
    response_url: str
    path: str
    original_bytes: bytes
    content_sha256: str


class _ReportContext(Protocol):
    assets: dict[str, bytes]
    budget: _BudgetLike
    font_budget: _BudgetLike
    module_downloaded_bytes: int
    module_request_count: int
    module_resources: dict[str, _ModuleResourceLike]
    module_graph: dict[str, list[str]]
    download_records: list[dict[str, object]]
    clock: Callable[[], float]

    def _warn(self, code: str, detail: str, url: str = "") -> None: ...


class _OfflineResultLike(Protocol):
    report: dict[str, object]

    @property
    def successful(self) -> bool: ...

    def write(self, output_dir: Path) -> None: ...


@dataclass
class BundleResult:
    html: str
    assets: dict[str, bytes]
    report: dict[str, object]

    @property
    def successful(self) -> bool:
        offline = self.report.get("offline", {})
        return isinstance(offline, dict) and not offline.get("unresolved") and not offline.get("limit_exceeded")

    def write(self, output_dir: Path) -> None:
        if not self.successful:
            raise BundleFailure("refusing to write a partial or unresolved offline bundle")
        output_dir.mkdir(parents=True, exist_ok=False)
        (output_dir / "index.html").write_text(self.html, encoding="utf-8")
        for relative_path, data in self.assets.items():
            destination = output_dir / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        (output_dir / "report.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def new_report(
    limits: _LimitsLike,
    font_failure_policy: str,
    unresolved: list[dict[str, str]],
    warnings: list[dict[str, str]],
    download_records: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "schema": 1,
        "offline": {
            "enabled": True,
            "user_agent": CHROME_USER_AGENT,
            "unresolved": unresolved,
            "warnings": warnings,
            "downloads": download_records,
            "removed_sri": [],
            "removed_attributes": [],
            "total_bytes": 0,
            "requests": 0,
            "base_bytes": 0,
            "base_requests": 0,
            "font_bytes": 0,
            "font_requests": 0,
            "font_failure_policy": font_failure_policy,
            "font_limits": {
                "max_requests": limits.max_font_requests,
                "max_resource_bytes": limits.max_font_resource_bytes,
                "max_total_bytes": limits.max_font_total_bytes,
            },
            "modules": [],
            "module_cycles": [],
            "module_bytes": 0,
            "module_requests": 0,
            "module_limits": {
                "max_depth": limits.max_module_depth,
                "max_requests": limits.max_module_requests,
                "max_resource_bytes": limits.max_module_resource_bytes,
                "max_total_bytes": limits.max_module_total_bytes,
            },
            "elapsed_seconds": 0.0,
            "tailwind_play_cdn_dev_only": False,
            "cdn_access_notice": "When opted in, c2a connects to allowlisted external CDNs to retrieve resources.",
        },
    }


def finish_report(
    context: _ReportContext,
    rewritten_html: str,
    report: dict[str, object],
) -> BundleResult:
    offline = report["offline"]
    assert isinstance(offline, dict)
    offline["base_bytes"] = context.budget.downloaded_bytes
    offline["base_requests"] = context.budget.request_count
    offline["font_bytes"] = context.font_budget.downloaded_bytes
    offline["font_requests"] = context.font_budget.request_count
    offline["module_bytes"] = context.module_downloaded_bytes
    offline["module_requests"] = context.module_request_count
    offline["modules"] = [
        {
            "url": resource.requested_url,
            "final_url": resource.response_url,
            "local_path": resource.path,
            "bytes": len(resource.original_bytes),
            "content_sha256": resource.content_sha256,
        }
        for resource in context.module_resources.values()
    ]
    components = strongly_connected_components(context.module_graph)
    offline["module_cycles"] = [
        component
        for component in components
        if len(component) > 1
        or any(node in context.module_graph.get(node, []) for node in component)
    ]
    offline["total_bytes"] = context.budget.downloaded_bytes + context.font_budget.downloaded_bytes
    offline["requests"] = context.budget.request_count + context.font_budget.request_count
    offline["elapsed_seconds"] = round(
        max(0.0, context.clock() - context.budget.started), 3
    )
    offline["tailwind_play_cdn_dev_only"] = any(
        record.get("host") == "cdn.tailwindcss.com" for record in context.download_records
    )
    offline["removed_sri"] = [
        {"url": record["url"], "integrity": value}
        for record in context.download_records
        for value in record.get("removed_sri", [])
    ]
    offline["removed_attributes"] = [
        {"url": record["url"], "attribute": value}
        for record in context.download_records
        for value in record.get("removed_attributes", [])
    ]
    if offline["tailwind_play_cdn_dev_only"]:
        context._warn(
            "TAILWIND_PLAY_CDN_DEV_ONLY",
            "Tailwind Play CDN is for development only and is not intended for production.",
        )
    return BundleResult(rewritten_html, context.assets, report)


def disabled_report() -> dict[str, object]:
    """Describe the default no-network mode without parsing or rewriting HTML."""
    return {
        "enabled": False,
        "user_agent": CHROME_USER_AGENT,
        "unresolved": [],
        "warnings": [],
        "downloads": [],
        "removed_sri": [],
        "removed_attributes": [],
        "total_bytes": 0,
        "requests": 0,
        "base_requests": 0,
        "base_bytes": 0,
        "font_requests": 0,
        "font_bytes": 0,
        "modules": [],
        "module_cycles": [],
        "module_bytes": 0,
        "module_requests": 0,
        "module_limits": {
            "max_depth": 64,
            "max_requests": 150,
            "max_resource_bytes": 5 * MIB,
            "max_total_bytes": 20 * MIB,
        },
        "font_failure_policy": "strict",
        "font_limits": {
            "max_requests": 512,
            "max_resource_bytes": 10 * MIB,
            "max_total_bytes": 100 * MIB,
        },
        "elapsed_seconds": 0.0,
        "tailwind_play_cdn_dev_only": False,
        "cdn_access_notice": "CDN access is disabled unless offline bundling is explicitly enabled.",
    }


def require_complete(result: _OfflineResultLike) -> None:
    """Turn any unresolved or limited bundle into a fail-closed build error."""
    if result.successful:
        return
    offline = result.report.get("offline", {})
    offline = offline if isinstance(offline, dict) else {}
    diagnostics: list[str] = []
    unresolved = offline.get("unresolved")
    if isinstance(unresolved, list):
        for entry in unresolved[:5]:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "(unknown URL)")
            reason = str(entry.get("reason") or "unspecified reason")
            diagnostics.append(f"- {url}: {reason}")
        if len(unresolved) > 5:
            diagnostics.append(f"- ... and {len(unresolved) - 5} more unresolved resource(s)")
    limit_exceeded = offline.get("limit_exceeded")
    if limit_exceeded:
        diagnostics.append(f"- limit_exceeded: {limit_exceeded}")

    message = "Offline CDN bundling did not resolve every supported resource; the build was stopped."
    if diagnostics:
        message += "\nFailure details:\n" + "\n".join(diagnostics)
    error = C2AError(
        "E0201",
        message,
        "Correct the listed unresolved resources and address any reported offline limit before rebuilding.",
    )
    error.offline_report = offline
    raise error


def write_result(result: _OfflineResultLike, output_dir: Path) -> None:
    """Write a complete bundle only; unresolved resources never leave partial output."""
    result.write(output_dir)
