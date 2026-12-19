"""Isolated asynchronous jobs for desktop exports.

This module intentionally has no dependency on the APK JobManager contract or
its output-size limits.
"""
from __future__ import annotations

import inspect
import shutil
import tarfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Mapping
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import project as project_module
from ..errors import C2AError
from ..i18n import reset_language, resolve_language, set_language

try:  # The exporter is optional in older installations; fail closed per job.
    from .. import desktop_export  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - exercised by missing-template tests
    desktop_export = None  # type: ignore[assignment]

MAX_WORKERS = 4
MAX_QUEUE = 8
JOB_TTL_SECONDS = 60 * 60
_JOB_ID_CHARS = frozenset("0123456789abcdef")


@dataclass
class DesktopJob:
    id: str
    directory: Path
    name: str
    desktop_id: str
    platform: str
    format: str
    lang: str
    created_at: float
    status: str = "queued"
    error: dict[str, Any] | None = None
    offline_bundle: bool = False
    font_failure_policy: str = "strict"
    transparent: bool = False
    always_on_top: bool = False
    frameless: bool = False
    offline_report: dict[str, Any] | None = None
    result_path: Path | None = None
    future: Future[Any] | None = None


class DesktopJobManager:
    """Bounded thread-pool manager dedicated to desktop exports."""

    def __init__(self, storage_root: Path, *, max_workers: int = MAX_WORKERS, queue_cap: int = MAX_QUEUE, ttl_seconds: float = JOB_TTL_SECONDS, export_callable: Callable[..., Any] | None = None) -> None:
        self.storage_root = Path(storage_root).resolve() / "desktop_jobs"
        self.max_workers = max_workers
        self.queue_cap = queue_cap
        self.ttl_seconds = ttl_seconds
        self.export_callable = export_callable
        self._jobs: dict[str, DesktopJob] = {}
        self._condition = threading.Condition()
        self._closed = False
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="c2a-desktop")

    @staticmethod
    def _validate_id(value: str) -> bool:
        return len(value) == 32 and all(char in _JOB_ID_CHARS for char in value)

    def submit(
        self,
        *,
        html: str | None = None,
        project_files: Mapping[str, bytes] | None = None,
        entry_path: str | None = None,
        icon_bytes: bytes | None = None,
        name: str,
        desktop_id: str,
        platform: str,
        format: str,
        lang: str | None = None,
        offline_bundle: bool = False,
        font_failure_policy: str = "strict",
        transparent: bool = False,
        always_on_top: bool = False,
        frameless: bool = False,
    ) -> DesktopJob:
        # Reuse the project's path, size, duplicate and entry validation for every
        # desktop input, while keeping the resulting package separate from APK.
        if project_files is not None:
            project = project_module.project_from_files(project_files, entry_path, allow_unselected=False)
        elif isinstance(html, str):
            project = project_module.project_from_files({"index.html": html.encode("utf-8")})
        else:
            raise C2AError("E0104", "An HTML file or project folder is required.")
        if project.entry_path is None:
            raise C2AError("E0104", "A desktop entry HTML file must be selected.")
        if not isinstance(name, str) or not name.strip():
            raise C2AError("E0104", "A desktop application name is required.")
        if not isinstance(desktop_id, str) or not desktop_id.strip():
            raise C2AError("E0104", "A desktop identifier is required.")
        if platform not in {"windows", "linux"}:
            raise C2AError("E0104", "Unsupported desktop platform.")
        if type(offline_bundle) is not bool:
            raise C2AError("E0104", "offline_bundle must be a boolean.")
        if not isinstance(font_failure_policy, str) or font_failure_policy not in {"strict", "warn-fallback"}:
            raise C2AError("E0104", "font_failure_policy must be strict or warn-fallback.")
        if any(type(value) is not bool for value in (transparent, always_on_top, frameless)):
            raise C2AError("E0104", "Desktop window options must be booleans.")
        if format not in {"folder", "zip", "tar.gz"}:
            raise C2AError("E0104", "Unsupported desktop output format.")
        selected_lang = resolve_language(lang) if lang is not None else "en"
        with self._condition:
            if self._closed:
                raise C2AError("E0001", "The desktop job server is shutting down.")
            pending = sum(job.status in {"queued", "running"} for job in self._jobs.values())
            if pending >= self.queue_cap:
                raise C2AError("E0701", "The desktop job queue is full.")
            job_id = uuid.uuid4().hex
            directory = self.storage_root / job_id
            directory.mkdir(parents=True)
            (directory / "input.html").write_bytes(project.files[project.entry_path])
            created_at = time.time()
            (directory / ".created_at").write_text(str(created_at), encoding="ascii")
            job = DesktopJob(
                job_id,
                directory,
                name.strip(),
                desktop_id.strip(),
                platform,
                format,
                selected_lang,
                created_at,
                offline_bundle=offline_bundle,
                font_failure_policy=font_failure_policy,
                transparent=transparent,
                always_on_top=always_on_top,
                frameless=frameless,
            )
            self._jobs[job_id] = job
            job.future = self._executor.submit(self._run, job, project, icon_bytes)
            return job

    def _run_exporter(self, job: DesktopJob, project: Any, icon_bytes: bytes | None) -> Any:
        exporter = self.export_callable
        if exporter is None:
            if desktop_export is None or not hasattr(desktop_export, "export_desktop"):
                raise C2AError("E0506", "Desktop export templates are unavailable.")
            exporter = desktop_export.export_desktop
        output_dir = job.directory / "output"
        output_path = output_dir.with_suffix(".tar.gz" if job.format == "tar.gz" else ".zip") if job.format != "folder" else output_dir
        values = {
            "html": (job.directory / "input.html").read_text(encoding="utf-8"),
            "project": project,
            "project_files": project.files,
            "entry_path": project.entry_path or "index.html",
            "name": job.name,
            "desktop_id": job.desktop_id,
            "platform": job.platform,
            "format": job.format,
            "output_dir": output_dir,
            "output_path": output_path,
            "lang": job.lang,
            "icon_bytes": icon_bytes,
            "offline_bundle": job.offline_bundle,
            "font_failure_policy": job.font_failure_policy,
            "transparent": job.transparent,
            "always_on_top": job.always_on_top,
            "frameless": job.frameless,
        }
        try:
            signature = inspect.signature(exporter)
            accepted = {key: value for key, value in values.items() if any(param.kind == inspect.Parameter.VAR_KEYWORD or key == param.name for param in signature.parameters.values())}
        except (TypeError, ValueError):
            accepted = values
        return exporter(**accepted)

    def _run(self, job: DesktopJob, project: Any, icon_bytes: bytes | None) -> None:
        with self._condition:
            job.status = "running"
        token = set_language(job.lang)
        try:
            result = self._run_exporter(job, project, icon_bytes)
            offline_report = getattr(result, "offline_report", None)
            if isinstance(offline_report, dict):
                job.offline_report = offline_report
            expected = job.directory / ("output.tar.gz" if job.format == "tar.gz" else "output.zip" if job.format == "zip" else "output")
            if result is None:
                candidate = expected
            elif isinstance(result, (str, Path)):
                candidate = Path(result)
            else:
                result_path = getattr(result, "output_path", None)
                if result_path is None:
                    result_path = getattr(result, "path", None)
                if not isinstance(result_path, (str, Path)):
                    raise C2AError("E0506", "Desktop exporter returned an invalid output path.")
                candidate = Path(result_path)
            try:
                job_root = job.directory.resolve(strict=True)
                resolved_expected = expected.resolve(strict=False)
                resolved_candidate = candidate.resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise C2AError("E0506", "Desktop exporter output is missing or inaccessible.") from exc
            if (
                candidate.is_symlink()
                or not resolved_candidate.is_relative_to(job_root)
                or resolved_candidate != resolved_expected
                or resolved_candidate == job_root
                or (job.format == "folder" and not resolved_candidate.is_dir())
                or (job.format != "folder" and not resolved_candidate.is_file())
            ):
                raise C2AError("E0506", "Desktop exporter returned an invalid output path.")
            job.result_path = resolved_candidate
            job.status = "done"
        except Exception as exc:  # noqa: BLE001 - every exception becomes visible error state
            code = str(getattr(exc, "code", "E0001"))
            message = str(getattr(exc, "msg", str(exc))) or type(exc).__name__
            job.error = {"code": code, "message": message}
            offline_report = getattr(exc, "offline_report", None)
            if isinstance(offline_report, dict):
                job.offline_report = offline_report
            job.status = "error"
        finally:
            reset_language(token)

    def get(self, job_id: str) -> DesktopJob | None:
        with self._condition:
            return self._jobs.get(job_id)

    def snapshot(self, job: DesktopJob) -> dict[str, Any]:
        result: dict[str, Any] = {"id": job.id, "status": job.status}
        if job.error is not None:
            result["error"] = dict(job.error)
        if job.offline_report is not None:
            result["report"] = {"offline": job.offline_report}
        return result

    def wait(self, job_id: str, timeout: float = 10.0) -> DesktopJob | None:
        job = self.get(job_id)
        if job is not None and job.future is not None:
            try:
                job.future.result(timeout=timeout)
            except (CancelledError, TimeoutError):
                return job
        return job

    def archive(self, job: DesktopJob) -> tuple[Path, str]:
        if job.status != "done" or job.result_path is None or not job.result_path.exists():
            raise C2AError("E0001", "Desktop output is not ready.")
        if job.result_path.is_file() and ((job.platform == "linux" and job.result_path.suffixes[-2:] == [".tar", ".gz"]) or (job.platform == "windows" and job.result_path.suffix == ".zip")):
            return job.result_path, "application/gzip" if job.platform == "linux" else "application/zip"
        base = job.directory / "download"
        if job.platform == "linux":
            target = base.with_suffix(".tar.gz")
            root = job.result_path if job.result_path.is_dir() else job.result_path.parent
            with tarfile.open(target, "w:gz") as archive:
                archive.add(root, arcname=root.name)
            return target, "application/gzip"
        target = base.with_suffix(".zip")
        root = job.result_path if job.result_path.is_dir() else job.result_path.parent
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            if root.is_dir():
                for item in root.rglob("*"):
                    if item.is_file():
                        archive.write(item, item.relative_to(root.parent).as_posix())
            else:
                archive.write(root, root.name)
        return target, "application/zip"

    def sweep_once(self, *, now: float | None = None) -> int:
        current = time.time() if now is None else now
        removed = 0
        with self._condition:
            for job_id, job in list(self._jobs.items()):
                if job.status in {"queued", "running"} or current - job.created_at < self.ttl_seconds:
                    continue
                shutil.rmtree(job.directory, ignore_errors=True)
                self._jobs.pop(job_id, None)
                removed += 1
        return removed

    def close(self) -> None:
        with self._condition:
            if self._closed:
                return
            self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
