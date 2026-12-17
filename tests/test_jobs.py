from __future__ import annotations

import gc
import json
import multiprocessing
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from c2a import cli as cli_module
from c2a import profiles, state
from c2a.build import package_for_name
from c2a.errors import C2AError
from c2a.web import jobs as jobs_module
from c2a.web.jobs import (
    JOB_TIMEOUT_SECONDS,
    JOB_TTL_SECONDS,
    MAX_ACTIVE_JOBS,
    MAX_APK_BYTES,
    MAX_HTML_BYTES,
    SWEEP_INTERVAL_SECONDS,
    JobManager,
    _kill_process,
)
from c2a.web.server import create_app
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ANDROID_SDK = Path(os.environ.get("ANDROID_HOME", str(Path.home() / "Android" / "Sdk")))
BASE = "http://127.0.0.1:9000"
TOKEN = "p2-2-job-test-token"


def _headers() -> dict[str, str]:
    return {
        "Host": "127.0.0.1:9000",
        "Origin": BASE,
        "Sec-Fetch-Site": "same-origin",
    }


def _set_real_build_environment(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("C2A_HOME", str(home))
    monkeypatch.setenv("ANDROID_HOME", str(ANDROID_SDK))


def test_disposable_build_has_its_own_session_not_the_pool_supervisor(tmp_path: Path) -> None:
    if os.name == "nt" or not hasattr(os, "getpgrp"):
        pytest.skip("POSIX session isolation test")
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_fake_build)
    try:
        job = _wait(manager, _submit(manager, "isolated worker").id)
        assert job.status == "done"
        assert job.report is not None
        worker = job.report["build"]
        assert worker["workerGroup"] == worker["workerPid"]
        assert worker["workerGroup"] != os.getpgrp()
    finally:
        manager.close()


