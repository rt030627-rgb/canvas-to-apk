#!/usr/bin/env python3
"""Generate the ignored 31 MiB bad-input fixture used by the HTML input-limit tests."""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "fixtures" / "bad" / "03-huge.html"
TARGET_BYTES = 31 * 1024 * 1024


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = b'<!doctype html><html><head><meta charset="utf-8"><title>Huge fixture</title></head><body><!--'
    suffix = b"--></body></html>"
    if len(prefix) + len(suffix) > TARGET_BYTES:
        raise RuntimeError("HTML wrapper exceeds target size")
    payload = b"x" * (TARGET_BYTES - len(prefix) - len(suffix))
    output.write_bytes(prefix + payload + suffix)
    actual = output.stat().st_size
    if actual != TARGET_BYTES:
        raise RuntimeError(f"expected {TARGET_BYTES} bytes, wrote {actual}")
    print(f"created {output} ({actual} bytes; {actual / (1024 * 1024):.0f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
