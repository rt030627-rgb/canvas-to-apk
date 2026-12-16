from __future__ import annotations

import os
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import c2a.apk.tools as apk_tools
import pytest
from c2a import paths, toolchain
from c2a.errors import C2AError


def _write_executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_system_sdk_tool_precedes_managed_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = tmp_path / "sdk"
    system_tool = _write_executable(sdk / "build-tools" / "36.0.0" / "zipalign")
    managed_tool = _write_executable(
        tmp_path / "home" / "tools" / "android-build-tools" / "36.0.0" / "zipalign"
    )
    monkeypatch.setenv("ANDROID_HOME", str(sdk))
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(paths.shutil, "which", lambda _name: None)

    assert apk_tools.find_tool("zipalign") == str(system_tool)
    assert managed_tool.is_file()


def test_system_path_tool_precedes_managed_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system_tool = _write_executable(tmp_path / "system-bin" / "zipalign")
    managed_tool = _write_executable(
        tmp_path / "home" / "tools" / "android-build-tools" / "36.0.0" / "zipalign"
    )
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path / "missing-sdk"))
    monkeypatch.delenv("ANDROID_SDK_ROOT", raising=False)
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(paths.shutil, "which", lambda name: str(system_tool) if name == "zipalign" else None)

    assert apk_tools.find_tool("zipalign") == str(system_tool)
    assert managed_tool.is_file()


def test_windows_tool_discovery_uses_exe_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = tmp_path / "windows-sdk"
    build_tools = sdk / "build-tools" / "36.0.0"
    zipalign = build_tools / "zipalign.exe"
    aapt2 = build_tools / "aapt2.exe"
    apksigner = build_tools / "lib" / "apksigner.jar"
    zipalign.parent.mkdir(parents=True)
    zipalign.write_bytes(b"zipalign")
    aapt2.write_bytes(b"aapt2")
    apksigner.parent.mkdir(parents=True)
    apksigner.write_bytes(b"jar")
    monkeypatch.setenv("ANDROID_HOME", str(sdk))

    assert paths.system_tool_candidates("zipalign", platform_name="win32")[0] == zipalign
    assert paths.system_tool_candidates("aapt2", platform_name="win32")[0] == aapt2
    assert paths.system_tool_candidates("apksigner", platform_name="win32")[0] == apksigner


def test_managed_apksigner_jar_is_found_in_lib_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jar = tmp_path / "home" / "tools" / "android-build-tools" / "36.0.0" / "lib" / "apksigner.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"jar")
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))

    assert paths.managed_tool_candidates("apksigner")[0] == jar


def test_linux_build_tools_copy_lib64_beside_zipalign(tmp_path: Path) -> None:
    extracted = tmp_path / "extracted" / "build-tools"
    _write_executable(extracted / "zipalign")
    _write_executable(extracted / "aapt2")
    (extracted / "lib" / "apksigner.jar").parent.mkdir(parents=True)
    (extracted / "lib" / "apksigner.jar").write_bytes(b"jar")
    (extracted / "lib64" / "libc++.so").parent.mkdir(parents=True)
    (extracted / "lib64" / "libc++.so").write_bytes(b"libc++")

    target = tmp_path / "prepared"
    tools = toolchain._prepare_build_tools(extracted.parent, target, toolchain.PlatformSpec(
        system="linux",
        arch="x64",
        google_host="linux",
        adoptium_os="linux",
        build_tools_url="https://example.test/build-tools.zip",
        build_tools_sha1="0" * 40,
    ))

    assert tools["zipalign"] == target / "zipalign"
    assert (target / "lib64" / "libc++.so").read_bytes() == b"libc++"


def test_find_java_skips_versions_below_17(monkeypatch: pytest.MonkeyPatch) -> None:
    old_java = Path("/system/java11")
    managed_java = Path("/managed/java17")
    monkeypatch.setattr(apk_tools, "java_candidates", lambda include_managed=True: [old_java, managed_java])

    def fake_run(command, **_kwargs):
        version = 'java version "11.0.22"' if command[0] == str(old_java) else 'openjdk version "17.0.21"'
        return SimpleNamespace(returncode=0, stdout="", stderr=version)

    monkeypatch.setattr(apk_tools.subprocess, "run", fake_run)
    assert apk_tools.find_java() == str(managed_java)


