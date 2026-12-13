#!/usr/bin/env python3
"""P1-6 path-D benchmark: c2a path C versus REapk's native path.

The benchmark intentionally does not connect REapk to the c2a product pipeline.
REapk 0.1.1's signer owns an RSA debug key and cannot consume c2a's persistent
P-256 PKCS#12. It is measured as an isolated candidate; all generated keys and
build state live in temporary directories outside the repository.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "cli") not in sys.path:
    sys.path.insert(0, str(ROOT / "cli"))

WARMUPS = 2
STAGES = ("zip_write", "align", "sign", "verify")
FIXTURE_NAMES = (
    "01-tailwind-static.html",
    "02-react-jsx-babel.html",
    "03-chartjs-canvas.html",
    "04-threejs-scene.html",
    "05-localstorage-csv.html",
    "06-react-global-no-runtime.html",
)
SDK_DEFAULT = Path.home() / "Android" / "Sdk"


@dataclass(frozen=True)
class BenchCase:
    fixture: Path
    package: str
    template: Path
    unsigned: Path
    setup_work: Path
    case_dir: Path
    keystore_path: Path
    keystore_password: str
    keystore_alias: str
    cert_sha256: str


class _ApksigDaemon:
    """One resident SDK apksig JVM for the D1 benchmark candidate."""

    def __init__(self, case: BenchCase) -> None:
        classpath = os.environ.get("C2A_BENCH_APKSIG_CLASSPATH")
        if not classpath:
            raise RuntimeError("D1 apksig daemon classes were not compiled")
        self.process = subprocess.Popen(
            ["java", "-cp", classpath, "BenchApksigDaemon"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        fields = (str(case.keystore_path), case.keystore_password, case.keystore_alias)
        init = "INIT\t" + "\t".join(self._encode(value) for value in fields)
        try:
            response = self._exchange(init)
            if response != "OK_INIT":
                raise RuntimeError(f"D1 daemon initialization failed: {response}")
        except Exception:
            self.close()
            raise

    @staticmethod
    def _encode(value: str) -> str:
        return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")

    @staticmethod
    def _decode(value: str) -> str:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")

    def _exchange(self, command: str) -> str:
        if self.process.stdin is None or self.process.stdout is None:
            raise RuntimeError("D1 daemon pipes are unavailable")
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        response = self.process.stdout.readline()
        if not response:
            detail = self.process.stderr.read() if self.process.stderr is not None else ""
            raise RuntimeError(f"D1 daemon exited without a response: {detail[-4000:]}")
        response = response.rstrip("\r\n")
        if response.startswith("ERR\t"):
            encoded = response.split("\t", 1)[1]
            raise RuntimeError(f"D1 apksig error: {self._decode(encoded)}")
        return response

    def sign(self, source: Path, target: Path) -> None:
        command = "SIGN\t" + self._encode(str(source)) + "\t" + self._encode(str(target))
        response = self._exchange(command)
        if response != "OK_SIGN":
            raise RuntimeError(f"unexpected D1 sign response: {response}")

    def verify(self, apk: Path) -> tuple[bool, bool, list[str]]:
        response = self._exchange("VERIFY\t" + self._encode(str(apk)))
        fields = response.split("\t")
        if len(fields) != 4 or fields[0] != "OK_VERIFY":
            raise RuntimeError(f"unexpected D1 verify response: {response}")
        return fields[1] == "true", fields[2] == "true", fields[3].split(",")

    def close(self) -> None:
        if self.process.poll() is None and self.process.stdin is not None:
            try:
                self.process.stdin.write("STOP\n")
                self.process.stdin.flush()
                if self.process.stdout is not None:
                    self.process.stdout.readline()
                self.process.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream is not None:
                stream.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile; p95 of ten trials is the maximum sample."""
    if not values:
        raise ValueError("percentile requires at least one sample")
    if not 0 < p <= 1:
        raise ValueError("p must be in (0, 1]")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def summary(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "p50_ms": round(statistics.median(values), 3),
        "p95_ms": round(percentile(values, 0.95), 3),
        "samples_ms": [round(value, 3) for value in values],
    }


