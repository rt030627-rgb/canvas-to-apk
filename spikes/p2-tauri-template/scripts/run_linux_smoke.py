from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from package_probe import create_bundle, replace_app_only

SPIKE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_BINARY = SPIKE_DIR / "target" / "debug" / "c2a-p2-tauri-spike"
DOWNLOAD_NAME = "p2-spike-download.bin"
DOWNLOAD_BYTES = bytes([0, 255, 1, 2, 65, 10, 13, 128])


def copy_app_with_id(template_app: Path, destination: Path, app_id: str) -> Path:
    shutil.copytree(template_app, destination)
    manifest_path = destination / "desktop.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["id"] = app_id
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return destination


def make_isolated_home(root: Path) -> tuple[Path, dict[str, str]]:
    home = root / "home"
    downloads = home / "Downloads"
    config = home / ".config"
    for directory in (downloads, config, home / ".cache", home / ".local" / "share"):
        directory.mkdir(parents=True, exist_ok=True)
    (config / "user-dirs.dirs").write_text(
        'XDG_DOWNLOAD_DIR="$HOME/Downloads"\n', encoding="utf-8"
    )
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(config),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
        }
    )
    return downloads, env


def launch_stage(
    launcher: Path,
    app_dir: Path,
    data_root: Path,
    stage: str,
    report_file: Path,
    env: dict[str, str],
    log_file: Path,
) -> dict[str, object]:
    command = [
        str(launcher),
        "--app-dir",
        str(app_dir),
        "--data-root",
        str(data_root),
        "--spike-test",
        stage,
        "--report-file",
        str(report_file),
    ]
    with log_file.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command,
            cwd=SPIKE_DIR,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if report_file.is_file():
                    try:
                        report = json.loads(report_file.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        time.sleep(0.1)
                        continue
                    return report
                return_code = process.poll()
                if return_code is not None:
                    raise RuntimeError(
                        f"{stage} exited with {return_code}; log follows:\n{log_file.read_text(encoding='utf-8')}"
                    )
                time.sleep(0.1)
            raise TimeoutError(
                f"{stage} did not report within 90 seconds; log: {log_file}\n"
                f"log contents:\n{log_file.read_text(encoding='utf-8', errors='replace')}"
            )
        finally:
            if process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=5)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    os.killpg(process.pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                time.sleep(0.1)


def require_pass(report: dict[str, object], stage: str) -> None:
    assertions = report.get("assertions")
    if not isinstance(assertions, dict):
        raise TypeError(f"{stage} report has no assertions: {report}")
    failed = [
        f"{name}: {result}"
        for name, result in assertions.items()
        if not isinstance(result, dict) or not result.get("pass")
    ]
    if failed or report.get("errors"):
        raise AssertionError(f"{stage} failed: {failed}; errors={report.get('errors')}")


def assert_invalid_id_fails_closed(launcher: Path, app_dir: Path, root: Path, env: dict[str, str]) -> None:
    invalid_app = root / "invalid-id-app"
    copy_app_with_id(app_dir, invalid_app, "con")
    process = subprocess.run(
        [str(launcher), "--app-dir", str(invalid_app), "--data-root", str(root / "invalid-data")],
        cwd=SPIKE_DIR,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=15,
    )
    if process.returncode != 2 or "invalid app/desktop.json id" not in process.stdout:
        raise AssertionError(f"invalid id did not fail closed: code={process.returncode}, output={process.stdout}")


def run(binary: Path, output: Path | None) -> dict[str, object]:
    binary = binary.resolve()
    if not binary.is_file():
        raise FileNotFoundError(f"build the spike first; executable missing: {binary}")
    pkg_config = shutil.which("pkg-config")
    if not pkg_config:
        raise RuntimeError("pkg-config is required to record the installed WebKitGTK state")
    webkit_version = subprocess.run(
        [pkg_config, "--modversion", "webkit2gtk-4.1"],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()

    results: dict[str, object] = {"environment": {"os": "Linux", "webkit2gtk-4.1": webkit_version}}
    with tempfile.TemporaryDirectory(prefix="c2a-p2-tauri-spike-") as temp:
        root = Path(temp)
        (root / "reports").mkdir()
        (root / "logs").mkdir()
        downloads, env = make_isolated_home(root)
        env.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        app_a = copy_app_with_id(SPIKE_DIR / "app", root / "app-a", "spike-a")
        app_b = copy_app_with_id(SPIKE_DIR / "app", root / "app-b", "spike-b")
        app_persist = copy_app_with_id(SPIKE_DIR / "app", root / "app-persist", "spike-persist")
        package = root / "bundle"
        sha_before = create_bundle(binary, app_a, package)
        shutil.copy2(SPIKE_DIR / "run-linux.sh", package / "run-linux.sh")
        (package / "run-linux.sh").chmod(0o755)
        sha_after_swap = replace_app_only(package, app_b)
        if sha_before != sha_after_swap:
            raise AssertionError("binary SHA-256 changed after app/ replacement")
        results["gate5_sha256"] = {
            "pass": True,
            "template_before": sha_before,
            "after_copy": sha_before,
            "after_app_a_to_b_swap": sha_after_swap,
            "app_a_id": "spike-a",
            "app_b_id": "spike-b",
            "smart_screen_sac": "미실행(소유자 PC 실기 대기)",
        }

        assert_invalid_id_fails_closed(package / "run-linux.sh", SPIKE_DIR / "app", root, env)
        data_root = root / "webview-data" / "apps"
        stage_reports: dict[str, object] = {}
        for stage, app in [
            ("gate1", app_a),
            ("gate2-write", app_persist),
            ("gate2-read", app_persist),
            ("gate3-a-seed", app_a),
            ("gate3-b-probe", app_b),
            ("gate3-a-verify", app_a),
            ("gate3-b-verify", app_b),
            ("gate4", app_a),
        ]:
            report_path = root / "reports" / f"{stage}.json"
            report = launch_stage(
                package / "run-linux.sh",
                app,
                data_root,
                stage,
                report_path,
                env,
                root / "logs" / f"{stage}.log",
            )
            require_pass(report, stage)
            stage_reports[stage] = report
        download_path = downloads / DOWNLOAD_NAME
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not download_path.exists():
            time.sleep(0.1)
        download_exists = download_path.is_file()
        actual_bytes = download_path.read_bytes() if download_exists else b""
        download_result = {
            "pass": download_exists and actual_bytes == DOWNLOAD_BYTES,
            "filename_expected": DOWNLOAD_NAME,
            "filename_observed": download_path.name if download_exists else None,
            "expected_bytes_hex": DOWNLOAD_BYTES.hex(),
            "observed_bytes_hex": actual_bytes.hex() if download_exists else None,
            "webview_report": stage_reports["gate4"],
        }
        if not download_result["pass"]:
            raise AssertionError(f"Blob URL download mismatch: {download_result}")
        results["gate4_blob_download"] = download_result
        results["gate1_custom_protocol"] = stage_reports["gate1"]
        results["gate2_localstorage"] = {
            "write": stage_reports["gate2-write"],
            "after_full_process_exit_and_relaunch": stage_reports["gate2-read"],
        }
        results["gate3_data_isolation"] = {
            "app_a_seed": stage_reports["gate3-a-seed"],
            "app_b_probe_and_overwrite": stage_reports["gate3-b-probe"],
            "app_a_after_b": stage_reports["gate3-a-verify"],
            "app_b_after_relaunch": stage_reports["gate3-b-verify"],
        }

        fake_bin = root / "fake-bin"
        fake_bin.mkdir()
        fake_ldconfig = fake_bin / "ldconfig"
        fake_ldconfig.write_text("#!/bin/sh\nprintf '%s\\n' 'libc.so.6 (libc6,x86-64) => /lib/libc.so.6'\n", encoding="utf-8")
        fake_ldconfig.chmod(0o755)
        missing_env = env.copy()
        missing_env["PATH"] = f"{fake_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
        missing = subprocess.run(
            [str(package / "run-linux.sh"), "--help"],
            env=missing_env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=10,
        )
        if missing.returncode != 127 or "libwebkit2gtk-4.1" not in missing.stdout or "apt install" not in missing.stdout:
            raise AssertionError(f"missing-WebKit guard did not give install guidance: {missing.stdout}")
        results["gate6_linux_webkit"] = {
            "installed_host": {"pass": True, "pkg_config_version": webkit_version, "app_launched": True},
            "missing_dependency_branch": {
                "pass": True,
                "method": "fake ldconfig output hid installed system library; no package was removed",
                "exit_code": missing.returncode,
                "message": missing.stdout.strip(),
                "environment": "missing dependency simulated; not a separate no-WebKit VM",
            },
        }

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        results = run(args.binary, args.output)
    except (AssertionError, OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(f"P2 spike smoke failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
