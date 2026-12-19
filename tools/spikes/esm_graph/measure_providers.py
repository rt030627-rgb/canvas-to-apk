"""Bounded public GET probes for the Phase 3 ESM spike; never used in CI."""

from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 6
USER_AGENT = "c2a-esm-graph-spike/0.5"
PROBE_URLS = [
    "https://esm.sh/swr@2.2.5?deps=react@18.3.1",
    "https://esm.sh/swr@2.2.5?external=react",
    "https://esm.sh/swr@2.2.5?external=*",
    "https://esm.sh/preact@10.7.2?external=preact/*",
    "https://esm.sh/react-dom@19.2.4&dev/",
    "https://esm.sh/lodash-es@4/map.js?raw",
    "https://esm.run/react@18.2.0",
    "https://cdn.jsdelivr.net/npm/react@18.2.0/+esm",
]


class _RedirectRecorder(HTTPRedirectHandler):
    def __init__(self) -> None:
        super().__init__()
        self.hops: list[dict[str, Any]] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if len(self.hops) >= MAX_REDIRECTS:
            raise RuntimeError(f"redirect limit exceeded at {req.full_url}")
        location = headers.get("Location")
        self.hops.append(
            {
                "status": code,
                "request_url": req.full_url,
                "location": location,
                "resolved_location": urljoin(req.full_url, newurl),
            }
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _relevant_lines(body: bytes) -> list[str]:
    text = body.decode("utf-8", "replace")
    return [
        line.strip()[:400]
        for line in text.splitlines()
        if re.search(r"\b(?:import|export)\b", line)
    ][:8]


def measure(url: str) -> dict[str, Any]:
    redirects = _RedirectRecorder()
    opener = build_opener(redirects)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        try:
            response = opener.open(request, timeout=25)
        except HTTPError as error:
            response = error
        with response:
            body = response.read(MAX_BODY_BYTES + 1)
            headers = response.headers
            status = response.code
            final_url = response.geturl()
        oversized = len(body) > MAX_BODY_BYTES
        if oversized:
            body = body[:MAX_BODY_BYTES]
        result: dict[str, Any] = {
            "request_url": url,
            "redirects": redirects.hops,
            "status": status,
            "final_url": final_url,
            "content_type": headers.get("Content-Type"),
            "bytes_read": len(body),
            "body_truncated_at_limit": oversized,
            "sha256_prefix_or_full_body": sha256(body).hexdigest(),
            "module_lines_heuristic_only": _relevant_lines(body),
        }
        return result
    except (HTTPException, OSError, RuntimeError, URLError, ValueError) as exc:
        return {
            "request_url": url,
            "redirects": redirects.hops,
            "error": f"{type(exc).__name__}: {exc}",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON to this path instead of stdout")
    args = parser.parse_args()
    result = {
        "user_agent": USER_AGENT,
        "max_body_bytes": MAX_BODY_BYTES,
        "probe_urls": [measure(url) for url in PROBE_URLS],
        "parser_note": "module_lines_heuristic_only is diagnostic text, not a JavaScript parser",
    }
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
