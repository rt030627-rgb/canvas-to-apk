from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import c2a.apk.sign as sign_module
import c2a.apk.tools as apk_tools
import pytest
from c2a.apk.align import verify_alignment
from c2a.apk.arsc import patch_splash_color
from c2a.apk.axml import patch_manifest
from c2a.apk.sign import sign_apk
from c2a.apk.tools import find_tool, run_tool
from c2a.apk.verify import verify_apk
from c2a.apk.zipops import SurgicalZip
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "template.apk"


def _tool_or_skip(name: str) -> str:
    try:
        return find_tool(name)
    except C2AError as exc:
        pytest.skip(f"Android SDK tool unavailable: {name} ({exc.code})")


def test_rewritten_apk_align_sign_and_verify_with_sdk_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zipalign = _tool_or_skip("zipalign")
    apksigner = _tool_or_skip("apksigner")
    aapt2 = _tool_or_skip("aapt2")
    keytool = shutil.which("keytool")
    if not keytool:
        pytest.skip("JDK keytool unavailable")

    package = "app.c2a.a123456789"
    template = SurgicalZip(TEMPLATE)
    manifest = patch_manifest(
        template.read("AndroidManifest.xml"),
        package=package,
        name="P1-4 한글 😀",
        version_code=7,
        version_name="1.7",
        orientation="portrait",
        allow_backup=True,
    )
    color = patch_splash_color(template.read("resources.arsc"), "#2468AC")
    assert color.changed == 1
    template.replace("AndroidManifest.xml", manifest, "deflate")
    template.replace("resources.arsc", color.data)
    unsigned = template.write(tmp_path / "unsigned.apk")

    alignment_output = verify_alignment(unsigned, align=4, zipalign=zipalign)
    assert "Verification successful" in alignment_output

    password = f"c2a-{package}"
    keystore = tmp_path / "test.p12"
    keygen = subprocess.run(
        [
            keytool,
            "-genkeypair",
            "-keystore",
            str(keystore),
            "-storetype",
            "PKCS12",
            "-storepass",
            password,
            "-keypass",
            password,
            "-alias",
            "c2a",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "3650",
            "-dname",
            "CN=c2a P1-4 test",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert keygen.returncode == 0, keygen.stderr

    captured: list[tuple[str, ...]] = []
    original_run_tool = sign_module.run_tool

    def capture_command(command: list[str], *, timeout: int = 120):
        captured.append(tuple(command))
        return original_run_tool(command, timeout=timeout)

    monkeypatch.setattr(sign_module, "run_tool", capture_command)
    signed = sign_apk(unsigned, tmp_path / "signed.apk", keystore, password, apksigner=apksigner)
    assert captured
    sign_command = captured[-1]
    assert "--max-sdk-version" not in sign_command
    assert sign_command[sign_command.index("--min-sdk-version") + 1] == "24"
    assert sign_command[sign_command.index("--v1-signing-enabled") + 1] == "false"
    assert sign_command[sign_command.index("--v2-signing-enabled") + 1] == "true"
    assert sign_command[sign_command.index("--v3-signing-enabled") + 1] == "true"

    result = verify_apk(signed, apksigner=apksigner, aapt2=aapt2)
    assert result.package == package
    assert result.version_code == "7"
    assert result.version_name == "1.7"
    assert result.v2 is True
    assert result.v3 is True
    assert len(result.certificate_sha256) == 1

    with zipfile.ZipFile(signed) as archive:
        assert archive.testzip() is None
        assert archive.getinfo("resources.arsc").compress_type == zipfile.ZIP_STORED

    manifest_dump = run_tool([aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", str(signed)])
    assert manifest_dump.returncode == 0, manifest_dump.stderr
    assert f'"{package}.c2a.fileprovider"' in manifest_dump.stdout
    assert f'"{package}.androidx-startup"' in manifest_dump.stdout
    dynamic_permission = f'"{package}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"'
    assert sum(
        "android:name" in line and dynamic_permission in line
        for line in manifest_dump.stdout.splitlines()
    ) == 2
    assert "allowBackup" in manifest_dump.stdout and "=true" in manifest_dump.stdout
    assert "screenOrientation" in manifest_dump.stdout and "=1" in manifest_dump.stdout

    resources_dump = run_tool([aapt2, "dump", "resources", str(signed)])
    assert resources_dump.returncode == 0, resources_dump.stderr
    assert "color/c2a_splash" in resources_dump.stdout
    assert "#ff2468ac" in resources_dump.stdout.lower()


def test_windows_bat_fallback_preserves_metacharacter_argument(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = tmp_path / "SDK & 100%" / "apksigner.bat"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("@echo off\n", encoding="utf-8")
    env = {}
    prepared = apk_tools._prepare_command(
        [str(launcher), "sign", "out & report %PATH%.apk"], is_windows=True, env=env
    )
    assert prepared[:4] == ["cmd.exe", "/d", "/s", "/c"]
    assert prepared[4].startswith('""%C2A_BATCH_TARGET%"') and prepared[4].endswith('""')
    assert "out & report %PATH%.apk" not in prepared[4]
    assert env["C2A_BATCH_TARGET"] == str(launcher)
    assert env["C2A_BATCH_ARG_000"] == "sign"
    assert env["C2A_BATCH_ARG_001"] == "out & report %PATH%.apk"


def test_direct_apksigner_jar_is_invoked_through_java(monkeypatch: pytest.MonkeyPatch) -> None:
    java = r"C:\Program Files\Java\bin\java.exe"
    jar = r"C:\Android SDK\build-tools\36.0.0\lib\apksigner.jar"
    monkeypatch.setattr(apk_tools, "find_java", lambda: java)
    prepared = apk_tools._prepare_command([jar, "verify", "signed.apk"])
    assert prepared == [java, "-jar", jar, "verify", "signed.apk"]


def test_non_apksigner_batch_is_not_replaced_by_nearby_apksigner_jar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "SDK"
    directory.mkdir()
    (directory / "apksigner.jar").write_bytes(b"jar")
    launcher = directory / "zipalign.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    prepared = apk_tools._prepare_command([str(launcher), "-v", "4"], is_windows=True, env={})
    assert prepared[:4] == ["cmd.exe", "/d", "/s", "/c"]


def test_sign_failure_removes_partial_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "unsigned.apk"
    key = tmp_path / "key.p12"
    target = tmp_path / "signed.apk"
    source.write_bytes(b"unsigned")
    key.write_bytes(b"key")
    monkeypatch.setattr(sign_module, "find_tool", lambda *_args: "apksigner")

    def fail_after_partial_output(_command: list[str], *, timeout: int = 120):
        target.write_bytes(b"partial signature")
        return SimpleNamespace(returncode=1, stdout="", stderr="simulated failure")

    monkeypatch.setattr(sign_module, "run_tool", fail_after_partial_output)
    with pytest.raises(C2AError, match="apksigner signing failed"):
        sign_apk(source, target, key, "password")

    assert not target.exists()
