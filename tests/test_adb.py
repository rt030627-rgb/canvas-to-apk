from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import c2a
import pytest
from c2a import adb, build, cli, toolchain
from c2a.errors import C2AError
from c2a.i18n import translate

PACKAGE = "app.c2a.abcdefghij"


def test_toolchain_user_agent_tracks_package_version() -> None:
    assert toolchain._USER_AGENT == f"c2a-managed-toolchain/{c2a.__version__}"


def test_platform_tools_are_version_pinned_official_and_checksum_recorded() -> None:
    for system in ("linux", "darwin", "win32"):
        asset = adb.platform_tools_asset(system)
        assert asset["version"] == "37.0.3"
        assert asset["host"] == "dl.google.com"
        assert asset["url"].startswith("https://dl.google.com/android/repository/")
        assert asset["bytes"] > 0
        assert len(asset["checksum"]) == 40
        assert asset["checksumAlgorithm"] == "SHA-1"
        assert asset["licenseUrl"] == adb.ANDROID_SDK_TERMS_URL

    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setitem(adb._PLATFORM_TOOLS_ARCHIVES, "linux", ("https://evil.example/adb.zip", 1, "0" * 40))
        with pytest.raises(C2AError, match="official host"):
            adb.platform_tools_asset("linux")
    finally:
        monkeypatch.undo()


def test_adb_discovery_ignores_relative_path_and_current_directory_hijack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    local_adb = cwd / "adb"
    local_adb.write_text("not trusted", encoding="utf-8")
    monkeypatch.delenv("ANDROID_HOME", raising=False)
    monkeypatch.delenv("ANDROID_SDK_ROOT", raising=False)

    assert adb.system_adb_candidates(system="linux", path_value=".", cwd=cwd) == []
    assert adb.system_adb_candidates(system="linux", path_value=str(cwd), cwd=cwd) == []

    sdk_bin = tmp_path / "sdk" / "platform-tools"
    sdk_adb = sdk_bin / "adb"
    sdk_bin.mkdir(parents=True)
    sdk_adb.write_text("adb", encoding="utf-8")
    sdk_adb.chmod(0o755)
    monkeypatch.setenv("ANDROID_SDK_ROOT", str(tmp_path / "sdk"))
    found = adb.system_adb_candidates(system="linux", path_value="", cwd=cwd)
    assert found == [sdk_adb.resolve()]
    assert found[0].is_absolute()


def test_parse_devices_distinguishes_ready_unauthorized_offline_and_model() -> None:
    devices = adb.parse_devices(
        "List of devices attached\n"
        "R3KL20DQZMN device product:m1sksx model:SM_S942N device:m1s transport_id:3\n"
        "SERIAL-B unauthorized model:Galaxy_A transport_id:4\n"
        "SERIAL-C offline product:oriole model:Pixel_6 transport_id:5\n"
        "* daemon started successfully *\n"
    )
    assert [(row["serial"], row["status"]) for row in devices] == [
        ("R3KL20DQZMN", "device"),
        ("SERIAL-B", "unauthorized"),
        ("SERIAL-C", "offline"),
    ]
    assert devices[0]["model"] == "SM_S942N"
    assert devices[0]["product"] == "m1sksx"
    assert devices[0]["transport"] == "3"
    assert devices[0]["usb"] == ""


def test_windows_device_without_usb_attribute_can_be_selected_and_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serial = "R3KL20DQZMN"
    device = adb.parse_devices(
        "R3KL20DQZMN device product:m1sksx model:SM_S942N device:m1s transport_id:3\n"
    )[0]
    monkeypatch.setattr(adb, "list_devices", lambda: {"devices": [device]})
    assert adb.select_device(serial) == device

    adb_path = tmp_path / "platform-tools" / "adb.exe"
    adb_path.parent.mkdir(parents=True)
    adb_path.write_text("adb stub", encoding="utf-8")
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"apk")
    monkeypatch.setattr(adb, "find_adb", lambda: adb_path)
    calls: list[list[str]] = []

    def fake_run(args, **_kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="Success\n", stderr="")

    monkeypatch.setattr(adb.subprocess, "run", fake_run)
    result = adb.install_apk(serial, PACKAGE, apk)
    assert result["status"] == "installed"
    assert result["serial"] == serial
    assert calls[0][1:4] == ["-s", serial, "install"]


