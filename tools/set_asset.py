#!/usr/bin/env python3
"""Copy an HTML fixture to the Android shell's packaged index.html asset."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSET_PATH = REPO_ROOT / "shell" / "app" / "src" / "main" / "assets" / "index.html"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy a fixture to shell/app/src/main/assets/index.html."
    )
    parser.add_argument("fixture", type=Path, help="HTML fixture to copy into the APK")
    args = parser.parse_args()

    source = args.fixture.expanduser().resolve()
    if not source.is_file():
        parser.error(f"fixture is not a file: {source}")

    ASSET_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, ASSET_PATH)
    print(f"Copied: {source}")
    print(f"Asset:  {ASSET_PATH}")
    print("Next:   cd shell && ./gradlew :app:installDebug")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
