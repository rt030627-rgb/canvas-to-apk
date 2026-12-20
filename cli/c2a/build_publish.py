"""Atomic publication and working-directory helpers for c2a builds.

The public-facing compatibility wrappers remain in :mod:`c2a.build`; these
helpers take mutable dependencies explicitly so callers can preserve their
module-level monkeypatch contracts.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def _atomic_write(path: Path, contents: bytes) -> None:
    """Write bytes through a same-directory temporary file and replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        temp_path.unlink(missing_ok=True)
        raise


def _atomic_copy(source: Path, target: Path) -> None:
    """Copy a file through a same-directory temporary file and replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        shutil.copyfile(source, temp_path)
        os.replace(temp_path, target)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


@contextmanager
def _work_directory(
    build_id: str,
    *,
    keep: bool,
    root: Path | None = None,
    home_dir: Callable[[], Path],
    existing_error: Callable[[str], BaseException] = RuntimeError,
) -> Iterator[Path]:
    """Yield a per-build directory, optionally retaining it after the build."""
    root = root or (home_dir() / "work")
    root.mkdir(parents=True, exist_ok=True)
    if keep:
        work = root / build_id
        try:
            work.mkdir()
        except FileExistsError as exc:
            raise existing_error(f"The working directory already exists: {work}") from exc
        yield work
        return
    with tempfile.TemporaryDirectory(prefix=f"{build_id}-", dir=root) as temporary:
        yield Path(temporary)


def _write_report(
    path: Path,
    report: dict[str, Any],
    *,
    atomic_write_fn: Callable[[Path, bytes], None],
) -> None:
    encoded = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    atomic_write_fn(path, encoded)


def _restore_file(
    path: Path,
    snapshot: bytes | None,
    *,
    atomic_write_fn: Callable[[Path, bytes], None],
) -> None:
    if snapshot is None:
        path.unlink(missing_ok=True)
    else:
        atomic_write_fn(path, snapshot)


def _publish_transaction(
    *,
    package: str,
    saved_state: dict[str, Any],
    signed_apk: Path,
    apk_path: Path,
    latest_path: Path,
    report_path: Path,
    report: dict[str, Any],
    state_module: Any,
    atomic_copy_fn: Callable[[Path, Path], None],
    write_report_fn: Callable[[Path, dict[str, Any]], None],
    restore_file_fn: Callable[[Path, bytes | None], None],
) -> None:
    state_path = state_module.state_dir() / f"{package}.json"
    state_backup_path = state_path.with_name(state_path.name + ".bak")
    paths = (state_path, state_backup_path, apk_path, latest_path, report_path)
    snapshots = {path: path.read_bytes() if path.is_file() else None for path in paths}
    try:
        state_module.save(package, saved_state)
        atomic_copy_fn(signed_apk, apk_path)
        atomic_copy_fn(signed_apk, latest_path)
        write_report_fn(report_path, report)
    except BaseException:
        for path in paths:
            try:
                restore_file_fn(path, snapshots[path])
            except OSError:
                pass
        raise