def test_parse_devices_rejects_wireless_and_non_usb_transports() -> None:
    devices = adb.parse_devices(
        "List of devices attached\n"
        "adb-ABC123_adb-tls-connect._tcp device product:p model:Wireless transport_id:1\n"
        "192.168.1.40:5555 device product:p model:WirelessIP transport_id:4\n"
        "emulator-5554 device product:sdk_gphone model:Emulator transport_id:2\n"
        "USB-123 device usb:2-1 product:oriole model:Pixel_8 transport_id:3\n"
    )
    assert [row["serial"] for row in devices] == ["USB-123"]
    assert devices[0]["usb"] == "2-1"
    for serial in ("adb-ABC123_adb-tls-connect._tcp", "adb-ABC123_adb-tls-pairing._tcp", "192.168.1.40:5555"):
        with pytest.raises(C2AError):
            adb.validate_serial(serial)


def test_select_device_refuses_unauthorized_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    for status, expected_code in (("unauthorized", "E0606"), ("offline", "E0607")):
        row = {"serial": "SERIAL-A", "status": status, "usb": ""}
        monkeypatch.setattr(adb, "list_devices", lambda row=row: {"devices": [row]})
        with pytest.raises(C2AError, match=status) as selected:
            adb.select_device("SERIAL-A")
        assert selected.value.code == expected_code
        with pytest.raises(C2AError) as installed:
            adb.install_apk("SERIAL-A", PACKAGE, Path("missing.apk"))
        assert installed.value.code == expected_code
    with pytest.raises(C2AError):
        adb.validate_serial("SERIAL-A;rm -rf /")
    with pytest.raises(C2AError):
        adb.validate_serial("-SERIAL-A")


def test_select_device_and_install_reject_non_usb_and_wireless_serials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adb, "list_devices", lambda: {"devices": [{"serial": "EMULATOR-5554", "status": "device"}]})
    with pytest.raises(C2AError, match="wireless ADB"):
        adb.select_device("EMULATOR-5554")
    with pytest.raises(C2AError, match="wireless ADB"):
        adb.select_device("adb-ABC123_adb-tls-pairing._tcp")
    with pytest.raises(C2AError):
        adb.select_device("192.168.1.40:5555")

    apk = tmp_path / "app.apk"
    apk.write_bytes(b"apk")
    with pytest.raises(C2AError, match="wireless ADB"):
        adb.install_apk("EMULATOR-5554", PACKAGE, apk)
    with pytest.raises(C2AError, match="wireless ADB"):
        adb.install_apk("adb-ABC123_adb-tls-connect._tcp", PACKAGE, apk)
    with pytest.raises(C2AError):
        adb.install_apk("192.168.1.40:5555", PACKAGE, apk)


def test_install_uses_absolute_adb_and_argv_without_shell(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    adb_path = tmp_path / "sdk" / "platform-tools" / "adb"
    adb_path.parent.mkdir(parents=True)
    adb_path.write_text("adb stub", encoding="utf-8")
    apk = tmp_path / "output folder" / "app ; $(touch nope).apk"
    apk.parent.mkdir()
    apk.write_bytes(b"apk")
    monkeypatch.setattr(adb, "find_adb", lambda: adb_path)
    monkeypatch.setattr(adb, "select_device", lambda serial: {"serial": serial, "status": "device", "model": "Pixel"})
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="Success\n", stderr="")

    monkeypatch.setattr(adb.subprocess, "run", fake_run)
    result = adb.install_apk("USB-123", PACKAGE, apk)
    args, kwargs = calls[0]
    assert result["status"] == "installed"
    assert args == [str(adb_path.resolve()), "-s", "USB-123", "install", "-r", str(apk.resolve())]
    assert kwargs["shell"] is False
    assert kwargs["check"] is False
    assert isinstance(args, list)
    assert "uninstall" not in args


