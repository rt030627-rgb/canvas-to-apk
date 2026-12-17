"""Bounded, isolated background jobs for c2a's existing P1 build pipeline."""
from __future__ import annotations

import json
import multiprocessing
import os
import shutil
import signal
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from .. import build as build_module
from .. import project as project_module
from ..errors import C2AError
from ..i18n import (
    get_language,
    reset_language,
    resolve_language,
    set_language,
    translate,
    translate_value,
)
from ..state import package_lock

MAX_HTML_BYTES = 30 * 1024 * 1024
MAX_ICON_BYTES = 8 * 1024 * 1024
MAX_APK_BYTES = 20 * 1024 * 1024
MAX_ACTIVE_JOBS = 8
JOB_TTL_SECONDS = 60 * 60
SWEEP_INTERVAL_SECONDS = 60
JOB_TIMEOUT_SECONDS = 120
_IMAGE_MAX_PIXELS = 40_000_000
_JOB_ID_CHARS = frozenset("0123456789abcdef")

# Pillow's decompression-bomb threshold is process-local; set it in every
# spawned worker by assigning at module import as well as in the job child.
Image.MAX_IMAGE_PIXELS = _IMAGE_MAX_PIXELS

_PREVIEW_FIT_SCRIPT = b"""(() => {
  let pending = false;
  const fit = () => {
    pending = false;
    const root = document.documentElement;
    const body = document.body;
    if (!root || !body) return;
    body.style.setProperty("zoom", "1", "important");
    const viewportWidth = Math.max(1, root.clientWidth || window.innerWidth);
    const contentWidth = Math.max(viewportWidth, root.scrollWidth, body.scrollWidth);
    const scale = Math.min(1, viewportWidth / contentWidth);
    body.style.setProperty("zoom", String(scale), "important");
    root.style.setProperty("overflow-x", "hidden", "important");
  };
  const schedule = () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(fit);
  };
  document.addEventListener("DOMContentLoaded", () => {
    schedule();
    new MutationObserver(schedule).observe(document.body, {
      subtree: true, childList: true, characterData: true
    });
  }, { once: true });
  window.addEventListener("load", schedule, { once: true });
  window.addEventListener("resize", schedule, { passive: true });
})();"""

_PROGRESS = {
    "analyze": (10, "analyze"),
    "patch": (25, "patch"),
    "icon": (40, "icon"),
    "zip": (70, "pack"),
    "sign": (95, "sign"),
}


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _with_preview_fit(html: bytes) -> bytes:
    """Add width fitting only to the isolated browser preview, not the APK input."""
    script = b"<script>" + _PREVIEW_FIT_SCRIPT + b"</script>"
    lowered = html.lower()
    insertion = lowered.rfind(b"</body>")
    if insertion < 0:
        insertion = lowered.rfind(b"</html>")
    if insertion < 0:
        return html + script
    return html[:insertion] + script + html[insertion:]


