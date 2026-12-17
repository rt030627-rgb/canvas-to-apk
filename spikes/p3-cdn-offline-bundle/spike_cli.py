from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bundler import BundleFailure, bundle_html, write_result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated P3 CDN offline-bundle spike")
    parser.add_argument("html", type=Path, help="source HTML file")
    parser.add_argument("--output", type=Path, help="directory for a complete bundle")
    parser.add_argument("--base-url", help="source document URL used to resolve references")
    parser.add_argument(
        "--offline-bundle",
        action="store_true",
        help="opt in to downloads from the fixed allowlisted CDN hosts",
    )
    args = parser.parse_args(argv)

    if not args.offline_bundle:
        print(
            json.dumps(
                {
                    "offline": {
                        "enabled": False,
                        "downloads": [],
                        "unresolved": [],
                        "message": "No CDN requests or HTML rewrites were performed.",
                    }
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.output is None:
        parser.error("--output is required with --offline-bundle")
    print(
        "Opt-in notice: this spike will contact only the fixed allowlisted CDN hosts "
        "to download resources. Tailwind Play CDN is for development, not production.",
        file=sys.stderr,
    )
    source = args.html.read_text(encoding="utf-8")
    base_url = args.base_url or args.html.resolve().as_uri()
    result = bundle_html(source, base_url=base_url)
    print(json.dumps(result.report, ensure_ascii=False, indent=2))
    if not result.successful:
        print("Bundle failed closed; no output directory was written.", file=sys.stderr)
        return 2
    try:
        write_result(result, args.output)
    except (BundleFailure, OSError) as exc:
        print(f"Bundle output failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
