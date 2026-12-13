#!/usr/bin/env python3
"""Inspect APK ZIP entries without modifying the package."""
from __future__ import annotations

import argparse
import fnmatch
import sys
import zipfile
from pathlib import Path


def info(apk: Path) -> int:
    with zipfile.ZipFile(apk) as archive:
        matches = [item for item in archive.infolist() if item.filename == "resources.arsc"]
        if not matches:
            print("resources.arsc MISSING")
            return 1
        item = matches[0]
        method = "STORED" if item.compress_type == zipfile.ZIP_STORED else f"COMPRESSED({item.compress_type})"
        print(f"resources.arsc method={method} compressed={item.compress_size} uncompressed={item.file_size}")
    return 0


def list_entries(apk: Path, pattern: str | None) -> int:
    with zipfile.ZipFile(apk) as archive:
        for item in archive.infolist():
            if pattern is None or fnmatch.fnmatch(item.filename, pattern):
                print(item.filename)
    return 0


def grep_dex(apk: Path, needle: str) -> int:
    token = needle.encode("utf-8")
    found = False
    with zipfile.ZipFile(apk) as archive:
        dex_names = sorted(name for name in archive.namelist() if fnmatch.fnmatch(name, "classes*.dex"))
        for name in dex_names:
            data = archive.read(name)
            if token in data:
                print(f"{name}: matched {needle!r}")
                found = True
    if not found:
        print(f"DEX string not found: {needle!r}")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_info = subparsers.add_parser("info", help="show resources.arsc compression status")
    p_info.add_argument("apk", type=Path)
    p_list = subparsers.add_parser("list", help="list APK entry names")
    p_list.add_argument("apk", type=Path)
    p_list.add_argument("--pattern", help="optional fnmatch pattern")
    p_grep = subparsers.add_parser("grep-dex", help="search DEX string data")
    p_grep.add_argument("apk", type=Path)
    p_grep.add_argument("needle")

    args = parser.parse_args()
    if not args.apk.is_file():
        print(f"APK not found: {args.apk}", file=sys.stderr)
        return 2
    try:
        if args.command == "info":
            return info(args.apk)
        if args.command == "list":
            return list_entries(args.apk, args.pattern)
        return grep_dex(args.apk, args.needle)
    except (OSError, zipfile.BadZipFile) as exc:
        print(f"APK inspection failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