def test_update_incompatible_translation_preserves_required_korean_guidance() -> None:
    error = adb._install_error("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]")
    assert error.code == "E0610"
    assert translate(error.msg, "ko") == "같은 패키지의 기존 설치본과 서명 키가 달라 업데이트할 수 없습니다."
    assert translate(error.hint, "ko") == (
        "기존 데이터를 유지하려면 원래 서명 키로 빌드한 APK가 필요합니다. "
        "기존 앱을 제거하면 앱 데이터가 삭제될 수 있습니다."
    )


def test_dumpsys_version_code_parsing_and_uncertain_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    adb_path = tmp_path / "adb"
    adb_path.write_text("adb", encoding="utf-8")
    monkeypatch.setattr(adb, "find_adb", lambda: adb_path)
    monkeypatch.setattr(adb, "_run", lambda _args, **_kwargs: (0, "Packages:\n  versionCode=123 minSdk=24\n", ""))
    assert adb.installed_version_code("USB-1", PACKAGE) == 123
    monkeypatch.setattr(adb, "_run", lambda _args, **_kwargs: (0, "Unable to find package: " + PACKAGE, ""))
    assert adb.installed_version_code("USB-1", PACKAGE) is None
    monkeypatch.setattr(adb, "_run", lambda _args, **_kwargs: (0, "versionName=1.0\n", ""))
    with pytest.raises(C2AError, match="could not be read with confidence"):
        adb.installed_version_code("USB-1", PACKAGE)


def test_dumpsys_version_code_is_read_from_full_oversized_stdout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    adb_path = tmp_path / "adb"
    adb_path.write_text("adb", encoding="utf-8")
    monkeypatch.setattr(adb, "find_adb", lambda: adb_path)
    payload = (
        "Packages:\n"
        "  versionCode=987654321 minSdk=24 targetSdk=35\n"
        "  versionName=9.8.7\n"
        "  codePath=/data/app/~~realistic-package-path/base.apk\n"
        + ("    declared-permission: android.permission.\n" * 1200)
    )
    assert len(payload) > 17 * 1024

    def fake_run(args, **kwargs):
        assert args[-3:] == ["dumpsys", "package", PACKAGE]
        assert kwargs["shell"] is False
        return SimpleNamespace(returncode=0, stdout=payload, stderr="")

    monkeypatch.setattr(adb.subprocess, "run", fake_run)
    assert adb.installed_version_code("USB-1", PACKAGE) == 987654321


def _plan_options(tmp_path: Path, version_code: int | None = None) -> build.BuildOptions:
    source = tmp_path / "index.html"
    source.write_text("<html><title>test</title></html>", encoding="utf-8")
    return build.BuildOptions(input_path=str(source), out=str(tmp_path / "out"), version_code=version_code)


def _patch_plan_inputs(monkeypatch: pytest.MonkeyPatch, *, local_next: int, device_code: int | None) -> None:
    prepared = SimpleNamespace(package=PACKAGE, resolved_metadata={})
    monkeypatch.setattr(build, "_prepare_build_options", lambda _options: (prepared, {}, [], {}))
    def fake_version_code(_state, requested, *, allow_downgrade=False):
        if requested is None:
            return local_next
        if requested <= local_next - 1 and not allow_downgrade:
            raise C2AError("E0505", "versionCode must be greater than the previous value")
        return requested

    monkeypatch.setattr(build, "_version_code", fake_version_code)
    monkeypatch.setattr(adb, "load_state", lambda _package: {})
    monkeypatch.setattr(adb, "select_device", lambda serial: {"serial": serial, "status": "device", "model": "Pixel_8"})
    monkeypatch.setattr(adb, "installed_version_code", lambda _serial, _package: device_code)