def _sdk_and_tools() -> tuple[Path, Path]:
    sdk_value = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    sdk = Path(sdk_value).expanduser() if sdk_value else SDK_DEFAULT
    build_tools = sdk / "build-tools" / "36.0.0"
    missing = [name for name in ("apksigner", "zipalign", "aapt2") if not (build_tools / name).is_file()]
    if missing:
        raise RuntimeError(
            f"Android SDK Build Tools 36.0.0 missing {missing}: {build_tools}; "
            "set ANDROID_HOME to the SDK root"
        )
    os.environ["ANDROID_HOME"] = str(sdk)
    os.environ["ANDROID_SDK_ROOT"] = str(sdk)
    os.environ["PATH"] = str(build_tools) + os.pathsep + os.environ.get("PATH", "")
    return sdk, build_tools


def _compile_apksig_daemon(build_tools: Path, classes_dir: Path) -> None:
    source = ROOT / "tools" / "bench_apksig_daemon.java"
    apksigner_jar = build_tools / "lib" / "apksigner.jar"
    if not source.is_file() or not apksigner_jar.is_file():
        raise RuntimeError(f"D1 apksig source or SDK library missing: {source}, {apksigner_jar}")
    classes_dir.mkdir(parents=True, exist_ok=True)
    java_source_dir = classes_dir.parent / "apksig-source"
    java_source_dir.mkdir(parents=True, exist_ok=True)
    java_source = java_source_dir / "BenchApksigDaemon.java"
    shutil.copyfile(source, java_source)
    result = subprocess.run(
        ["javac", "-cp", str(apksigner_jar), "-d", str(classes_dir), str(java_source)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"D1 apksig helper compilation failed:\n{result.stderr[-8000:]}")
    os.environ["C2A_BENCH_APKSIG_CLASSPATH"] = str(classes_dir) + os.pathsep + str(apksigner_jar)


def _imports() -> dict[str, Any]:
    from c2a import build as build_module
    from c2a.apk import rewrite_zip, verify_alignment, verify_apk
    from c2a.build import BuildOptions, build_apk
    from c2a.keys.hkdf import ensure_keystore

    return {
        "build_module": build_module,
        "rewrite_zip": rewrite_zip,
        "verify_alignment": verify_alignment,
        "verify_apk": verify_apk,
        "BuildOptions": BuildOptions,
        "build_apk": build_apk,
        "ensure_keystore": ensure_keystore,
    }


def _load_reapk(source: str | None) -> tuple[Any, Any, Any, str]:
    if source:
        source_path = Path(source).expanduser().resolve()
        if not (source_path / "reapk").is_dir():
            raise RuntimeError(f"--reapk-source must contain a reapk/ package directory: {source_path}")
        sys.path.insert(0, str(source_path))
        version = "unknown"
        metadata_path = source_path / "pyproject.toml"
        if metadata_path.is_file():
            with metadata_path.open("rb") as stream:
                version = str(tomllib.load(stream).get("project", {}).get("version", "unknown"))
    else:
        version = "unknown"
        try:
            from importlib.metadata import PackageNotFoundError
            from importlib.metadata import version as distribution_version

            version = distribution_version("reapk")
        except PackageNotFoundError:
            version = "unknown"
    try:
        from reapk import Signer
        from reapk.zipalign import read_zip_entries, write_aligned_zip
    except Exception as exc:
        raise RuntimeError(
            "REapk is required for the D2 run. Install pinned reapk==0.1.1 or pass "
            "--reapk-source to an extracted 0.1.1 source tree."
        ) from exc
    return Signer, read_zip_entries, write_aligned_zip, version


def _fixture_package(index: int) -> str:
    # P1-5 contract: app.c2a. plus ten lower-case alphanumeric characters.
    return f"app.c2a.bench{index:05d}"


def _replacement_map(template: Path, unsigned: Path) -> dict[str, tuple[bytes, str]]:
    from c2a.build import _ICON_PATH_RE

    replacements: dict[str, tuple[bytes, str]] = {}
    with zipfile.ZipFile(template) as original, zipfile.ZipFile(unsigned) as built:
        original_names = original.namelist()
        if original_names != built.namelist():
            raise RuntimeError("c2a setup APK ZIP entry order differs from template")
        for name in original_names:
            before = original.read(name)
            after = built.read(name)
            if before != after:
                method = "deflate" if _ICON_PATH_RE.fullmatch(name) else (
                    "stored" if original.getinfo(name).compress_type == zipfile.ZIP_STORED else "deflate"
                )
                replacements[name] = (after, method)
    if not replacements:
        raise RuntimeError("setup APK had no changed ZIP entries; fixture was not incorporated")
    return replacements


def _create_case(
    fixture: Path,
    index: int,
    work_root: Path,
    imports: dict[str, Any],
    template: Path,
) -> BenchCase:
    BuildOptions = imports["BuildOptions"]
    build_apk = imports["build_apk"]
    ensure_keystore = imports["ensure_keystore"]
    case_dir = work_root / f"case-{index:02d}"
    case_dir.mkdir(parents=True, exist_ok=True)
    package = _fixture_package(index)
    setup_out = case_dir / "setup-out"
    result = build_apk(
        BuildOptions(
            input_path=str(fixture),
            name="P1-6 benchmark",
            package=package,
            engine="c",
            out=str(setup_out),
            keep_work=True,
            yes=True,
        )
    )
    if result.work_path is None:
        raise RuntimeError("c2a setup did not preserve its work directory")
    unsigned = result.work_path / "unsigned.apk"
    aligned = result.work_path / "aligned.apk"
    if not unsigned.is_file() or not aligned.is_file():
        raise RuntimeError(f"c2a setup intermediates are missing under {result.work_path}")
    keystore = ensure_keystore(package)

    # Prove that repeated zip-write trials use the same production transformation.
    replacements = _replacement_map(template, unsigned)
    probe = case_dir / "zip-write-repro-check.apk"
    imports["rewrite_zip"](template, probe, replacements, align=4)
    if hashlib.sha256(probe.read_bytes()).digest() != hashlib.sha256(unsigned.read_bytes()).digest():
        raise RuntimeError(
            f"production rewrite_zip did not reproduce setup unsigned APK for {fixture.name}; stopping"
        )
    probe.unlink()

    return BenchCase(
        fixture=fixture,
        package=package,
        template=template,
        unsigned=unsigned,
        setup_work=result.work_path,
        case_dir=case_dir,
        keystore_path=keystore.path,
        keystore_password=keystore.password,
        keystore_alias=keystore.alias,
        cert_sha256=keystore.certificate_sha256.lower(),
    )


def _case_to_dict(case: BenchCase) -> dict[str, str]:
    # Keystore password is not serialized; workers resolve the temporary test key
    # from C2A_HOME through ensure_keystore(package).
    return {
        "fixture": str(case.fixture),
        "package": case.package,
        "template": str(case.template),
        "unsigned": str(case.unsigned),
        "case_dir": str(case.case_dir),
        "cert_sha256": case.cert_sha256,
    }


def _case_from_dict(raw: dict[str, str]) -> BenchCase:
    imports = _imports()
    key = imports["ensure_keystore"](raw["package"])
    return BenchCase(
        fixture=Path(raw["fixture"]),
        package=raw["package"],
        template=Path(raw["template"]),
        unsigned=Path(raw["unsigned"]),
        setup_work=Path(raw["unsigned"]).parent,
        case_dir=Path(raw["case_dir"]),
        keystore_path=key.path,
        keystore_password=key.password,
        keystore_alias=key.alias,
        cert_sha256=raw["cert_sha256"].lower(),
    )


def _set_isolated_home(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        home.chmod(0o700)
    except OSError:
        pass
    os.environ["HOME"] = str(home)


def _verify_payload(signed: Path, aligned: Path) -> None:
    with zipfile.ZipFile(signed) as signed_zip, zipfile.ZipFile(aligned) as aligned_zip:
        signed_names = signed_zip.namelist()
        if signed_names != aligned_zip.namelist():
            raise RuntimeError("signing changed ZIP entry names or ordering")
        if signed_zip.getinfo("resources.arsc").compress_type != zipfile.ZIP_STORED:
            raise RuntimeError("resources.arsc is not STORED after signing")
        for name in signed_names:
            if signed_zip.read(name) != aligned_zip.read(name):
                raise RuntimeError(f"signing changed ZIP entry payload: {name}")


def _run_stage_trial(
    case: BenchCase,
    engine: str,
    trial_root: Path,
    imports: dict[str, Any],
    reapk_parts: tuple[Any, Any, Any] | None,
    home: Path | None,
    daemon: _ApksigDaemon | None = None,
) -> dict[str, Any]:
    if engine == "d2":
        if reapk_parts is None or home is None:
            raise RuntimeError("D2 trial requires REapk imports and an isolated HOME")
        _set_isolated_home(home)
        Signer, read_zip_entries, write_aligned_zip = reapk_parts
    else:
        Signer = read_zip_entries = write_aligned_zip = None
    if engine == "d1" and daemon is None:
        raise RuntimeError("D1 trial requires a resident apksig daemon")

    replacements = _replacement_map(case.template, case.unsigned)
    work = Path(tempfile.mkdtemp(prefix="trial-", dir=trial_root))
    unsigned = work / "unsigned.apk"
    aligned = work / "aligned.apk"
    signed = work / "signed.apk"
    timings: dict[str, float] = {}

    started = time.perf_counter_ns()
    imports["rewrite_zip"](case.template, unsigned, replacements, align=4)
    timings["zip_write"] = (time.perf_counter_ns() - started) / 1_000_000

    started = time.perf_counter_ns()
    if engine in {"c", "d1"}:
        imports["build_module"]._run_zipalign(unsigned, aligned)
    else:
        zip_bytes = unsigned.read_bytes()
        aligned.write_bytes(write_aligned_zip(read_zip_entries(zip_bytes)))
    imports["verify_alignment"](aligned, align=4)
    timings["align"] = (time.perf_counter_ns() - started) / 1_000_000

    started = time.perf_counter_ns()
    if engine == "c":
        from c2a.apk import sign_apk

        sign_apk(
            aligned,
            signed,
            case.keystore_path,
            case.keystore_password,
            alias=case.keystore_alias,
            min_sdk=24,
        )
    elif engine == "d1":
        assert daemon is not None
        daemon.sign(aligned, signed)
    else:
        signed.write_bytes(Signer().sign(aligned.read_bytes()))
    timings["sign"] = (time.perf_counter_ns() - started) / 1_000_000

    started = time.perf_counter_ns()
    if engine == "d1":
        assert daemon is not None
        v2, v3, certificate_sha256 = daemon.verify(signed)
        package = case.package
        if not v2 or not v3:
            raise RuntimeError(f"D1 apksig verification lacks v2/v3: v2={v2} v3={v3}")
    else:
        verified = imports["verify_apk"](signed, require_v2=True, require_v3=True)
        v2, v3 = verified.v2, verified.v3
        package = verified.package
        certificate_sha256 = verified.certificate_sha256
    imports["verify_alignment"](signed, align=4)
    _verify_payload(signed, aligned)
    if package != case.package:
        raise RuntimeError(f"verified package mismatch: {package} != {case.package}")
    if not certificate_sha256:
        raise RuntimeError("signature verification returned no certificate digest")
    if engine in {"c", "d1"} and case.cert_sha256 not in certificate_sha256:
        raise RuntimeError(f"path-{engine} certificate digest differs from c2a's persistent PKCS#12")
    timings["verify"] = (time.perf_counter_ns() - started) / 1_000_000

    return {
        "fixture": case.fixture.name,
        "engine": engine,
        "stages_ms": {name: round(timings[name], 3) for name in STAGES},
        "stage_sum_ms": round(sum(timings.values()), 3),
        "certificate_sha256": certificate_sha256[0],
        "certificate_matches_c2a": case.cert_sha256 in certificate_sha256,
        "v2": v2,
        "v3": v3,
        "zip_entries": len(zipfile.ZipFile(signed).namelist()),
    }


def _run_full_c_build(case: BenchCase, imports: dict[str, Any], trial_root: Path) -> dict[str, Any]:
    output = Path(tempfile.mkdtemp(prefix="full-c-", dir=trial_root))
    started = time.perf_counter_ns()
    result = imports["build_apk"](
        imports["BuildOptions"](
            input_path=str(case.fixture),
            name="P1-6 benchmark",
            package=case.package,
            engine="c",
            out=str(output),
            keep_work=False,
            yes=True,
        )
    )
    wall_ms = (time.perf_counter_ns() - started) / 1_000_000
    build = result.report["build"]
    if build.get("engine") != "c":
        raise RuntimeError(f"build.engine was not recorded as c: {build.get('engine')!r}")
    timings = build.get("durMs", {})
    pre_sign_keys = ("analyze", "patch", "jsx", "icon", "axml", "zip", "align")
    pre_sign_ms = sum(float(timings.get(key) or 0) for key in pre_sign_keys)
    record = {
        "fixture": case.fixture.name,
        "engine": build["engine"],
        "build_total_ms": float(timings["total"]),
        "pre_sign_ms": pre_sign_ms,
        "build_report_dur_ms": timings,
        "worker_wall_ms": round(wall_ms, 3),
        "certificate_sha256": result.report["apk"]["certSha256"].lower(),
    }
    shutil.rmtree(output, ignore_errors=True)
    return record


def _write_case_config(case: BenchCase, target: Path) -> None:
    target.write_text(json.dumps(_case_to_dict(case), ensure_ascii=False), encoding="utf-8")


def _spawn_worker(
    kind: str,
    case_config: Path,
    *,
    engine: str | None,
    home: Path | None,
    reapk_source: str | None,
) -> tuple[dict[str, Any], float]:
    command = [sys.executable, str(Path(__file__).resolve()), "--_worker", kind, str(case_config)]
    if engine:
        command += ["--_engine", engine]
    if home:
        command += ["--_home", str(home)]
    if reapk_source:
        command += ["--reapk-source", reapk_source]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "cli") + os.pathsep + env.get("PYTHONPATH", "")
    started = time.perf_counter_ns()
    process = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    wall_ms = (time.perf_counter_ns() - started) / 1_000_000
    if process.returncode != 0:
        raise RuntimeError(
            f"cold worker failed (rc={process.returncode}):\n"
            f"stdout:\n{process.stdout[-4000:]}\nstderr:\n{process.stderr[-8000:]}"
        )
    lines = [line for line in process.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError(f"cold worker returned no JSON: {process.stderr[-4000:]}")
    return json.loads(lines[-1]), wall_ms


def _worker(kind: str, config_path: Path, engine: str | None, home: Path | None, reapk_source: str | None) -> int:
    if kind == "sample":
        if engine not in {"c", "d1", "d2"}:
            raise RuntimeError("cold sample worker requires --_engine c|d1|d2")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        case = _case_from_dict(config)
        imports = _imports()
        reapk_parts = None
        if engine == "d2":
            Signer, read_zip_entries, write_aligned_zip, _version = _load_reapk(reapk_source)
            reapk_parts = (Signer, read_zip_entries, write_aligned_zip)
        if engine == "d1":
            with _ApksigDaemon(case) as daemon, tempfile.TemporaryDirectory(
                prefix="cold-sample-", dir=case.case_dir
            ) as output:
                result = _run_stage_trial(case, engine, Path(output), imports, reapk_parts, home, daemon)
        else:
            with tempfile.TemporaryDirectory(prefix="cold-sample-", dir=case.case_dir) as output:
                result = _run_stage_trial(case, engine, Path(output), imports, reapk_parts, home)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if kind == "full-c":
        config = json.loads(config_path.read_text(encoding="utf-8"))
        case = _case_from_dict(config)
        result = _run_full_c_build(case, _imports(), case.case_dir)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    raise RuntimeError(f"unknown worker kind: {kind}")


def _run_cold_group(
    case: BenchCase,
    condition: str,
    engine: str,
    runs: int,
    case_config: Path,
    reapk_source: str | None,
) -> tuple[list[dict[str, Any]], list[float]]:
    results: list[dict[str, Any]] = []
    process_walls: list[float] = []
    root = case.case_dir / f"cold-{engine}"
    root.mkdir(exist_ok=True)
    for index in range(WARMUPS):
        home = root / f"warmup-home-{index + 1}" if engine == "d2" else None
        _spawn_worker("sample", case_config, engine=engine, home=home, reapk_source=reapk_source)
    for index in range(runs):
        home = root / f"measure-home-{index + 1}" if engine == "d2" else None
        sample, wall_ms = _spawn_worker("sample", case_config, engine=engine, home=home, reapk_source=reapk_source)
        results.append(sample)
        process_walls.append(wall_ms)
        print(
            f"[bench] {case.fixture.name} engine={engine} cold sample={index + 1}/{runs}",
            file=sys.stderr,
            flush=True,
        )
    return results, process_walls


def _run_warm_group(
    case: BenchCase,
    engine: str,
    runs: int,
    imports: dict[str, Any],
    reapk_source: str | None,
) -> list[dict[str, Any]]:
    reapk_parts = None
    home = None
    if engine == "d2":
        Signer, read_zip_entries, write_aligned_zip, _version = _load_reapk(reapk_source)
        reapk_parts = (Signer, read_zip_entries, write_aligned_zip)
        home = case.case_dir / "warm-reapk-home"
    daemon_context = _ApksigDaemon(case) if engine == "d1" else contextlib.nullcontext(None)
    with daemon_context as daemon, tempfile.TemporaryDirectory(
        prefix=f"warm-{engine}-", dir=case.case_dir
    ) as output:
        for _ in range(WARMUPS):
            _run_stage_trial(case, engine, Path(output), imports, reapk_parts, home, daemon)
        results = []
        for index in range(runs):
            results.append(_run_stage_trial(case, engine, Path(output), imports, reapk_parts, home, daemon))
            print(
                f"[bench] {case.fixture.name} engine={engine} warm sample={index + 1}/{runs}",
                file=sys.stderr,
                flush=True,
            )
    return results


def _run_cold_full_builds(case: BenchCase, runs: int, case_config: Path) -> tuple[list[dict[str, Any]], list[float]]:
    results: list[dict[str, Any]] = []
    process_walls: list[float] = []
    for _ in range(WARMUPS):
        _spawn_worker("full-c", case_config, engine=None, home=None, reapk_source=None)
    for index in range(runs):
        sample, wall_ms = _spawn_worker("full-c", case_config, engine=None, home=None, reapk_source=None)
        results.append(sample)
        process_walls.append(wall_ms)
        print(
            f"[bench] {case.fixture.name} full-c cold sample={index + 1}/{runs}",
            file=sys.stderr,
            flush=True,
        )
    return results, process_walls


def _run_warm_full_builds(case: BenchCase, runs: int, imports: dict[str, Any]) -> list[dict[str, Any]]:
    for _ in range(WARMUPS):
        _run_full_c_build(case, imports, case.case_dir)
    results = []
    for index in range(runs):
        results.append(_run_full_c_build(case, imports, case.case_dir))
        print(
            f"[bench] {case.fixture.name} full-c warm sample={index + 1}/{runs}",
            file=sys.stderr,
            flush=True,
        )
    return results


def _group_record(
    fixture: str,
    engine: str,
    condition: str,
    results: list[dict[str, Any]],
    process_walls: list[float] | None = None,
) -> dict[str, Any]:
    timing_samples = {
        stage: [float(sample["stages_ms"][stage]) for sample in results]
        for stage in STAGES
    }
    sums = [float(sample["stage_sum_ms"]) for sample in results]
    record: dict[str, Any] = {
        "type": "stages",
        "fixture": fixture,
        "engine": engine,
        "condition": condition,
        "warmups_excluded": WARMUPS,
        "runs": len(results),
        "timings": {stage: summary(values) for stage, values in timing_samples.items()},
        "four_stage_sum": summary(sums),
        "certificate_sha256_values": sorted({sample["certificate_sha256"] for sample in results}),
        "certificate_matches_c2a_all": all(sample["certificate_matches_c2a"] for sample in results),
        "v2_all": all(sample["v2"] for sample in results),
        "v3_all": all(sample["v3"] for sample in results),
        "zip_entry_counts": sorted({sample["zip_entries"] for sample in results}),
    }
    if process_walls is not None:
        record["worker_process_wall"] = summary(process_walls)
    return record


def _full_build_record(
    fixture: str,
    condition: str,
    results: list[dict[str, Any]],
    process_walls: list[float] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "type": "c2a_full_build",
        "fixture": fixture,
        "engine": "c",
        "condition": condition,
        "warmups_excluded": WARMUPS,
        "runs": len(results),
        "timings": {
            "pre_sign": summary([float(sample["pre_sign_ms"]) for sample in results]),
            "total": summary([float(sample["build_total_ms"]) for sample in results]),
            "worker_wall": summary([float(sample["worker_wall_ms"]) for sample in results]),
        },
        "report_build_engine_values": sorted({sample["engine"] for sample in results}),
        "certificate_sha256_values": sorted({sample["certificate_sha256"] for sample in results}),
    }
    if process_walls is not None:
        record["timings"]["process_wall"] = summary(process_walls)
    return record


def _markdown(records: list[dict[str, Any]], reapk_version: str, runs: int) -> str:
    lines = [
        "# P1-6 path-D signer benchmark",
        "",
        f"- Pinned candidate: REapk {reapk_version}",
        f"- Protocol: {WARMUPS} warmups excluded; {runs} measured trials; cold subprocess vs warm persistent Python worker.",
        "- p50: median; p95: nearest-rank (for n=10, the maximum sample).",
        "- C uses c2a ZIP rewriting, Build Tools `zipalign`/`apksigner`; D1 uses c2a ZIP rewriting, `zipalign` and resident SDK `apksig` JVM sign/verify; D2 uses REapk native alignment and v2/v3 signing. All paths check alignment and payloads.",
        "- D1 and C use c2a's persistent P-256 PKCS#12. REapk D2 uses an isolated RSA debug key under a temporary HOME and cannot use or modify that PKCS#12.",
        "",
        "## Stage p50/p95 (ms)",
        "",
        "| Fixture | Engine | Condition | Stage | p50 | p95 |",
        "|---|---|---|---|---:|---:|",
    ]
    for record in records:
        if record["type"] != "stages":
            continue
        for stage in (*STAGES, "four_stage_sum"):
            stats = record["timings"].get(stage) if stage in STAGES else record["four_stage_sum"]
            lines.append(
                f"| {record['fixture']} | {record['engine']} | {record['condition']} | {stage} | "
                f"{stats['p50_ms']:.3f} | {stats['p95_ms']:.3f} |"
            )
    lines.extend(
        [
            "",
            "## Path-C full build regression baseline (ms)",
            "",
            "| Fixture | Condition | pre-sign p50/p95 | full `durMs.total` p50/p95 | process wall p50/p95 | `build.engine` |",
            "|---|---|---:|---:|---:|---|",
        ]
    )
    for record in records:
        if record["type"] != "c2a_full_build":
            continue
        pre = record["timings"]["pre_sign"]
        total = record["timings"]["total"]
        wall = record["timings"]["process_wall"] if "process_wall" in record["timings"] else record["timings"]["worker_wall"]
        lines.append(
            f"| {record['fixture']} | {record['condition']} | {pre['p50_ms']:.3f}/{pre['p95_ms']:.3f} | "
            f"{total['p50_ms']:.3f}/{total['p95_ms']:.3f} | {wall['p50_ms']:.3f}/{wall['p95_ms']:.3f} | "
            f"{', '.join(record['report_build_engine_values'])} |"
        )
    lines.extend(["", "## Certificate compatibility", "", "See `certificate_matches_c2a_all` in the NDJSON summaries.", ""])
    return "\n".join(lines)


def _save_outputs(records: list[dict[str, Any]], markdown_path: Path, jsonl_path: Path, version: str, runs: int) -> None:
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(_markdown(records, version, runs), encoding="utf-8")
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _run(args: argparse.Namespace) -> int:
    if args.runs < 1:
        raise RuntimeError("--runs must be >= 1")
    _sdk, build_tools = _sdk_and_tools()
    if not args.reapk_source:
        raise RuntimeError("pin REapk 0.1.1 via --reapk-source or install it before benchmarking")
    Signer, read_zip_entries, write_aligned_zip, reapk_version = _load_reapk(args.reapk_source)
    del Signer, read_zip_entries, write_aligned_zip
    imports = _imports()
    template = (ROOT / "template" / "template.apk").resolve()
    if not template.is_file():
        raise RuntimeError(f"template APK missing: {template}")
    selected = [Path(value).expanduser().resolve() for value in args.fixture] if args.fixture else [ROOT / "fixtures" / name for name in FIXTURE_NAMES]
    if args.fixture is None:
        selected = [path.resolve() for path in selected]
    for fixture in selected:
        if not fixture.is_file():
            raise RuntimeError(f"fixture missing: {fixture}")

    old_umask = os.umask(0o077)
    records: list[dict[str, Any]] = []
    try:
        with tempfile.TemporaryDirectory(prefix="c2a-p1-6-bench-") as temp_root:
            temp = Path(temp_root)
            _compile_apksig_daemon(build_tools, temp / "apksig-classes")
            c2a_home = temp / "c2a-home"
            c2a_home.mkdir(mode=0o700)
            os.environ["C2A_HOME"] = str(c2a_home)
            cases: list[BenchCase] = []
            configs: dict[Path, Path] = {}
            for index, fixture in enumerate(selected, start=1):
                case = _create_case(fixture, index, temp / "cases", imports, template)
                config_path = case.case_dir / "case.json"
                _write_case_config(case, config_path)
                cases.append(case)
                configs[fixture] = config_path
                print(f"[setup] {fixture.name}: unsigned APK prepared and rewrite reproduction verified", file=sys.stderr, flush=True)

            engines = ("c", "d1", "d2")
            for case in cases:
                config_path = configs[case.fixture]
                for engine in engines:
                    cold, cold_wall = _run_cold_group(
                        case, "cold", engine, args.runs, config_path, args.reapk_source
                    )
                    records.append(_group_record(case.fixture.name, engine, "cold", cold, cold_wall))
                    warm = _run_warm_group(case, engine, args.runs, imports, args.reapk_source)
                    records.append(_group_record(case.fixture.name, engine, "warm", warm))
                cold_full, cold_full_wall = _run_cold_full_builds(case, args.runs, config_path)
                records.append(_full_build_record(case.fixture.name, "cold", cold_full, cold_full_wall))
                warm_full = _run_warm_full_builds(case, args.runs, imports)
                records.append(_full_build_record(case.fixture.name, "warm", warm_full))

            markdown_path = Path(args.markdown).expanduser().resolve()
            jsonl_path = Path(args.jsonl).expanduser().resolve()
            _save_outputs(records, markdown_path, jsonl_path, reapk_version, args.runs)
            print(f"REapk version: {reapk_version}")
            print(f"Fixtures: {len(cases)}; warmups excluded: {WARMUPS}; measured runs/condition: {args.runs}")
            print(f"Markdown: {markdown_path}")
            print(f"NDJSON: {jsonl_path}")
            print("C2A_HOME and generated benchmark keys: temporary directory (removed at exit)")
    finally:
        os.umask(old_umask)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=10, help="measured repetitions per fixture/engine/condition (default: 10)")
    parser.add_argument("--fixture", action="append", help="benchmark one fixture; repeat to select several (default: all six)")
    parser.add_argument("--reapk-source", help="path to extracted REapk source tree (pin 0.1.1 for P1-6)")
    parser.add_argument("--markdown", default="evidence/p1-6-benchmark.md", help="Markdown output path")
    parser.add_argument("--jsonl", default="evidence/p1-6-benchmark.ndjson", help="NDJSON summary output path")
    parser.add_argument("--_worker", nargs=2, metavar=("KIND", "CASE_JSON"), help=argparse.SUPPRESS)
    parser.add_argument("--_engine", choices=("c", "d1", "d2"), help=argparse.SUPPRESS)
    parser.add_argument("--_home", help=argparse.SUPPRESS)
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        if args._worker:
            kind, config = args._worker
            return _worker(
                kind,
                Path(config),
                args._engine,
                Path(args._home) if args._home else None,
                args.reapk_source,
            )
        return _run(args)
    except Exception as exc:  # noqa: BLE001 - CLI boundary: report and stop without bypass.
        print(f"P1-6 benchmark failed; stop without bypass: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