def _append_event(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
        stream.flush()


def _job_build_process(
    job_dir_text: str,
    input_path_text: str,
    output_dir_text: str,
    preview_dir_text: str,
    work_dir_text: str,
    name: str,
    options: dict[str, Any],
    icon_path_text: str | None,
    build_callable: Callable[..., Any] | None,
    lang: str = "en",
    device_plan: dict[str, Any] | None = None,
) -> None:
    """Run one conversion in a disposable process; all entry points are picklable."""
    Image.MAX_IMAGE_PIXELS = _IMAGE_MAX_PIXELS
    job_dir = Path(job_dir_text)
    input_path = Path(input_path_text)
    output_dir = Path(output_dir_text)
    preview_dir = Path(preview_dir_text)
    work_dir = Path(work_dir_text)
    events_path = job_dir / "events.jsonl"
    result_path = job_dir / "result.json"
    build_fn = build_callable or build_module.build_apk
    language_token = set_language(lang)
    try:
        if os.name != "nt":
            # Isolate the disposable build and its compiler descendants from
            # the pool supervisor that must remain available for other jobs.
            os.setsid()
        build_options = build_module.BuildOptions(
            input_path=str(input_path),
            name=name,
            out=str(output_dir),
            engine="c",
            keep_work=True,
            yes=True,
            icon=icon_path_text,
            work_root=str(work_dir),
            max_apk_bytes=MAX_APK_BYTES,
            **options,
        )

        def on_step(item: Any) -> None:
            mapped = _PROGRESS.get(str(item.name))
            if mapped is None:
                return
            progress, stage = mapped
            _append_event(
                events_path,
                {
                    "event": "step",
                    "step": stage,
                    "status": str(item.status),
                    "progress": progress,
                    "message": str(item.detail),
                    "code": item.code,
                },
            )

        if build_callable is None:
            # build_apk locks the profile/package before metadata resolution,
            # then covers keystore creation, verification, and state save.
            if device_plan is not None:
                from .. import adb as adb_module

                result = adb_module.build_and_install(
                    build_options,
                    device_plan,
                    run_after_install=bool(device_plan.get("runAfterInstall")),
                    on_step=on_step,
                )
            else:
                result = build_module.build_apk(build_options, on_step=on_step)
        else:
            package, fresh_salt = build_module._package_and_salt(build_options)
            if build_options.fresh_package and build_options.package_salt is None:
                from dataclasses import replace

                build_options = replace(build_options, package_salt=fresh_salt)
            with package_lock(package):
                result = build_fn(build_options, on_step=on_step)

        if result.apk_path is None or not Path(result.apk_path).is_file():
            raise C2AError("E0506", "No APK artifact was produced.", "Check the build pipeline result.")
        apk_path = Path(result.apk_path)
        apk_bytes = apk_path.stat().st_size
        if apk_bytes > MAX_APK_BYTES:
            apk_path.unlink(missing_ok=True)
            raise C2AError(
                "E0506",
                f"The output APK exceeds 20MB: {apk_bytes} bytes",
                "Reduce the input and build again at 20MB or less.",
            )

        warnings = result.report.get("warnings", [])
        for warning in warnings:
            if warning.get("severity") in {"warn", "error"}:
                _append_event(
                    events_path,
                    {
                        "event": "warn",
                        "code": warning.get("code"),
                        "message": warning.get("detail", ""),
                    },
                )

        preview_source = result.work_path / "index.html" if result.work_path else None
        if preview_source and preview_source.is_file():
            preview_dir.mkdir(parents=True, exist_ok=True)
            (preview_dir / "index.html").write_bytes(_with_preview_fit(preview_source.read_bytes()))
        _atomic_json(
            result_path,
            {
                "ok": True,
                "report": result.report,
                "apk_path": str(apk_path),
            },
        )
    except Exception as exc:  # noqa: BLE001 - contain any build failure to this disposable child
        code = getattr(exc, "code", "E0001")
        message = getattr(exc, "msg", str(exc)) or str(exc)
        try:
            error = {"code": str(code), "message": str(message)}
            offline_report = getattr(exc, "offline_report", None)
            if isinstance(offline_report, dict):
                error["offline_report"] = offline_report
            _atomic_json(result_path, {"ok": False, "error": error})
        except OSError:
            pass
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        reset_language(language_token)


def _run_in_pool(
    job_dir_text: str,
    input_path_text: str,
    output_dir_text: str,
    preview_dir_text: str,
    work_dir_text: str,
    name: str,
    options: dict[str, Any],
    icon_path_text: str | None,
    build_callable: Callable[..., Any] | None,
    lang: str = "en",
    device_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pool supervisor: one task per disposable child, so a killed build is isolated."""
    job_dir = Path(job_dir_text)
    child = multiprocessing.get_context("spawn").Process(
        target=_job_build_process,
        args=(
            job_dir_text,
            input_path_text,
            output_dir_text,
            preview_dir_text,
            work_dir_text,
            name,
            options,
            icon_path_text,
            build_callable,
            lang,
            device_plan,
        ),
        name=f"c2a-build-{job_dir.name[:8]}",
    )
    if os.name != "nt":
        # The disposable build child owns all subprocesses created by the
        # build pipeline; kill its process group on timeout.
        child.daemon = False
    child.start()
    _atomic_json(job_dir / "worker.json", {"pid": child.pid, "started_at": time.time()})
    child.join()
    result_path = job_dir / "result.json"
    if child.exitcode == 0 and result_path.is_file():
        try:
            return json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass
    return {"ok": False, "exitcode": child.exitcode}


@dataclass
class Job:
    id: str
    directory: Path
    created_at: float
    name: str
    options: dict[str, Any]
    input_path: Path | None = None
    device_plan: dict[str, Any] | None = None
    lang: str = "en"
    status: str = "queued"
    progress: int = 0
    report: dict[str, Any] | None = None
    apk_path: Path | None = None
    error: dict[str, Any] | None = None
    offline_report: dict[str, Any] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    future: Future[dict[str, Any]] | None = None
    worker_pid: int | None = None
    worker_started_at: float | None = None
    event_offset: int = 0
    timed_out: bool = False


class JobManager:
    """In-memory job index, persistent bounded pool, TTL sweeper, and shutdown cleanup."""

    def __init__(
        self,
        storage_root: Path,
        *,
        max_workers: int | None = None,
        max_jobs: int = MAX_ACTIVE_JOBS,
        timeout_seconds: float = JOB_TIMEOUT_SECONDS,
        ttl_seconds: float = JOB_TTL_SECONDS,
        sweep_interval: float = SWEEP_INTERVAL_SECONDS,
        build_callable: Callable[..., Any] | None = None,
    ) -> None:
        self.storage_root = Path(storage_root).resolve()
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self.max_workers = max_workers or max(1, (os.cpu_count() or 1) // 2)
        self.max_jobs = max_jobs
        self.timeout_seconds = timeout_seconds
        self.ttl_seconds = ttl_seconds
        self.sweep_interval = sweep_interval
        self.build_callable = build_callable
        self._jobs: dict[str, Job] = {}
        self._queue: list[str] = []
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._closed = False
        self._executor = ProcessPoolExecutor(
            max_workers=self.max_workers,
            max_tasks_per_child=1,
            mp_context=multiprocessing.get_context("spawn"),
        )
        self.sweep_once()
        self._monitor_thread = threading.Thread(target=self._monitor, name="c2a-job-monitor", daemon=True)
        self._sweeper_thread = threading.Thread(target=self._sweep_loop, name="c2a-job-sweeper", daemon=True)
        self._monitor_thread.start()
        self._sweeper_thread.start()

    def submit(
        self,
        *,
        html_bytes: bytes | None,
        name: str,
        options: dict[str, Any],
        project_files: dict[str, bytes] | None = None,
        zip_bytes: bytes | None = None,
        entry: str | None = None,
        icon_bytes: bytes | None = None,
        icon_suffix: str = ".png",
        lang: str | None = None,
        device_plan: dict[str, Any] | None = None,
    ) -> Job:
        if html_bytes is not None and len(html_bytes) > MAX_HTML_BYTES:
            raise C2AError("E0703", "The HTML input exceeds 30MB.", "Reduce the HTML to 30MB or less.")
        if project_files is not None and zip_bytes is not None:
            raise C2AError("E0104", "Choose one project input type.", "Upload either a folder or a ZIP project.")
        validated_project = project_module.project_from_files(project_files, entry) if project_files is not None else None
        if zip_bytes is not None:
            project_module.project_from_zip_bytes(zip_bytes, entry)
        if html_bytes is None and validated_project is None and zip_bytes is None:
            raise C2AError("E0104", "An HTML or project input is required.", "Select an HTML file, folder, or ZIP project.")
        if icon_bytes is not None and len(icon_bytes) > MAX_ICON_BYTES:
            raise C2AError("E0703", "The icon input exceeds 8MB.", "Reduce the icon file size.")

        with self._condition:
            if self._closed:
                raise C2AError("E0001", "The job server is shutting down.", "Restart c2a serve.")
            active = sum(job.status in {"queued", "running"} for job in self._jobs.values())
            if active >= self.max_jobs:
                raise C2AError("E0701", f"The job queue is full (maximum {self.max_jobs} jobs).", "Try again shortly.")

            job_id = uuid.uuid4().hex
            directory = self.storage_root / job_id
            input_dir = directory / "input"
            output_dir = directory / "out"
            preview_dir = directory / "preview"
            input_dir.mkdir(parents=True)
            output_dir.mkdir()
            preview_dir.mkdir()
            created_at = time.time()
            (directory / ".created_at").write_text(str(created_at), encoding="ascii")
            job_options = dict(options)
            if validated_project is not None:
                input_path = input_dir / "project"
                input_path.mkdir()
                for project_path, contents in validated_project.files.items():
                    destination = input_path.joinpath(*project_path.split("/"))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(contents)
                job_options["entry"] = validated_project.entry_path
            elif zip_bytes is not None:
                input_path = input_dir / "input.zip"
                input_path.write_bytes(zip_bytes)
                job_options["entry"] = entry
            else:
                assert html_bytes is not None
                input_path = input_dir / "input.html"
                input_path.write_bytes(html_bytes)
            icon_path: Path | None = None
            if icon_bytes is not None:
                icon_path = input_dir / f"icon{icon_suffix}"
                icon_path.write_bytes(icon_bytes)

            selected_language = get_language() if lang is None else resolve_language(lang)
            if selected_language not in {"en", "ko"}:
                selected_language = "en"
            job = Job(
                id=job_id,
                directory=directory,
                created_at=created_at,
                name=name,
                options=job_options,
                input_path=input_path,
                device_plan=dict(device_plan) if device_plan is not None else None,
                lang=selected_language,
            )
            self._jobs[job_id] = job
            self._queue.append(job_id)
            self._publish_locked(job, "step", step="queued", status="queued", progress=0, message="Request received.")
            self._dispatch_locked()
            self._condition.notify_all()
            return job

    def _dispatch_locked(self) -> None:
        if self._closed:
            return
        active_workers = sum(
            job.future is not None and not job.future.done()
            for job in self._jobs.values()
            if job.status in {"queued", "running"}
        )
        slots = max(0, self.max_workers - active_workers)
        while slots and self._queue:
            job_id = self._queue.pop(0)
            job = self._jobs.get(job_id)
            if job is None or job.status != "queued":
                continue
            input_path = job.input_path or job.directory / "input" / "input.html"
            output_dir = job.directory / "out"
            preview_dir = job.directory / "preview"
            work_dir = job.directory / "work"
            icon_path = next((item for item in (job.directory / "input").glob("icon.*")), None)
            try:
                job.future = self._executor.submit(
                    _run_in_pool,
                    str(job.directory),
                    str(input_path),
                    str(output_dir),
                    str(preview_dir),
                    str(work_dir),
                    job.name,
                    job.options,
                    str(icon_path) if icon_path else None,
                    self.build_callable,
                    job.lang,
                    job.device_plan,
                )
            except (OSError, RuntimeError, ValueError) as exc:  # pool startup failure is confined to this job
                self._fail_locked(job, "E0001", f"Failed to start the worker: {exc}")
            slots -= 1

    def _publish_locked(self, job: Job, event: str, **data: Any) -> None:
        translated = translate_value(data, job.lang)
        # Event status values are consumed by clients as protocol data.  Keep
        # them stable while still translating human-facing message fields.
        if isinstance(translated, dict) and "status" in data:
            translated["status"] = data["status"]
        payload = {"event": event, "id": job.id, **translated}
        job.events.append(payload)
        self._condition.notify_all()

    def _publish(self, job: Job, event: str, **data: Any) -> None:
        with self._condition:
            self._publish_locked(job, event, **data)

    def _refresh_worker_locked(self, job: Job) -> None:
        marker = job.directory / "worker.json"
        if job.worker_pid is not None or not marker.is_file():
            return
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            job.worker_pid = int(data["pid"])
            job.worker_started_at = float(data["started_at"])
            job.status = "running"
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return

    def _collect_events_locked(self, job: Job) -> None:
        path = job.directory / "events.jsonl"
        if not path.is_file():
            return
        try:
            with path.open("rb") as stream:
                stream.seek(job.event_offset)
                while True:
                    line = stream.readline()
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        break
                    job.event_offset = stream.tell()
                    item = json.loads(line.decode("utf-8"))
                    event = item.pop("event", "step")
                    if event == "step":
                        job.progress = max(job.progress, int(item.get("progress", 0)))
                    self._publish_locked(job, event, **item)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            return

    def _timeout_locked(self, job: Job) -> None:
        if (
            job.status not in {"queued", "running"}
            or job.worker_pid is None
            or job.worker_started_at is None
            or job.timed_out
            or time.time() - job.worker_started_at < self.timeout_seconds
        ):
            return
        job.timed_out = True
        _kill_process(job.worker_pid)

    def _finish_locked(self, job: Job) -> None:
        assert job.future is not None
        self._refresh_worker_locked(job)
        self._collect_events_locked(job)
        try:
            result = job.future.result()
        except Exception as exc:  # noqa: BLE001 - surface any pool failure as a job error
            result = {"ok": False, "error": {"code": "E0001", "message": f"Worker process error: {exc}"}}
        if job.timed_out:
            self._fail_locked(job, "E0702", "The job exceeded 120 seconds, so the worker process was terminated.")
        elif result.get("ok"):
            job.report = result.get("report")
            job.apk_path = Path(result["apk_path"])
            job.status = "done"
            job.progress = 100
            self._publish_locked(job, "done", step="done", status="done", progress=100, message="Conversion completed.")
        else:
            error = result.get("error") or {}
            code = str(error.get("code") or "E0001")
            message = str(error.get("message") or f"The worker process exited unexpectedly (exit={result.get('exitcode')}).")
            offline_report = error.get("offline_report")
            self._fail_locked(
                job,
                code,
                message,
                offline_report=offline_report if isinstance(offline_report, dict) else None,
            )

    def _fail_locked(
        self,
        job: Job,
        code: str,
        message: str,
        *,
        offline_report: dict[str, Any] | None = None,
    ) -> None:
        if job.status in {"done", "error"}:
            return
        job.status = "error"
        message = translate(message, job.lang)
        job.error = {"code": code, "message": message}
        job.offline_report = offline_report
        self._publish_locked(
            job,
            "error",
            status="error",
            progress=job.progress,
            code=code,
            message=message,
            offlineReport=offline_report,
        )
        self._publish_locked(job, "done", step="done", status="error", progress=job.progress)

    def _monitor(self) -> None:
        while not self._stop.is_set():
            with self._condition:
                for job in list(self._jobs.values()):
                    if job.status not in {"queued", "running"}:
                        continue
                    self._refresh_worker_locked(job)
                    self._collect_events_locked(job)
                    self._timeout_locked(job)
                    if job.future is not None and job.future.done():
                        self._finish_locked(job)
                self._dispatch_locked()
                self._condition.wait(timeout=0.05)

    def _sweep_loop(self) -> None:
        while not self._stop.wait(self.sweep_interval):
            self.sweep_once()

    def sweep_once(self, *, now: float | None = None) -> int:
        current = time.time() if now is None else now
        removed = 0
        with self._condition:
            for directory in self.storage_root.iterdir():
                if not directory.is_dir() or len(directory.name) != 32 or any(ch not in _JOB_ID_CHARS for ch in directory.name):
                    continue
                job = self._jobs.get(directory.name)
                if job is not None and job.status in {"queued", "running"}:
                    continue
                marker = directory / ".created_at"
                try:
                    created_at = float(marker.read_text(encoding="ascii")) if marker.is_file() else directory.stat().st_mtime
                except (OSError, ValueError):
                    created_at = directory.stat().st_mtime
                if current - created_at < self.ttl_seconds:
                    continue
                shutil.rmtree(directory, ignore_errors=True)
                self._jobs.pop(directory.name, None)
                removed += 1
        return removed

    def _kill_all_workers(self) -> None:
        with self._condition:
            for job in self._jobs.values():
                self._refresh_worker_locked(job)
                if job.worker_pid is not None and job.status in {"queued", "running"}:
                    _kill_process(job.worker_pid)

    def close(self) -> None:
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._stop.set()
            for job in self._jobs.values():
                if job.future is not None:
                    job.future.cancel()
            self._condition.notify_all()
        self._monitor_thread.join(timeout=1)
        self._sweeper_thread.join(timeout=1)
        self._kill_all_workers()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self._kill_all_workers()
            with self._condition:
                pending = [job.future for job in self._jobs.values() if job.future is not None and not job.future.done()]
            if not pending:
                break
            time.sleep(0.05)
        with self._condition:
            pending = [job.future for job in self._jobs.values() if job.future is not None and not job.future.done()]
        if pending:
            processes = list((getattr(self._executor, "_processes", None) or {}).values())
            for process in processes:
                if process.is_alive():
                    process.kill()
            self._kill_all_workers()
        self._executor.shutdown(wait=True, cancel_futures=True)
        with self._condition:
            for job in self._jobs.values():
                if job.status in {"queued", "running"}:
                    self._fail_locked(job, "E0001", "The job was stopped because the server shut down.")
            # Never delete arbitrary valid-looking directories in the storage
            # root: only paths belonging to this manager's own job index are
            # eligible for shutdown cleanup.
            owned = {job.directory.resolve() for job in self._jobs.values()}
            for directory in owned:
                if directory.parent == self.storage_root and directory.is_dir():
                    shutil.rmtree(directory, ignore_errors=True)
            self._jobs.clear()
            self._queue.clear()

    def get(self, job_id: str) -> Job | None:
        with self._condition:
            return self._jobs.get(job_id)

    def snapshot(self, job: Job) -> dict[str, Any]:
        with self._condition:
            result: dict[str, Any] = {"id": job.id, "status": job.status, "progress": job.progress}
            if job.report is not None:
                result["report"] = job.report
            if job.error is not None:
                result["error"] = dict(job.error)
            if job.offline_report is not None:
                result["report"] = {"offline": job.offline_report}
            return result

    def events_since(self, job_id: str, offset: int, timeout: float = 15.0) -> tuple[list[dict[str, Any]], bool]:
        with self._condition:
            job = self._jobs.get(job_id)
            if job is None:
                return [], True
            if offset >= len(job.events) and job.status not in {"done", "error"}:
                self._condition.wait(timeout=timeout)
            items = list(job.events[offset:])
            terminal = job.status in {"done", "error"} and offset + len(items) >= len(job.events)
            return items, terminal


def _kill_process(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            # taskkill /T reaches grandchildren when a build tool spawned its
            # own compiler or Java process. CREATE_NO_WINDOW avoids a console
            # flash on desktop Windows.
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            try:
                # The disposable build child owns its session, so killing its
                # process group does not kill the pool supervisor.
                pgid = os.getpgid(pid)
                if pgid > 1 and pgid != os.getpgrp():
                    os.killpg(pgid, signal.SIGKILL)
                else:
                    os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except OSError:
                os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def report_summary(report: dict[str, Any], *, language: str | None = None) -> dict[str, Any]:
    """Select report fields intended for the compact UI card."""
    analysis = report.get("analysis") or {}
    result = {
        "build": report.get("build", {}),
        "title": (report.get("input") or {}).get("title"),
        "hosts": analysis.get("hosts", []),
        "warnings": report.get("warnings", []),
        "offline": report.get("offline", {}),
        "icon": report.get("icon", {}),
        "apk": report.get("apk"),
        "patches": report.get("patches", {}),
        "theme": report.get("theme", {}),
        "metadata": report.get("metadata", {}),
        "device": report.get("device"),
    }
    return translate_value(result, language)