def test_default_worker_pool_uses_half_cpus_and_one_task_per_child(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", build_callable=_fake_build)
    try:
        assert manager.max_workers == max(1, (os.cpu_count() or 1) // 2)
        assert manager._executor._max_tasks_per_child == 1
    finally:
        manager.close()


def test_cli_serve_uses_c2a_home_jobs_root_and_closes_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    monkeypatch.setattr(state, "home_dir", lambda: home)
    captured: dict[str, object] = {}

    class FakeJobs:
        closed = False

        def close(self) -> None:
            self.closed = True

    jobs = FakeJobs()

    class FakePreview:
        def __init__(
            self,
            host: str,
            port: int,
            storage_root: Path,
            ui_origin: str,
            *,
            allowed_hosts: set[str],
            session_id: str,
        ) -> None:
            captured["preview"] = (host, port, storage_root, ui_origin, allowed_hosts, session_id)

        def start(self) -> None:
            captured["preview_started"] = True

        def close(self) -> None:
            captured["preview_closed"] = True

    def close_resources() -> None:
        jobs.close()
        captured["resources_closed"] = True

    def fake_create_app(**kwargs):
        captured["app_args"] = kwargs
        return SimpleNamespace(
            state=SimpleNamespace(
                storage_root=Path(kwargs["storage_root"]),
                token="test-token",
                jobs=jobs,
                allowed_hosts={"localhost:9000", "127.0.0.1:9000"},
                session_id="test-session",
                close_resources=close_resources,
            )
        )

    import c2a.web.preview as preview_module
    import c2a.web.server as server_module
    import uvicorn

    monkeypatch.setattr(preview_module, "PreviewServer", FakePreview)
    monkeypatch.setattr(server_module, "create_app", fake_create_app)
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: captured.update({"uvicorn": kwargs}))

    assert cli_module.main(["serve", "--port", "9000"]) == 0
    app_args = captured["app_args"]
    assert app_args["storage_root"] == home / "web" / "jobs"
    assert captured["preview"][2] == home / "web" / "jobs"
    assert captured["preview_started"] is True
    assert captured["preview_closed"] is True
    assert captured["resources_closed"] is True
    assert jobs.closed is True


def _submit(
    manager: JobManager,
    name: str,
    html: str = "<html><body>gate</body></html>",
    options: dict[str, object] | None = None,
):
    return manager.submit(html_bytes=html.encode("utf-8"), name=name, options=options or {})


def _wait(manager: JobManager, job_id: str, timeout: float = 120.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = manager.get(job_id)
        assert job is not None, f"job {job_id} was removed before completion"
        if job.status in {"done", "error"}:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish within {timeout} seconds")


def _wait_workers(manager: JobManager, jobs, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(job.worker_pid is not None for job in jobs):
            return
        time.sleep(0.02)
    raise AssertionError("worker process ids were not published")


def _read_rss_bytes() -> int:
    status = Path("/proc/self/status").read_text(encoding="ascii")
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) * 1024
    raise AssertionError("VmRSS is missing from /proc/self/status")


def _fake_build(options, *, on_step=None):
    input_text = Path(options.input_path).read_text(encoding="utf-8")
    if "hold" in input_text:
        release = Path(options.input_path).parents[2] / "release"
        deadline = time.monotonic() + 30
        while not release.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
    if on_step is not None:
        for name in ("analyze", "patch", "icon", "zip", "sign"):
            on_step(SimpleNamespace(name=name, status="ok", detail=f"{name} complete", code=None))
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    apk = out / "fake.apk"
    apk.write_bytes(b"signed-fake-apk")
    work = Path(options.work_root) / "fake-work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "index.html").write_text("<html><body>preview</body></html>", encoding="utf-8")
    report = {
        "build": {
            "package": "app.c2a.fake000000",
            "versionCode": 1,
            "workerPid": os.getpid(),
            "workerGroup": os.getpgrp() if hasattr(os, "getpgrp") else None,
        },
        "input": {"title": "fake"},
        "analysis": {"hosts": []},
        "warnings": [],
        "offline": {"hosts": []},
        "icon": {"source": "fake"},
        "apk": {"bytes": apk.stat().st_size},
        "patches": {},
        "theme": {},
    }
    return SimpleNamespace(
        report=report,
        report_path=out / "fake.report.json",
        apk_path=apk,
        work_path=work,
        steps=(),
    )


def _blocking_build(options, *, on_step=None):
    time.sleep(30)
    raise AssertionError("the blocking build should be terminated by the test")


def _run_pool_supervisor_for_test(job_dir: str) -> None:
    directory = Path(job_dir)
    result = jobs_module._run_in_pool(
        str(directory),
        str(directory / "input" / "input.html"),
        str(directory / "out"),
        str(directory / "preview"),
        str(directory / "work"),
        "pool supervisor isolation",
        {},
        None,
        _blocking_build,
    )
    (directory / "supervisor-result.json").write_text(json.dumps(result), encoding="utf-8")


def _oversize_build(options, *, on_step=None):
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    apk = out / "oversize.apk"
    with apk.open("wb") as stream:
        stream.truncate(MAX_APK_BYTES + 1)
    return SimpleNamespace(
        report={"warnings": []},
        report_path=out / "report.json",
        apk_path=apk,
        work_path=None,
        steps=(),
    )


def _wait_for_release(manager: JobManager, root: Path, jobs, *, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        active = sum(job.worker_pid is not None and job.status == "running" for job in jobs)
        if active >= min(2, len(jobs)):
            break
        time.sleep(0.02)
    else:
        raise AssertionError("the bounded worker slots did not start")
    (root / "release").write_text("release", encoding="ascii")


def test_job_manager_uses_canonical_limits_and_enforces_30mb_html_limit(tmp_path: Path) -> None:
    assert MAX_ACTIVE_JOBS == 8
    assert JOB_TIMEOUT_SECONDS == 120
    assert JOB_TTL_SECONDS == 60 * 60
    assert SWEEP_INTERVAL_SECONDS == 60
    assert MAX_HTML_BYTES == 30 * 1024 * 1024
    assert MAX_APK_BYTES == 20 * 1024 * 1024
    assert Image.MAX_IMAGE_PIXELS == 40_000_000

    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=1, build_callable=_fake_build)
    try:
        with pytest.raises(C2AError) as raised:
            manager.submit(
                html_bytes=b"x" * (MAX_HTML_BYTES + 1),
                name="too large",
                options={},
            )
        assert raised.value.code == "E0703"
        assert list(root.iterdir()) == []

        prefix, suffix = b"<html>", b"</html>"
        accepted = _wait(
            manager,
            manager.submit(
                html_bytes=prefix + b"x" * (MAX_HTML_BYTES - len(prefix) - len(suffix)) + suffix,
                name="at limit",
                options={},
            ).id,
        )
        assert accepted.status == "done"
    finally:
        manager.close()


def test_three_concurrent_real_builds_succeed_with_each_progress_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    _set_real_build_environment(monkeypatch, home)
    manager = JobManager(home / "web" / "jobs", max_workers=2)
    try:
        jobs = [_submit(manager, f"G2 Concurrent {number}", options={"fresh_package": True}) for number in range(3)]
        assert all(job.directory.parent == home / "web" / "jobs" for job in jobs)
        finished = [_wait(manager, job.id) for job in jobs]
        assert all(job.status == "done" for job in finished), [
            {"id": job.id, "status": job.status, "error": job.error} for job in finished
        ]
        assert all(job.apk_path is not None and job.apk_path.is_file() for job in finished)
        for job in finished:
            progress = [
                event["progress"]
                for event in job.events
                if event.get("event") in {"step", "done"} and "progress" in event
            ]
            assert progress == [0, 10, 25, 40, 70, 95, 100]
    finally:
        manager.close()


def test_nine_active_jobs_return_one_http_429_e0701_and_eight_complete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "c2a.web.server.toolchain_module.toolchain_status",
        lambda: {"ready": True, "source": "system", "missing": [], "tools": {}, "metadata": None},
    )
    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=2, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        jobs = [_submit(manager, f"Queue {number}", "hold") for number in range(8)]
        response = client.post(
            "/api/jobs",
            headers=_headers(),
            json={"html": "<html>ninth</html>", "name": "Ninth"},
        )
        assert response.status_code == 429
        assert response.json()["error"] == "E0701"
        _wait_for_release(manager, root, jobs)
        finished = [_wait(manager, job.id) for job in jobs]
        assert all(job.status == "done" for job in finished)
    assert not [item for item in root.iterdir() if item.is_dir()]


def test_killing_one_worker_errors_only_its_job_and_server_stays_alive(tmp_path: Path) -> None:
    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=2, build_callable=_fake_build)
    app = create_app(host="127.0.0.1", port=9000, token=TOKEN, job_manager=manager)
    with TestClient(app, base_url=BASE) as client:
        client.get("/?t=" + TOKEN, follow_redirects=False)
        victim = _submit(manager, "Kill victim", "hold")
        survivor = _submit(manager, "Survivor")
        _wait_workers(manager, [victim, survivor])
        assert victim.worker_pid is not None
        os.kill(victim.worker_pid, signal.SIGKILL)
        (root / "release").write_text("release", encoding="ascii")
        victim_done = _wait(manager, victim.id)
        survivor_done = _wait(manager, survivor.id)
        assert victim_done.status == "error"
        assert survivor_done.status == "done"
        health = client.get("/api/health", headers={**_headers(), "Authorization": f"Bearer {TOKEN}"})
        assert health.status_code == 200
        assert health.json()["ok"] is True
    assert not [item for item in root.iterdir() if item.is_dir()]


