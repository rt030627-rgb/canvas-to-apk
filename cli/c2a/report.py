"""Human-readable and NDJSON reporting helpers shared by CLI commands."""

from __future__ import annotations

import json
import sys
import unicodedata
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, TextIO

from .i18n import translate


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str
    code: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _display_width(value: str) -> int:
    """Return terminal columns, counting wide East Asian characters as two."""
    width = 0
    for character in value:
        if unicodedata.combining(character) or character in {"\u200d", "\ufe0f"}:
            continue
        width += 2 if unicodedata.east_asian_width(character) in {"W", "F"} else 1
    return width


def _pad(value: str, width: int) -> str:
    return value + " " * max(0, width - _display_width(value))


def print_table(
    rows: Iterable[CheckResult],
    *,
    stream: TextIO | None = None,
) -> None:
    stream = stream or sys.stdout
    items = list(rows)
    headers = (translate("Item"), translate("Result"), translate("Description"))
    rendered: list[tuple[str, str, str]] = []
    for item in items:
        marker = {"ok": "OK", "warn": "WARN", "error": "FAIL"}.get(item.status, item.status)
        detail = translate(item.detail)
        if item.code:
            detail += f" ({item.code})"
        rendered.append((translate(item.name), marker, detail))

    name_width = max(_display_width(headers[0]), *(_display_width(row[0]) for row in rendered))
    status_width = max(_display_width(headers[1]), *(_display_width(row[1]) for row in rendered))
    print(f"{_pad(headers[0], name_width)}  {_pad(headers[1], status_width)}  {headers[2]}", file=stream)
    print(f"{'-' * name_width}  {'-' * status_width}  {'-' * max(32, _display_width(headers[2]))}", file=stream)
    for name, marker, detail in rendered:
        print(f"{_pad(name, name_width)}  {_pad(marker, status_width)}  {detail}", file=stream)


def print_ndjson(
    rows: Iterable[CheckResult],
    *,
    ok: bool,
    exit_code: int,
    report: str | None = None,
    stream: TextIO | None = None,
) -> None:
    stream = stream or sys.stdout
    for item in rows:
        if item.status == "error":
            event = {"t": "error", "step": item.name, "code": item.code, "message": item.detail}
        elif item.status == "warn":
            event = {"t": "warn", "step": item.name, "message": item.detail}
            if item.code:
                event["code"] = item.code
        else:
            event = {"t": "step", "step": item.name, "status": item.status, "message": item.detail}
        print(json.dumps(event, ensure_ascii=False, separators=(",", ":")), file=stream)
    done = {"t": "done", "ok": ok, "exitCode": exit_code, "report": report}
    print(json.dumps(done, ensure_ascii=False, separators=(",", ":")), file=stream)


def print_analysis_warning(
    warning: dict[str, Any],
    *,
    json_mode: bool = False,
    stream: TextIO | None = None,
) -> None:
    """Print an inspect warning before build/signing, preserving additive fields."""
    stream = stream or sys.stdout
    code = str(warning.get("code", "WARN"))
    severity = str(warning.get("severity", "warn"))
    confidence = str(warning.get("confidence", "medium"))
    severity_label = translate(severity)
    confidence_label = translate(confidence)
    detail = translate(str(warning.get("detail", "")))
    params = warning.get("params", {})
    if json_mode:
        event = {
            "t": "warn",
            "step": "preflight",
            "code": code,
            "severity": severity,
            "confidence": confidence,
            "params": params if isinstance(params, dict) else {},
            "message": detail,
        }
        print(json.dumps(event, ensure_ascii=False, separators=(",", ":")), file=stream)
        return
    print(f"[{severity_label} · {confidence_label}] {code}: {detail}", file=stream)


def print_error(code: str, message: str, hint: str = "", *, json_mode: bool = False) -> None:
    if json_mode:
        print(json.dumps({"t": "error", "code": code, "message": message}, ensure_ascii=False))
        if hint:
            print(json.dumps({"t": "step", "step": "hint", "message": hint}, ensure_ascii=False))
        return
    message = translate(message)
    hint = translate(hint) if hint else hint
    print(f"✖ {code} {message}", file=sys.stderr)
    if hint:
        print(f"  → {hint}", file=sys.stderr)