def test_plan_auto_version_code_uses_device_plus_one_and_preserves_explicit_lower_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_plan_inputs(monkeypatch, local_next=7, device_code=100)
    automatic = adb.plan_build(_plan_options(tmp_path), "USB-1")
    assert automatic["versionCode"] == 101
    assert automatic["versionCodeSource"] == "max(local next versionCode, device versionCode + 1)"

    explicit = adb.plan_build(_plan_options(tmp_path, 99), "USB-1")
    assert explicit["versionCode"] == 99
    assert explicit["requiresDowngrade"] is True
    assert explicit["allowDowngrade"] is False
    assert explicit["deviceVersionCode"] == 100


def test_explicit_code_below_local_and_device_reaches_confirmable_device_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_plan_inputs(monkeypatch, local_next=8, device_code=10)
    plan = adb.plan_build(_plan_options(tmp_path, 6), "USB-1", allow_downgrade=True)
    assert plan["versionCode"] == 6
    assert plan["requiresDowngrade"] is True
    assert plan["allowDowngrade"] is True


def test_confirmed_device_downgrade_is_forwarded_to_internal_build_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _plan_options(tmp_path, 6)
    plan = {
        "createdAt": __import__("time").time(),
        "serial": "USB-1",
        "model": "Pixel_8",
        "package": PACKAGE,
        "deviceVersionCode": 10,
        "versionCode": 6,
        "versionCodeSource": "explicit versionCode",
        "requiresDowngrade": True,
        "allowDowngrade": True,
        "confirmed": True,
    }
    monkeypatch.setattr(adb, "select_device", lambda serial: {"serial": serial, "status": "device", "model": "Pixel_8"})
    monkeypatch.setattr(adb, "installed_version_code", lambda _serial, _package: 10)
    observed = {}
    apk = tmp_path / "built.apk"

    def fake_build(build_options, **_kwargs):
        observed["allow_version_downgrade"] = build_options.allow_version_downgrade
        return SimpleNamespace(
            package=PACKAGE,
            version_code=6,
            apk_path=apk,
            report={},
            report_path=tmp_path / "report.json",
        )

    monkeypatch.setattr(build, "build_apk", fake_build)
    monkeypatch.setattr(adb, "install_apk", lambda *_args, **_kwargs: {"status": "installed"})
    monkeypatch.setattr(adb, "find_adb", lambda: tmp_path / "adb")
    monkeypatch.setattr(build, "_write_report", lambda *_args, **_kwargs: None)
    result = adb.build_and_install(options, plan)
    assert observed["allow_version_downgrade"] is True
    assert result.version_code == 6


def test_build_and_install_uses_selected_project_entry_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry_html = b"<html><title>Selected project entry</title></html>"
    entry = tmp_path / "project" / "src" / "game.html"
    entry.parent.mkdir(parents=True)
    entry.write_bytes(entry_html)
    options = build.BuildOptions(input_path=str(entry), out=str(tmp_path / "out"), version_code=7)
    plan = {
        "createdAt": __import__("time").time(),
        "serial": "USB-1",
        "model": "Pixel_8",
        "package": PACKAGE,
        "deviceVersionCode": None,
        "versionCode": 7,
        "versionCodeSource": "explicit versionCode",
        "requiresDowngrade": False,
        "allowDowngrade": False,
    }
    observed: dict[str, object] = {}
    apk_path = tmp_path / "out" / "built.apk"
    apk_path.parent.mkdir()
    adb_path = tmp_path / "platform-tools" / "adb"
    adb_path.parent.mkdir()
    adb_path.write_text("adb", encoding="utf-8")

    def fake_build(build_options, **_kwargs):
        observed["entry_bytes"] = Path(build_options.input_path).read_bytes()
        apk_path.write_bytes(b"apk")
        return SimpleNamespace(
            package=PACKAGE,
            version_code=7,
            apk_path=apk_path,
            report={},
            report_path=tmp_path / "report.json",
        )

    monkeypatch.setattr(adb, "select_device", lambda serial: {"serial": serial, "status": "device", "model": "Pixel_8"})
    monkeypatch.setattr(adb, "installed_version_code", lambda _serial, _package: None)
    monkeypatch.setattr(build, "build_apk", fake_build)
    monkeypatch.setattr(adb, "install_apk", lambda serial, package, _path, **_kwargs: {"status": "installed", "serial": serial, "package": package})
    monkeypatch.setattr(adb, "launch_app", lambda serial, package: {"status": "launched", "serial": serial, "package": package})
    monkeypatch.setattr(adb, "find_adb", lambda: adb_path)
    monkeypatch.setattr(build, "_write_report", lambda *_args, **_kwargs: None)

    result = adb.build_and_install(options, plan, run_after_install=True)

    assert observed["entry_bytes"] == entry_html
    assert result.report["device"]["install"]["status"] == "installed"
    assert result.report["device"]["launch"]["status"] == "launched"