def test_killing_build_process_group_leaves_pool_supervisor_alive(tmp_path: Path) -> None:
    if os.name == "nt" or not hasattr(os, "killpg"):
        pytest.skip("POSIX process-group isolation test")
    job_dir = tmp_path / "job"
    (job_dir / "input").mkdir(parents=True)
    (job_dir / "input" / "input.html").write_text("<html/>", encoding="utf-8")
    (job_dir / "out").mkdir()
    (job_dir / "preview").mkdir()
    supervisor = multiprocessing.get_context("spawn").Process(
        target=_run_pool_supervisor_for_test,
        args=(str(job_dir),),
    )
    supervisor.start()
    try:
        marker = job_dir / "worker.json"
        deadline = time.monotonic() + 10
        while not marker.is_file() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.is_file(), "build worker PID was not published"
        worker_pid = int(json.loads(marker.read_text(encoding="utf-8"))["pid"])
        _kill_process(worker_pid)
        supervisor.join(timeout=10)
        assert supervisor.exitcode == 0
        result = json.loads((job_dir / "supervisor-result.json").read_text(encoding="utf-8"))
        assert result["ok"] is False
    finally:
        if supervisor.is_alive():
            supervisor.kill()
            supervisor.join(timeout=5)


def test_timeout_terminates_worker_and_returns_e0702(tmp_path: Path) -> None:
    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=1, timeout_seconds=0.25, build_callable=_fake_build)
    try:
        job = _submit(manager, "Timed out", "hold")
        _wait_workers(manager, [job])
        finished = _wait(manager, job.id, timeout=10)
        assert finished.status == "error"
        assert finished.error is not None
        assert finished.error["code"] == "E0702"
    finally:
        (root / "release").write_text("release", encoding="ascii")
        manager.close()


