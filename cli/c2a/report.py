"""Human-readable and NDJSON reporting helpers shared by CLI commands."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, TextIO


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str
    code: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def print_table(
    rows: Iterable[CheckResult],
    *,
    stream: TextIO | None = None,
) -> None:
    stream = stream or sys.stdout
    items = list(rows)
    name_width = max([len("Item"), *(len(item.name) for item in items)])
    status_width = max([len("Result"), *(len(item.status) for item in items)])
    print(f"{'Item':<{name_width}}  {'Result':<{status_width}} Description", file=stream)
    print(f"{'-' * name_width}  {'-' * status_width}  {'-' * 32}", file=stream)
    for item in items:
        marker = {"ok": "OK", "warn": "WARN", "error": "FAIL"}.get(item.status, item.status)
        suffix = f" ({item.code})" if item.code else ""
        print(f"{item.name:<{name_width}}  {marker:<{status_width}}  {item.detail}{suffix}", file=stream)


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


def print_error(code: str, message: str, hint: str = "", *, json_mode: bool = False) -> None:
    if json_mode:
        print(json.dumps({"t": "error", "code": code, "message": message}, ensure_ascii=False))
        if hint:
            print(json.dumps({"t": "step", "step": "hint", "message": hint}, ensure_ascii=False))
        return
    print(f"✖ {code} {message}", file=sys.stderr)
    if hint:
        print(f"  → {hint}", file=sys.stderr)
