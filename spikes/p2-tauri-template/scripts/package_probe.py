from __future__ import annotations

import hashlib
import shutil
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_bundle(template_executable: Path, app_source: Path, output_dir: Path) -> str:
    """Copy the immutable template executable and one sidecar app directory."""
    output_dir.mkdir(parents=True, exist_ok=False)
    executable = output_dir / template_executable.name
    before = sha256_file(template_executable)
    shutil.copy2(template_executable, executable)
    shutil.copytree(app_source, output_dir / "app")
    after = sha256_file(executable)
    if before != after:
        raise RuntimeError("template executable changed while creating the bundle")
    return after


def replace_app_only(bundle_dir: Path, app_source: Path) -> str:
    """Replace only bundle/app and fail if the neighboring executable changes."""
    executable_candidates = [
        path for path in bundle_dir.iterdir() if path.is_file() and path.name != "run-linux.sh"
    ]
    if len(executable_candidates) != 1:
        raise RuntimeError("bundle must contain exactly one executable beside app/")
    executable = executable_candidates[0]
    before = sha256_file(executable)
    app_dir = bundle_dir / "app"
    if app_dir.exists():
        shutil.rmtree(app_dir)
    shutil.copytree(app_source, app_dir)
    after = sha256_file(executable)
    if before != after:
        raise RuntimeError("executable SHA-256 changed while replacing app/")
    return after