def test_kill_process_terminates_a_child_in_the_same_process_group() -> None:
    if os.name == "nt" or not Path("/proc").is_dir():
        pytest.skip("POSIX process-group test requires /proc")
    child_code = "import time; time.sleep(30)"
    parent_code = (
        "import subprocess,sys,time; "
        "child=subprocess.Popen([sys.executable,'-c',sys.argv[1]]); "
        "print(child.pid,flush=True); time.sleep(30)"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", parent_code, child_code],
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        assert parent.stdout is not None
        child_pid = int(parent.stdout.readline())
        _kill_process(parent.pid)
        parent.wait(timeout=5)

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                stat = Path(f"/proc/{child_pid}/stat").read_text(encoding="ascii")
            except (FileNotFoundError, ProcessLookupError):
                break
            state_code = stat.rsplit(")", 1)[1].strip().split()[0]
            if state_code == "Z":
                break
            time.sleep(0.05)
        else:
            raise AssertionError("child process survived process-group termination")
    finally:
        if parent.poll() is None:
            _kill_process(parent.pid)
            parent.wait(timeout=5)
        if parent.stdout is not None:
            parent.stdout.close()


def test_windows_kill_uses_taskkill_tree_without_console(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(jobs_module.os, "name", "nt")
    monkeypatch.setattr(jobs_module.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(
        jobs_module.subprocess,
        "run",
        lambda command, **kwargs: captured.update(command=command, **kwargs),
    )

    _kill_process(4321)

    assert captured["command"] == ["taskkill", "/PID", "4321", "/T", "/F"]
    assert captured["creationflags"] == 0x08000000


def test_close_removes_only_job_directories_owned_by_manager(tmp_path: Path) -> None:
    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=1, build_callable=_fake_build)
    job = _wait(manager, _submit(manager, "owned job").id)
    external = root / ("a" * 32)
    external.mkdir()
    (external / ".created_at").write_text(str(time.time()), encoding="ascii")

    manager.close()

    assert not job.directory.exists()
    assert external.is_dir()


def test_twenty_conversions_leave_no_directories_older_than_sixty_minutes(tmp_path: Path) -> None:
    root = tmp_path / "jobs"
    manager = JobManager(root, max_workers=1, build_callable=_fake_build)
    try:
        finished = [
            _wait(manager, _submit(manager, f"TTL conversion {number}").id)
            for number in range(20)
        ]
        assert all(job.status == "done" for job in finished)
        expired_at = str(time.time() - JOB_TTL_SECONDS - 1)
        for job in finished:
            (job.directory / ".created_at").write_text(expired_at, encoding="ascii")
        assert manager.sweep_once() == 20
        assert list(root.iterdir()) == []
    finally:
        manager.close()


def test_output_apk_over_twenty_mb_fails_with_e0506_and_is_removed(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_workers=1, build_callable=_oversize_build)
    try:
        job = _wait(manager, manager.submit(html_bytes=b"<html/>", name="Oversize", options={}).id)
        assert job.status == "error"
        assert job.error is not None
        assert job.error["code"] == "E0506"
        assert not list((job.directory / "out").glob("*.apk"))
    finally:
        manager.close()


def test_ten_consecutive_real_builds_keep_server_rss_growth_under_100mb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    _set_real_build_environment(monkeypatch, home)
    manager = JobManager(home / "web" / "jobs", max_workers=1)
    profile = profiles.create_profile(package_for_name("G2 RSS sequence"), "G2 RSS sequence")
    profile_options = {"profile_id": profile["profile_id"]}
    try:
        gc.collect()
        before = _read_rss_bytes()
        jobs = []
        for number in range(10):
            job = _submit(
                manager,
                "G2 RSS sequence",
                f"<html><body>{number}</body></html>",
                options=profile_options,
            )
            finished = _wait(manager, job.id)
            assert finished.status == "done", finished.error
            jobs.append(finished)
        gc.collect()
        time.sleep(0.25)
        after = _read_rss_bytes()
        assert after - before < 100 * 1024 * 1024
        assert [job.report["apk"]["versionCode"] for job in jobs] == list(range(1, 11))
    finally:
        manager.close()


def test_b12_same_package_versions_and_keystore_are_serialized_and_other_packages_are_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "c2a-home"
    _set_real_build_environment(monkeypatch, home)
    manager = JobManager(home / "web" / "jobs", max_workers=2)
    try:
        same_name = "G2 Same Package"
        same_package = package_for_name(same_name)
        same_profile = profiles.create_profile(same_package, same_name)
        same_options = {"profile_id": same_profile["profile_id"]}
        same_jobs = [_submit(manager, same_name, options=same_options), _submit(manager, same_name, options=same_options)]
        same_done = [_wait(manager, job.id) for job in same_jobs]
        assert all(job.status == "done" for job in same_done)
        same_versions = sorted(job.report["apk"]["versionCode"] for job in same_done)
        assert same_versions == [1, 2]
        same_pkg = package_for_name(same_name)
        same_key = home / "keys" / f"{same_pkg}.p12"
        assert same_key.is_file()
        same_certificates = {job.report["apk"]["certSha256"] for job in same_done}
        assert len(same_certificates) == 1
        assert state.load(same_pkg)["versionCode"] == 2
        assert state.state_dir() / f"{same_pkg}.json" == home / "state" / f"{same_pkg}.json"
        assert (home / "locks" / f"{same_pkg}.lock").is_file()
        assert len(list((home / "keys").glob("*.p12"))) == 1

        names = ("G2 Different Alpha", "G2 Different Beta")
        different_profiles = {
            name: profiles.create_profile(package_for_name(name), name)
            for name in names
        }
        different_jobs = [
            _submit(manager, name, options={"profile_id": different_profiles[name]["profile_id"]})
            for name in names
        ]
        different_done = [_wait(manager, job.id) for job in different_jobs]
        assert all(job.status == "done" for job in different_done)
        packages = [package_for_name(name) for name in names]
        assert len(set(packages)) == 2
        assert [job.report["apk"]["versionCode"] for job in different_done] == [1, 1]
        assert [state.load(package)["versionCode"] for package in packages] == [1, 1]
        assert all((home / "state" / f"{package}.json").is_file() for package in packages)
    finally:
        manager.close()
