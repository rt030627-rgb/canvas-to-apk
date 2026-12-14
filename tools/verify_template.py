#!/usr/bin/env python3
"""Verify a baked unsigned template APK against its observed manifest contract."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any

from bake_template import (
    MANIFEST_JSON,
    TEMPLATE_APK,
    TemplateError,
    _arsc_status,
    _sha256,
    has_v2_v3_signing_block,
    inspect_contract,
    signature_residue,
)


def check_rows(apk: Path, manifest_path: Path) -> list[tuple[str, bool, str]]:
    rows: list[tuple[str, bool, str]] = []
    if not apk.is_file():
        return [("APK exists", False, str(apk))]
    if not manifest_path.is_file():
        return [("manifest.json exists", False, str(manifest_path))]

    try:
        manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows.append(("manifest schema", manifest.get("schema") == 1, f"schema={manifest.get('schema')}"))
    except (OSError, json.JSONDecodeError) as exc:
        return [("manifest.json readable", False, str(exc))]

    try:
        residue = signature_residue(apk)
        v2_v3 = has_v2_v3_signing_block(apk)
        unsigned = not residue and not v2_v3
        rows.append(("signature absent", unsigned, f"v1 residue={residue}; v2/v3 block={v2_v3}"))
    except (OSError, zipfile.BadZipFile, TemplateError) as exc:
        rows.append(("signature absent", False, str(exc)))

    try:
        stored, aligned, offset = _arsc_status(apk)
        rows.append(("E0404 resources.arsc", stored and aligned, f"STORED={stored}; offset={offset}; align4={aligned}"))
    except (OSError, zipfile.BadZipFile, TemplateError) as exc:
        rows.append(("E0404 resources.arsc", False, str(exc)))

    try:
        with zipfile.ZipFile(apk, "r") as archive:
            infos = {info.filename: info for info in archive.infolist()}
            html_info = infos.get("assets/index.html")
            html_ok = html_info is not None and html_info.file_size > 0
            rows.append(("dummy assets/index.html", html_ok, f"present={html_info is not None}; bytes={html_info.file_size if html_info else 0}"))
    except (OSError, zipfile.BadZipFile) as exc:
        rows.append(("dummy assets/index.html", False, str(exc)))

    try:
        entries, observed_contract, layout_errors = inspect_contract(apk)
        contract = manifest.get("contract")
        contract_ok = contract == {key: value for key, value in observed_contract.items() if key != "packageTemplate"}
        package_ok = manifest.get("packageTemplate") == observed_contract.get("packageTemplate")
        entries_ok = manifest.get("entries") == entries
        layout_ok = not layout_errors
        rows.append(("E0405 ZIP entry layout", layout_ok, "; ".join(layout_errors) if layout_errors else "required entries and 15 icons present"))
        rows.append(("contract matches APK", contract_ok and package_ok, f"package={observed_contract.get('packageTemplate')}; icons={sum(len(contract.get(k, [])) for k in ('iconForeground','iconBackground','iconLegacy')) if isinstance(contract, dict) else 0}"))
        rows.append(("entry manifest matches APK", entries_ok, f"entries={len(entries)}"))
    except (OSError, zipfile.BadZipFile, TemplateError) as exc:
        rows.append(("E0405 ZIP entry layout / contract", False, str(exc)))

    try:
        actual_bytes = apk.stat().st_size
        actual_sha = _sha256(apk)
        size_ok = manifest.get("bytes") == actual_bytes
        sha_ok = manifest.get("sha256") == actual_sha
        rows.append(("sha256 / bytes", size_ok and sha_ok, f"bytes={actual_bytes}; sha256={actual_sha}"))
    except OSError as exc:
        rows.append(("sha256 / bytes", False, str(exc)))
    return rows


def check_distribution_copies(root: Path | None = None) -> list[tuple[str, bool, str]]:
    """Require packaged template assets to be byte-identical to the repository sources."""
    repo_root = root or Path(__file__).resolve().parents[1]
    pairs = (
        ("template APK SHA-256 copies match", repo_root / "template/template.apk", repo_root / "cli/c2a/templates/template.apk"),
        ("manifest SHA-256 copies match", repo_root / "template/manifest.json", repo_root / "cli/c2a/templates/manifest.json"),
    )
    rows: list[tuple[str, bool, str]] = []
    for label, source, packaged in pairs:
        if not source.is_file() or not packaged.is_file():
            rows.append((label, False, f"source exists={source.is_file()}; packaged exists={packaged.is_file()}"))
            continue
        source_sha = _sha256(source)
        packaged_sha = _sha256(packaged)
        rows.append((label, source_sha == packaged_sha, f"source={source_sha}; packaged={packaged_sha}"))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", nargs="?", type=Path, default=TEMPLATE_APK)
    parser.add_argument("--manifest", type=Path, default=None, help="manifest JSON (default: sibling template/manifest.json)")
    args = parser.parse_args()
    manifest_path = args.manifest or (args.apk.parent / "manifest.json" if args.apk.name == "template.apk" else MANIFEST_JSON)
    rows = check_rows(args.apk, manifest_path)
    rows.extend(check_distribution_copies())
    print(f"{'RESULT':<7}  {'CHECK':<34}  DETAILS")
    print("-" * 112)
    failed = False
    for label, passed, detail in rows:
        status = "OK" if passed else "FAIL"
        print(f"{status:<7}  {label:<34}  {detail}")
        failed |= not passed
    print("-" * 112)
    print("FAIL: template verification did not pass" if failed else "OK: template verification passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