def test_plan_aborts_when_auto_version_code_exceeds_android_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_plan_inputs(monkeypatch, local_next=1, device_code=adb.MAX_ANDROID_VERSION_CODE)
    with pytest.raises(C2AError, match="exceed Android's limit"):
        adb.plan_build(_plan_options(tmp_path), "USB-1")


def test_build_and_install_rechecks_device_version_immediately_before_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _plan_options(tmp_path)
    plan = {
        "createdAt": __import__("time").time(),
        "serial": "USB-1",
        "model": "Pixel_8",
        "package": PACKAGE,
        "deviceVersionCode": 10,
        "versionCode": 11,
        "requiresDowngrade": False,
        "allowDowngrade": False,
    }
    monkeypatch.setattr(adb, "select_device", lambda serial: {"serial": serial, "status": "device", "model": "Pixel_8"})
    seen = iter((10, 12))
    monkeypatch.setattr(adb, "installed_version_code", lambda _serial, _package: next(seen))
    apk = tmp_path / "built.apk"
    result = SimpleNamespace(package=PACKAGE, version_code=11, apk_path=apk)
    monkeypatch.setattr(build, "build_apk", lambda *_args, **_kwargs: result)
    monkeypatch.setattr(adb, "install_apk", lambda *_args, **_kwargs: pytest.fail("install must stop after version race"))
    with pytest.raises(C2AError, match="changed during the build"):
        adb.build_and_install(options, plan)


def test_no_consent_means_no_toolchain_or_adb_download_or_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tools_root = tmp_path / "tools"
    monkeypatch.setattr(toolchain, "managed_tools_root", lambda: tools_root)
    monkeypatch.setattr(toolchain, "toolchain_status", lambda: {"ready": False})
    monkeypatch.setattr(adb, "find_adb", lambda: (_ for _ in ()).throw(C2AError("E0602", "missing")))
    monkeypatch.setattr(toolchain, "_download", lambda *_args, **_kwargs: pytest.fail("download before consent"))
    with pytest.raises(C2AError, match="consent"):
        toolchain.setup_toolchain()
    with pytest.raises(C2AError, match="consent"):
        toolchain.setup_managed_adb()
    assert not tools_root.exists()


def test_ready_existing_toolchain_and_system_adb_do_not_require_download_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(toolchain, "toolchain_status", lambda: {"ready": True})
    assert toolchain.setup_toolchain()["status"] == "skipped"
    system_adb = tmp_path / "system" / "adb"
    system_adb.parent.mkdir()
    system_adb.write_text("adb", encoding="utf-8")
    monkeypatch.setattr(adb, "find_adb", lambda: system_adb)
    result = toolchain.setup_managed_adb()
    assert result == {"status": "skipped", "reason": "adb_already_available", "path": str(system_adb)}


def test_cli_build_does_not_expose_share_and_requires_install_target_for_run() -> None:
    parser = cli._parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["build", "index.html", "--share"])
    parsed = parser.parse_args(["build", "index.html", "--run-after-install"])
    assert parsed.run_after_install is True