def test_windows_apksigner_jar_runs_with_managed_java(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[list[str]] = []
    java = r"C:\c2a\tools\jre\bin\java.exe"
    jar = r"C:\c2a\tools\android-build-tools\36.0.0\lib\apksigner.jar"
    monkeypatch.setattr(apk_tools, "find_java", lambda: java)

    def fake_run(command, **_kwargs):
        captured.append(command)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(apk_tools.subprocess, "run", fake_run)
    result = apk_tools.run_tool([jar, "sign", "app.apk"])

    assert captured == [[java, "-jar", jar, "sign", "app.apk"]]
    assert result.returncode == 0
    assert result.stdout == "ok"


def test_zip_extraction_rejects_parent_traversal(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escaped.txt", "not safe")

    with pytest.raises(C2AError, match="There is an unsafe path in the archive"):
        toolchain._safe_extract_zip(archive_path, tmp_path / "extract")
    assert not (tmp_path / "escaped.txt").exists()


class _FakeResponse:
    status = 200

    def __init__(self) -> None:
        self.headers = {"Content-Length": "3"}
        self.payload = b"abc"
        self.final_url = "https://dl.google.com/android/repository/test.zip"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def geturl(self) -> str:
        return self.final_url

    def read(self, _size: int = -1) -> bytes:
        payload, self.payload = self.payload, b""
        return payload


@pytest.mark.parametrize("redirect_target", [
    "http://dl.google.com/android/repository/test.zip",
    "https://evil.example/android/repository/test.zip",
])
def test_download_redirect_rejects_insecure_or_outside_host(redirect_target: str) -> None:
    handler = toolchain._DownloadRedirectHandler({"dl.google.com"})

    with pytest.raises(C2AError, match="not an official HTTPS source"):
        handler.redirect_request(
            urllib.request.Request("https://dl.google.com/android/repository/test.zip"),
            None,
            302,
            "Found",
            {},
            redirect_target,
        )


def test_download_redirect_validates_all_hops_and_allows_exact_or_subdomain_hosts() -> None:
    handler = toolchain._DownloadRedirectHandler({"github.com"})
    first = handler.redirect_request(
        urllib.request.Request("https://github.com/adoptium/jre.tar.gz"),
        None,
        302,
        "Found",
        {},
        "https://objects.github.com/jre.tar.gz",
    )
    second = handler.redirect_request(
        first,
        None,
        302,
        "Found",
        {},
        "https://github.com/adoptium/jre-final.tar.gz",
    )
    assert first.full_url == "https://objects.github.com/jre.tar.gz"
    assert second.full_url == "https://github.com/adoptium/jre-final.tar.gz"

    with pytest.raises(C2AError, match="not an official HTTPS source"):
        handler.redirect_request(
            second,
            None,
            302,
            "Found",
            {},
            "https://evil.example/jre.tar.gz",
        )


def test_download_passes_allowlist_to_url_open_for_redirect_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_open(_url: str, **kwargs):
        captured.update(kwargs)
        return _FakeResponse()

    monkeypatch.setattr(toolchain, "_open_url", fake_open)
    with pytest.raises(C2AError, match="verification failed"):
        toolchain._download(
            "https://dl.google.com/android/repository/test.zip",
            tmp_path / "tools.zip",
            allowed_hosts={"dl.google.com"},
            algorithm="sha1",
            expected="0" * 40,
            progress=None,
            stage="test",
            start=0,
            end=100,
            description="test archive",
        )
    assert captured["allowed_hosts"] == {"dl.google.com"}


@pytest.mark.parametrize(
    "final_url",
    ["http://api.adoptium.net/v3/assets/latest/17/hotspot", "https://evil.example/v3/assets/latest/17/hotspot"],
)
def test_adoptium_metadata_redirect_requires_allowed_https_url(
    final_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class _MetadataResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self) -> str:
            return final_url

    def fake_open(_url: str, *, allowed_hosts: set[str]):
        captured["allowed_hosts"] = allowed_hosts
        return _MetadataResponse()

    monkeypatch.setattr(toolchain, "_open_url", fake_open)
    with pytest.raises(C2AError, match="official Adoptium metadata response could not be verified"):
        toolchain._asset_metadata(toolchain.platform_spec(system="linux", machine="x86_64"))

    assert captured["allowed_hosts"] == {"api.adoptium.net"}


def test_failed_download_removes_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(toolchain, "_open_url", lambda *_args, **_kwargs: _FakeResponse())
    destination = tmp_path / "tools.zip"

    with pytest.raises(C2AError, match="verification failed"):
        toolchain._download(
            "https://dl.google.com/android/repository/test.zip",
            destination,
            allowed_hosts={"dl.google.com"},
            algorithm="sha1",
            expected="0" * 40,
            progress=None,
            stage="test",
            start=0,
            end=100,
            description="test archive",
        )

    assert not destination.exists()
    assert not destination.with_name(destination.name + ".partial").exists()


@pytest.mark.parametrize("failure_point", ["download", "extract"])
def test_setup_failure_cleans_stage_and_preserves_existing_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
) -> None:
    tools_root = tmp_path / "home" / "tools"
    build_target = tools_root / "android-build-tools" / toolchain.BUILD_TOOLS_VERSION
    jre_target = tools_root / "jre"
    build_target.mkdir(parents=True)
    jre_target.mkdir(parents=True)
    (build_target / "zipalign").write_text("old-build-tools", encoding="utf-8")
    (jre_target / "bin").mkdir()
    (jre_target / "bin" / "java").write_text("old-java", encoding="utf-8")
    manifest_target = tools_root / "toolchain.json"
    manifest_target.write_text('{"old":true}\n', encoding="utf-8")

    monkeypatch.setattr(toolchain, "managed_tools_root", lambda: tools_root)
    monkeypatch.setattr(toolchain, "toolchain_status", lambda: {"ready": False})
    monkeypatch.setattr(
        toolchain,
        "_asset_metadata",
        lambda _spec: {
            "version": "17.0.21+2",
            "url": "https://github.com/adoptium/temurin17-binaries/releases/download/test/jre.tar.gz",
            "apiUrl": "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jre/hotspot/normal/eclipse",
            "metadataUrl": "https://api.adoptium.net/v3/assets/latest/17/hotspot",
            "sha256": "a" * 64,
            "filename": "jre.tar.gz",
        },
    )
    download_count = 0

    def fake_download(_url: str, destination: Path, **_kwargs):
        nonlocal download_count
        download_count += 1
        if failure_point == "download" and download_count == 2:
            raise C2AError("E0001", "forced download failure")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"fake archive")
        return {"bytes": 12, "url": _url}

    monkeypatch.setattr(toolchain, "_download", fake_download)
    if failure_point == "extract":
        monkeypatch.setattr(
            toolchain,
            "_safe_extract_zip",
            lambda *_args: (_ for _ in ()).throw(C2AError("E0001", "forced extraction failure")),
        )

    with pytest.raises(C2AError, match="forced"):
        toolchain.setup_toolchain(force=True, accept_licenses=True)

    assert (build_target / "zipalign").read_text(encoding="utf-8") == "old-build-tools"
    assert (jre_target / "bin" / "java").read_text(encoding="utf-8") == "old-java"
    assert manifest_target.read_text(encoding="utf-8") == '{"old":true}\n'
    assert list(tools_root.glob(".setup-*")) == []


def test_replace_transaction_restores_all_old_targets_after_promotion_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stage = tmp_path / ".setup-test"
    stage.mkdir()
    source_one = stage / "new-one"
    source_two = stage / "new-two"
    target_one = tmp_path / "target-one"
    target_two = tmp_path / "target-two"
    source_one.write_text("new-one", encoding="utf-8")
    source_two.write_text("new-two", encoding="utf-8")
    target_one.write_text("old-one", encoding="utf-8")
    target_two.write_text("old-two", encoding="utf-8")
    real_replace = os.replace
    failed = False

    def fail_second_promotion(source, target):
        nonlocal failed
        if Path(source) == source_two and Path(target) == target_two and not failed:
            failed = True
            raise OSError("forced promotion failure")
        return real_replace(source, target)

    monkeypatch.setattr(toolchain.os, "replace", fail_second_promotion)
    with pytest.raises(OSError, match="forced promotion failure"):
        toolchain._replace_transaction(stage, [(source_one, target_one), (source_two, target_two)])

    assert target_one.read_text(encoding="utf-8") == "old-one"
    assert target_two.read_text(encoding="utf-8") == "old-two"
