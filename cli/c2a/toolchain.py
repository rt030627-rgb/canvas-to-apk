"""Official-source Android Build Tools and Temurin JRE installation."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .apk.tools import find_java, find_tool
from .errors import C2AError
from .paths import managed_tools_root

BUILD_TOOLS_VERSION = "36.0.0"
GOOGLE_REPOSITORY_URL = "https://dl.google.com/android/repository/repository2-1.xml"
ADOPTIUM_DOCS_URL = "https://adoptium.net/installation/ci-scripts/"
_USER_AGENT = "c2a-managed-toolchain/0.1.2"
_PROGRESS = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class PlatformSpec:
    system: str
    arch: str
    google_host: str
    adoptium_os: str
    build_tools_url: str
    build_tools_sha1: str


_GOOGLE_ARCHIVES = {
    "linux": (
        "https://dl.google.com/android/repository/build-tools_r36_linux.zip",
        "b0b6376977657e8ad9b969bacf4093601da2c6fb",
    ),
    "windows": (
        "https://dl.google.com/android/repository/build-tools_r36_windows.zip",
        "f16ccffd34de8790dede813a6c7d8e2c11a27b50",
    ),
    "macos": (
        "https://dl.google.com/android/repository/build-tools_r36_macosx.zip",
        "199ae0047ee61e842f8ee0c6d3918e44fb9a1f83",
    ),
}


def platform_spec(system: str | None = None, machine: str | None = None) -> PlatformSpec:
    """Map the current host to the fixed official archive for that platform."""
    raw_system = (system or platform.system()).lower()
    raw_machine = (machine or platform.machine()).lower()
    arch = {
        "x86_64": "x64",
        "amd64": "x64",
        "x64": "x64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }.get(raw_machine)
    system_name = {
        "windows": "windows",
        "win32": "windows",
        "nt": "windows",
        "linux": "linux",
        "darwin": "macos",
        "mac": "macos",
        "macos": "macos",
    }.get(raw_system)
    if system_name is None or arch is None:
        raise C2AError(
            "E0001",
            f"지원하지 않는 설치 플랫폼입니다: {raw_system}/{raw_machine}",
            "지원 플랫폼은 Windows x64, Linux x64, macOS x64/arm64입니다",
        )
    if system_name in {"windows", "linux"} and arch != "x64":
        raise C2AError(
            "E0001",
            f"지원하지 않는 설치 아키텍처입니다: {system_name}/{arch}",
            "지원 플랫폼은 Windows x64, Linux x64, macOS x64/arm64입니다",
        )
    google_host = "macos" if system_name == "macos" else system_name
    url, sha1 = _GOOGLE_ARCHIVES[google_host]
    return PlatformSpec(
        system=system_name,
        arch=arch,
        google_host=google_host,
        adoptium_os="mac" if system_name == "macos" else system_name,
        build_tools_url=url,
        build_tools_sha1=sha1,
    )


def _notify(progress: _PROGRESS | None, stage: str, message: str, percent: int) -> None:
    if progress is not None:
        progress({"stage": stage, "message": message, "progress": max(0, min(100, int(percent)))})


def _open_url(url: str, *, method: str = "GET", timeout: int = 60):
    request = urllib.request.Request(
        url,
        method=method,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json, application/octet-stream, */*"},
    )
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise C2AError("E0001", f"공식 다운로드에 연결하지 못했습니다: {url} ({exc})", "네트워크 연결을 확인한 뒤 다시 실행하세요") from exc


def _asset_metadata(spec: PlatformSpec) -> dict[str, Any]:
    query = urllib.parse.urlencode(
        {"architecture": spec.arch, "image_type": "jre", "os": spec.adoptium_os, "vendor": "eclipse"}
    )
    metadata_url = f"https://api.adoptium.net/v3/assets/latest/17/hotspot?{query}"
    with _open_url(metadata_url) as response:
        final_host = urllib.parse.urlparse(response.geturl()).hostname or ""
        if response.status != 200 or final_host != "api.adoptium.net":
            raise C2AError("E0001", "Adoptium 공식 메타데이터 응답을 확인하지 못했습니다", ADOPTIUM_DOCS_URL)
        try:
            assets = json.loads(response.read().decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise C2AError("E0001", "Adoptium JRE 메타데이터 JSON이 올바르지 않습니다", ADOPTIUM_DOCS_URL) from exc
    if not isinstance(assets, list) or not assets:
        raise C2AError("E0001", f"Temurin JRE 17 자산을 찾지 못했습니다: {spec.system}/{spec.arch}", ADOPTIUM_DOCS_URL)
    asset = assets[0]
    package = asset.get("binary", {}).get("package", {})
    link = package.get("link")
    checksum = package.get("checksum")
    version = asset.get("version", {}).get("openjdk_version")
    parsed = urllib.parse.urlparse(link or "")
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or not parsed.path.startswith("/adoptium/temurin17-binaries/releases/download/")
        or not isinstance(checksum, str)
        or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum)
        or not isinstance(version, str)
        or not re.match(r"^17(?:\.|\+)", version)
    ):
        raise C2AError("E0001", "Adoptium 메타데이터에 공식 Temurin JRE 17 자산이 없습니다", ADOPTIUM_DOCS_URL)
    api_url = (
        f"https://api.adoptium.net/v3/binary/latest/17/ga/{spec.adoptium_os}/"
        f"{spec.arch}/jre/hotspot/normal/eclipse"
    )
    return {
        "version": version,
        "url": link,
        "apiUrl": api_url,
        "metadataUrl": metadata_url,
        "sha256": checksum.lower(),
        "filename": Path(urllib.parse.unquote(parsed.path)).name,
    }


def _hash_file(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(
    url: str,
    destination: Path,
    *,
    allowed_hosts: set[str],
    algorithm: str,
    expected: str,
    progress: _PROGRESS | None,
    stage: str,
    start: int,
    end: int,
    description: str,
) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".partial")
    tmp.unlink(missing_ok=True)
    written = 0
    last_report = time.monotonic()
    try:
        with _open_url(url) as response:
            final_url = response.geturl()
            host = (urllib.parse.urlparse(final_url).hostname or "").lower()
            if response.status != 200 or not any(host == allowed or host.endswith("." + allowed) for allowed in allowed_hosts):
                raise C2AError("E0001", f"다운로드 주소가 공식 출처가 아닙니다: {host}", url)
            length_raw = response.headers.get("Content-Length")
            total = int(length_raw) if length_raw and length_raw.isdigit() else None
            _notify(progress, stage, f"{description} 다운로드 중…", start)
            with tmp.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    written += len(chunk)
                    now = time.monotonic()
                    if total and (now - last_report > 0.2 or written == total):
                        percent = start + (end - start) * min(written / total, 1.0)
                        _notify(progress, stage, f"{description} 다운로드 중… {written:,}/{total:,} bytes", int(percent))
                        last_report = now
                output.flush()
                os.fsync(output.fileno())
        if written == 0:
            raise C2AError("E0001", f"다운로드 파일이 비어 있습니다: {url}", "네트워크 연결을 확인한 뒤 다시 실행하세요")
        actual = _hash_file(tmp, algorithm).lower()
        if actual != expected.lower():
            raise C2AError(
                "E0001",
                f"공식 아카이브 {algorithm.upper()} 검증에 실패했습니다: {actual}",
                f"expected={expected.lower()}",
            )
        os.replace(tmp, destination)
        _notify(progress, stage, f"{description} 다운로드·{algorithm.upper()} 검증 완료", end)
        return {"url": url, "finalUrl": final_url, "bytes": written, algorithm: actual}
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _safe_destination(root: Path, name: str) -> Path:
    normalized = name.replace("\\", "/")
    relative = PurePosixPath(normalized)
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise C2AError("E0001", f"아카이브에 안전하지 않은 경로가 있습니다: {name}", "설치 파일을 보호하기 위해 압축을 중단했습니다")
    if ":" in relative.parts[0]:
        raise C2AError("E0001", f"아카이브에 드라이브 경로가 있습니다: {name}", "설치 파일을 보호하기 위해 압축을 중단했습니다")
    root_resolved = root.resolve()
    target = root.joinpath(*relative.parts)
    if not target.resolve(strict=False).is_relative_to(root_resolved):
        raise C2AError("E0001", f"아카이브 경로가 설치 폴더 밖을 가리킵니다: {name}", "설치 파일을 보호하기 위해 압축을 중단했습니다")
    return target


def _safe_extract_zip(archive_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            target = _safe_destination(destination, info.filename)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                link_value = archive.read(info).decode("utf-8")
                link_target = (target.parent / link_value).resolve(strict=False)
                if not link_target.is_relative_to(destination.resolve()):
                    raise C2AError("E0001", f"아카이브 심볼릭 링크가 설치 폴더 밖을 가리킵니다: {info.filename}", "설치 파일을 보호하기 위해 압축을 중단했습니다")
                target.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(link_value, target)
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            permissions = mode & 0o777
            if permissions:
                os.chmod(target, permissions)


def _safe_extract_tar(archive_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, mode="r:gz") as archive:
        for member in archive.getmembers():
            target = _safe_destination(destination, member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise C2AError("E0001", f"JRE 아카이브 파일을 읽지 못했습니다: {member.name}", "다운로드 파일을 다시 확인하세요")
                with source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                os.chmod(target, member.mode & 0o777)
            elif member.issym():
                link_name = member.linkname.replace("\\", "/")
                link_target = (target.parent / link_name).resolve(strict=False)
                if not link_target.is_relative_to(destination.resolve()):
                    raise C2AError("E0001", f"JRE 아카이브 심볼릭 링크가 설치 폴더 밖을 가리킵니다: {member.name}", "설치 파일을 보호하기 위해 압축을 중단했습니다")
                target.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(link_name, target)
            elif member.islnk():
                source = _safe_destination(destination, member.linkname)
                if not source.exists():
                    raise C2AError("E0001", f"JRE 아카이브 하드 링크 대상을 찾지 못했습니다: {member.linkname}", "다운로드 파일을 다시 확인하세요")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            else:
                raise C2AError("E0001", f"지원하지 않는 JRE 아카이브 항목입니다: {member.name}", "설치 파일을 보호하기 위해 압축을 중단했습니다")


def _native_name(name: str, system: str) -> str:
    return f"{name}.exe" if system == "windows" else name


def _prepare_build_tools(extracted: Path, target: Path, spec: PlatformSpec) -> dict[str, Path]:
    zipalign_name = _native_name("zipalign", spec.system)
    aapt2_name = _native_name("aapt2", spec.system)
    zipalign = next(extracted.rglob(zipalign_name), None)
    aapt2 = next(extracted.rglob(aapt2_name), None)
    apksigner = next(extracted.rglob("apksigner.jar"), None)
    if zipalign is None or aapt2 is None or apksigner is None:
        missing = [name for name, path in ((zipalign_name, zipalign), (aapt2_name, aapt2), ("lib/apksigner.jar", apksigner)) if path is None]
        raise C2AError("E0001", f"Google Build Tools 아카이브에 필요한 파일이 없습니다: {', '.join(missing)}", GOOGLE_REPOSITORY_URL)
    target.mkdir(parents=True, exist_ok=False)
    target_zipalign = target / zipalign_name
    target_aapt2 = target / aapt2_name
    target_apksigner = target / "lib" / "apksigner.jar"
    target_apksigner.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(zipalign, target_zipalign)
    shutil.copy2(aapt2, target_aapt2)
    shutil.copy2(apksigner, target_apksigner)
    if spec.system != "windows":
        target_zipalign.chmod(target_zipalign.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        target_aapt2.chmod(target_aapt2.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return {"zipalign": target_zipalign, "aapt2": target_aapt2, "apksigner": target_apksigner}


def _prepare_jre(extracted: Path, target: Path, spec: PlatformSpec) -> Path:
    java_name = _native_name("java", spec.system)
    java_archive = next(extracted.rglob(java_name), None)
    if java_archive is None or java_archive.parent.name.lower() != "bin":
        raise C2AError("E0001", f"Temurin JRE에 실행 파일이 없습니다: bin/{java_name}", ADOPTIUM_DOCS_URL)
    jre_root = java_archive.parent.parent
    shutil.copytree(jre_root, target, symlinks=True)
    java_path = target / "bin" / java_name
    if spec.system != "windows":
        java_path.chmod(java_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return java_path


def _java_major(text: str) -> int | None:
    match = re.search(r"(?:version\s+)?[\"']?(\d+)(?:\.(\d+))?", text, re.IGNORECASE)
    if not match:
        return None
    major = int(match.group(1))
    return int(match.group(2) or 0) if major == 1 else major


def _validate_staged_tools(tools: dict[str, Path], java_path: Path) -> None:
    code, out, err = _run_direct([str(java_path), "-version"])
    version_text = (out + "\n" + err).strip()
    major = _java_major(version_text)
    if code != 0 or major is None or major < 17:
        raise C2AError("E0001", f"설치할 JRE 버전 확인에 실패했습니다: {version_text or err}", "Java 17 이상인 공식 Temurin JRE만 설치할 수 있습니다")
    for name in ("zipalign", "aapt2", "apksigner"):
        if not tools[name].is_file():
            raise C2AError("E0001", f"설치할 Android 도구 파일이 없습니다: {name}", "공식 Build Tools 아카이브를 다시 확인하세요")
    code, out, err = _run_direct([str(tools["aapt2"]), "version"])
    if code != 0:
        raise C2AError("E0001", f"aapt2 실행 검증에 실패했습니다: {(out + err).strip()}", "호스트와 맞는 공식 Build Tools 아카이브인지 확인하세요")
    code, out, err = _run_direct([str(java_path), "-jar", str(tools["apksigner"]), "--version"])
    if code != 0:
        raise C2AError("E0001", f"apksigner.jar 실행 검증에 실패했습니다: {(out + err).strip()}", "JRE와 공식 apksigner.jar를 확인하세요")
    # Build Tools 36.0.0's zipalign may return nonzero for -h; process creation is the check.
    _run_direct([str(tools["zipalign"]), "-h"])


def _run_direct(command: list[str]) -> tuple[int, str, str]:
    import subprocess

    try:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise C2AError("E0001", f"설치할 도구를 실행하지 못했습니다: {Path(command[0]).name}: {exc}", "호스트 플랫폼과 공식 도구 아키텍처를 확인하세요") from exc
    return result.returncode, result.stdout, result.stderr


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".partial")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _replace_transaction(stage: Path, replacements: list[tuple[Path, Path]]) -> None:
    """Promote staged paths, restoring every prior target if one promotion fails."""
    backups = stage / "rollback"
    backups.mkdir(parents=True, exist_ok=True)
    moved_old: list[tuple[Path, Path]] = []
    promoted: list[Path] = []
    try:
        for index, (source, target) in enumerate(replacements):
            target.parent.mkdir(parents=True, exist_ok=True)
            backup = backups / f"old-{index}"
            if target.exists() or target.is_symlink():
                os.replace(target, backup)
                moved_old.append((target, backup))
            os.replace(source, target)
            promoted.append(target)
    except BaseException:
        for target in reversed(promoted):
            _remove_path(target)
        for target, backup in reversed(moved_old):
            if backup.exists() or backup.is_symlink():
                os.replace(backup, target)
        raise


def _status_from_paths() -> dict[str, Any]:
    names = ("zipalign", "aapt2", "apksigner")
    found: dict[str, dict[str, str] | None] = {}
    missing: list[str] = []
    managed_root = managed_tools_root().resolve()
    sources: set[str] = set()
    for name in names:
        try:
            path = Path(find_tool(name)).resolve()
            source = "managed" if path.is_relative_to(managed_root) else "system"
            found[name] = {"path": str(path), "source": source}
            sources.add(source)
        except C2AError:
            found[name] = None
            missing.append(name)
    try:
        java_path = Path(find_java()).resolve()
        source = "managed" if java_path.is_relative_to(managed_root) else "system"
        found["java"] = {"path": str(java_path), "source": source}
        sources.add(source)
    except C2AError:
        found["java"] = None
        missing.append("java17")
    source_name = "mixed" if len(sources) > 1 else next(iter(sources), None)
    metadata_path = managed_root / "toolchain.json"
    metadata: dict[str, Any] | None = None
    if metadata_path.is_file():
        try:
            parsed = json.loads(metadata_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                metadata = parsed
        except (OSError, UnicodeError, json.JSONDecodeError):
            metadata = None
    return {
        "ready": not missing,
        "source": source_name,
        "missing": missing,
        "tools": found,
        "metadata": metadata,
        "buildToolsVersion": BUILD_TOOLS_VERSION if any(item and item["source"] == "managed" for item in found.values() if item) else None,
    }


def toolchain_status() -> dict[str, Any]:
    """Return local readiness and install metadata for CLI and web status APIs."""
    return _status_from_paths()


def setup_toolchain(*, force: bool = False, progress: _PROGRESS | None = None) -> dict[str, Any]:
    """Download and atomically install official Build Tools and Temurin JRE."""
    current = toolchain_status()
    if current["ready"] and not force:
        _notify(progress, "skipped", "필요한 Android 빌드 도구와 Java 17을 이미 사용할 수 있습니다.", 100)
        return {"status": "skipped", "reason": "already_available", "toolchain": current}

    spec = platform_spec()
    tools_root = managed_tools_root()
    tools_root.mkdir(parents=True, exist_ok=True)
    stage = tools_root / f".setup-{uuid.uuid4().hex}"
    stage.mkdir(mode=0o700)
    _notify(progress, "prepare", f"{spec.system}/{spec.arch}용 공식 도구를 준비합니다.", 1)
    try:
        jre = _asset_metadata(spec)
        build_zip = stage / "build-tools.zip"
        jre_archive = stage / jre["filename"]
        build_record = _download(
            spec.build_tools_url,
            build_zip,
            allowed_hosts={"dl.google.com"},
            algorithm="sha1",
            expected=spec.build_tools_sha1,
            progress=progress,
            stage="download",
            start=4,
            end=43,
            description=f"Google Android Build Tools {BUILD_TOOLS_VERSION}",
        )
        jre_record = _download(
            jre["url"],
            jre_archive,
            allowed_hosts={"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"},
            algorithm="sha256",
            expected=jre["sha256"],
            progress=progress,
            stage="download",
            start=45,
            end=78,
            description=f"Eclipse Temurin JRE {jre['version']}",
        )
        build_extract = stage / "build-tools-extracted"
        jre_extract = stage / "jre-extracted"
        _notify(progress, "extract", "공식 Android 도구와 Java를 임시 폴더에 풉니다.", 80)
        _safe_extract_zip(build_zip, build_extract)
        if jre_archive.name.lower().endswith(".zip"):
            _safe_extract_zip(jre_archive, jre_extract)
        elif jre_archive.name.lower().endswith((".tar.gz", ".tgz")):
            _safe_extract_tar(jre_archive, jre_extract)
        else:
            raise C2AError("E0001", f"지원하지 않는 Temurin JRE 압축 형식입니다: {jre_archive.name}", ADOPTIUM_DOCS_URL)

        new_build_tools = stage / "new-build-tools"
        new_jre = stage / "new-jre"
        staged_tools = _prepare_build_tools(build_extract, new_build_tools, spec)
        java_path = _prepare_jre(jre_extract, new_jre, spec)
        _notify(progress, "verify", "압축을 푼 실행 파일과 Java 버전을 확인합니다.", 90)
        _validate_staged_tools(staged_tools, java_path)

        manifest = {
            "schemaVersion": 1,
            "platform": {"os": spec.system, "architecture": spec.arch},
            "buildTools": {
                "version": BUILD_TOOLS_VERSION,
                "source": "Google Android SDK Repository",
                "repositoryMetadata": GOOGLE_REPOSITORY_URL,
                "url": spec.build_tools_url,
                "checksumAlgorithm": "SHA-1",
                "checksum": spec.build_tools_sha1,
                "downloadedBytes": build_record["bytes"],
            },
            "java": {
                "distribution": "Eclipse Temurin JRE",
                "version": jre["version"],
                "source": "Eclipse Adoptium API",
                "apiUrl": jre["apiUrl"],
                "metadataUrl": jre["metadataUrl"],
                "url": jre["url"],
                "checksumAlgorithm": "SHA-256",
                "checksum": jre["sha256"],
                "downloadedBytes": jre_record["bytes"],
            },
        }
        manifest_stage = stage / "new-toolchain.json"
        _atomic_write_json(manifest_stage, manifest)
        build_target = tools_root / "android-build-tools" / BUILD_TOOLS_VERSION
        jre_target = tools_root / "jre"
        manifest_target = tools_root / "toolchain.json"
        _notify(progress, "install", "확인된 도구를 C2A_HOME/tools에 교체 설치합니다.", 95)
        _replace_transaction(
            stage,
            [
                (new_build_tools, build_target),
                (new_jre, jre_target),
                (manifest_stage, manifest_target),
            ],
        )
        _notify(progress, "done", "빌드 도구 설치가 끝났습니다. 이제 APK를 만들 수 있습니다.", 100)
        return {"status": "installed", "toolchain": toolchain_status(), "manifest": manifest}
    except C2AError:
        raise
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        raise C2AError("E0001", f"관리형 빌드 도구 설치에 실패했습니다: {exc}", "기존 도구는 보존됩니다. c2a setup을 다시 실행해 주세요") from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)
