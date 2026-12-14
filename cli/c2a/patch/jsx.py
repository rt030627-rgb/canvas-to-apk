"""Deterministic JSX transpilation using the pinned external esbuild CLI."""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from typing import Any

from ..errors import C2AError
from .html import apply_edits, scan_html, set_opening_attr

JSX_TYPES = {"text/babel", "text/jsx"}


def _is_module(attrs: dict[str, str | None], body: str) -> bool:
    if (attrs.get("type") or "").strip().lower() == "module":
        return True
    if (attrs.get("data-type") or "").strip().lower() == "module":
        return True
    return bool(
        re.search(r"(?m)^\s*(?:import\s|export\s)", body)
        or re.search(r"\bimport\s*\(", body)
    )


def transpile_jsx(
    source: str,
    *,
    mode: str = "auto",
    strict: bool = False,
    transpiler: str = "esbuild",
) -> tuple[str, dict[str, Any], list[dict[str, str]]]:
    """Return HTML, JSX transform metadata, and warnings.

    A failed block never leaks a partial transformation into the returned HTML.
    """
    if mode not in {"auto", "off", "runtime"}:
        raise ValueError(f"Unsupported JSX mode: {mode}")
    document = scan_html(source)
    blocks = [
        node for node in document.by_tag("script")
        if (node.attrs.get("type") or "").strip().lower() in JSX_TYPES
    ]
    if not blocks:
        return source, {"mode": "none", "tool": None, "blocks": 0, "removedBabelBytes": 0}, []

    warnings: list[dict[str, str]] = []
    if mode == "off":
        warnings.append({"code": "JSX_RUNTIME_REQUIRED", "severity": "warn", "detail": "JSX transformation is disabled; keeping the runtime transformation setting."})
        return source, {"mode": "off", "tool": None, "blocks": len(blocks), "removedBabelBytes": 0}, warnings
    if mode == "runtime":
        warnings.append({"code": "JSX_RUNTIME_REQUIRED", "severity": "warn", "detail": "JSX will be transformed by the Babel runtime."})
        return source, {"mode": "runtime", "tool": None, "blocks": len(blocks), "removedBabelBytes": 0}, warnings

    binary = shutil.which("esbuild") if transpiler == "esbuild" else None
    if binary is None:
        detail = "esbuild executable not found; falling back to the Babel runtime."
        if strict:
            raise C2AError("E0201", detail, "Install esbuild or use --jsx runtime.")
        warnings.append({"code": "E0202", "severity": "warn", "detail": detail})
        warnings.append({"code": "JSX_RUNTIME_REQUIRED", "severity": "warn", "detail": "The Babel CDN runtime is required."})
        return source, {"mode": "runtime", "tool": None, "blocks": len(blocks), "removedBabelBytes": 0}, warnings

    started = time.monotonic()
    edits: list[tuple[int, int, str]] = []
    failures: list[dict[str, str]] = []
    stderr_messages: list[str] = []
    for number, node in enumerate(blocks, 1):
        body_start = node.content_start
        body_end = node.content_end(len(source))
        body = source[body_start:body_end]
        module = _is_module(node.attrs, body)
        timeout = min(5.0, max(0.01, 15.0 - (time.monotonic() - started)))
        if timeout <= 0.01 and time.monotonic() - started >= 15.0:
            raise C2AError("E0201", "Total JSX transformation time exceeded 15 seconds.", "Reduce the input blocks or use --jsx runtime.")
        command = [
            binary,
            "--loader=jsx",
            "--jsx=transform",
            "--jsx-factory=React.createElement",
            "--jsx-fragment=React.Fragment",
            "--target=es2020",
            f"--format={'esm' if module else 'iife'}",
            f"--sourcefile=block{number}.jsx",
            "--log-level=warning",
            "--log-limit=5",
        ]
        try:
            completed = subprocess.run(
                command,
                input=body,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            failures.append({"block": str(number), "stderr": f"esbuild timeout ({exc.timeout}s)"})
            continue
        stderr = completed.stderr.strip()
        if stderr:
            stderr_messages.append(f"block{number}.jsx: {stderr[:400]}")
        if completed.returncode != 0:
            failures.append({"block": str(number), "stderr": stderr[:400] or f"esbuild exit {completed.returncode}"})
            continue
        output = completed.stdout
        if re.search(r"</script\b", output, re.IGNORECASE):
            failures.append({"block": str(number), "stderr": "The transpilation output contains a closing </script> tag."})
            continue
        opening = node.raw_open(source)
        opening = re.sub(
            r"\s+(?:data-type|data-presets|data-plugins)(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+))?",
            "",
            opening,
            flags=re.IGNORECASE,
        )
        opening = set_opening_attr(opening, "type", None)
        opening = set_opening_attr(opening, "id", f"c2a-jsx-{number}")
        if module:
            opening = set_opening_attr(opening, "type", "module")
        close_end = node.end if node.end is not None else body_end
        closing = source[body_end:close_end]
        edits.append((node.start, close_end, opening + output + closing))

    if time.monotonic() - started > 15.0:
        raise C2AError("E0201", "Total JSX transformation time exceeded 15 seconds.", "Reduce the input blocks or use --jsx runtime.")
    if failures:
        detail = "; ".join(f"block{item['block']}: {item['stderr']}" for item in failures)
        if strict:
            raise C2AError("E0201", f"JSX transformation failed: {detail[:400]}", "Fix the JSX syntax or use --jsx runtime.")
        warnings.append({"code": "JSX_TRANSPILE_PARTIAL", "severity": "warn", "detail": detail[:800]})
        warnings.append({"code": "JSX_RUNTIME_REQUIRED", "severity": "warn", "detail": "Fell back to the original JSX and Babel runtime for the entire document."})
        return source, {
            "mode": "runtime",
            "tool": f"esbuild {subprocess.run([binary, '--version'], capture_output=True, text=True, encoding='utf-8', errors='replace', check=False).stdout.strip()}",
            "blocks": len(blocks),
            "removedBabelBytes": 0,
            "failures": failures,
            "stderr": stderr_messages,
        }, warnings

    transformed = apply_edits(source, edits)
    return transformed, {
        "mode": "pre",
        "tool": f"esbuild {subprocess.run([binary, '--version'], capture_output=True, text=True, encoding='utf-8', errors='replace', check=False).stdout.strip()}",
        "blocks": len(blocks),
        "removedBabelBytes": 0,
        "stderr": stderr_messages,
    }, warnings
