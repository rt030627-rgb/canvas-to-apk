from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from c2a import state
from c2a.apk import verify_alignment, verify_apk
from c2a.apk.metadata import parse_badging
from c2a.apk.tools import find_tool
from c2a.build import _version_code, package_for_name
from c2a.cli import _parser, main
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "02-react-jsx-babel.html"


def test_package_name_derivation_is_stable_and_salt_changes_it() -> None:
    package = package_for_name("실기 테스트 앱")

    assert package == package_for_name("실기 테스트 앱")
    assert package.startswith("app.c2a.")
    assert len(package) == 18
    assert package_for_name("실기 테스트 앱", salt="1a2b") != package


def test_version_code_is_monotonic() -> None:
    assert _version_code({}, None) == 1
    assert _version_code({"versionCode": 7}, None) == 8
    assert _version_code({"versionCode": 7}, 11) == 11
    with pytest.raises(C2AError, match="versionCode"):
        _version_code({"versionCode": 7}, 7)


def test_parse_badging_keeps_all_permissions_and_optional_max_sdk() -> None:
    parsed = parse_badging(
        """package: name='app.c2a.example123' versionCode='1' versionName='1.0'
minSdkVersion:'24'
targetSdkVersion:'36'
uses-permission: name='android.permission.INTERNET'
uses-permission: name='android.permission.WRITE_EXTERNAL_STORAGE' maxSdkVersion='28'
uses-permission: name='app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'
uses-permission: name='android.permission.READ_EXTERNAL_STORAGE' maxSdkVersion='28'
"""
    )

    assert parsed["permissions"] == [
        {"name": "android.permission.INTERNET", "maxSdkVersion": None},
        {"name": "android.permission.WRITE_EXTERNAL_STORAGE", "maxSdkVersion": 28},
        {
            "name": "app.c2a.k3f9x2m8q1.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION",
            "maxSdkVersion": None,
        },
        {"name": "android.permission.READ_EXTERNAL_STORAGE", "maxSdkVersion": 28},
    ]


def test_build_parser_exposes_canonical_command_and_defaults() -> None:
    args = _parser().parse_args(["build", str(FIXTURE), "--name", "실기 앱"])

    assert args.command == "build"
    assert args.engine == "c"
    assert args.jsx == "auto"
    assert args.react == "auto"
    assert args.out == "./out"
    with pytest.raises(SystemExit):
        _parser().parse_args(["build", str(FIXTURE), "--name", "앱", "--icon", "a.png", "--emoji", "🎨"])


def test_dry_run_writes_schema_two_report_without_apk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    out = tmp_path / "out"

    code = main(
        [
            "build",
            str(FIXTURE),
            "--name",
            "Dry Run",
            "--fresh-package",
            "--package-salt",
            "1a2b",
            "--dry-run",
            "--out",
            str(out),
        ]
    )

    assert code == 0
    assert "dry-run report:" in capsys.readouterr().out
    reports = list(out.glob("*.report.json"))
    assert len(reports) == 1
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    assert report["schema"] == 2
    assert report["apk"] is None
    assert report["build"]["engine"] == "c"
    assert report["build"]["package"] == package_for_name("Dry Run", salt="1a2b")
    assert report["build"]["packageSalt"] == "1a2b"
    assert report["build"]["durMs"]["sign"] is None
    assert not list(out.glob("*.apk"))
    assert not state.list_pkgs()


def test_cli_builds_fixture_to_aligned_signed_apk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    required_tools = ("zipalign", "apksigner", "aapt2")
    try:
        for tool in required_tools:
            find_tool(tool)
    except C2AError as exc:
        pytest.skip(str(exc))
    if shutil.which("esbuild") is None:
        pytest.skip("esbuild is not on PATH")

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    out = tmp_path / "out"
    name = "P1-5 Device Test"
    package = package_for_name(name)

    code = main(["build", str(FIXTURE), "--name", name, "--out", str(out)])

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert f"{package}-v1.apk" in captured.out
    apk_path = out / f"{package}-v1.apk"
    report_path = out / f"{package}-v1.report.json"
    assert apk_path.is_file()
    assert (out / "latest.apk").read_bytes() == apk_path.read_bytes()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    apk_report = report["apk"]
    assert apk_report["package"] == package
    assert apk_report["versionCode"] == 1
    assert apk_report["entries"] == {"manifest": True, "arsc": "stored", "icons": 15, "aligned": True}
    assert apk_report["permissions"] == [
        {"name": "android.permission.INTERNET", "maxSdkVersion": None},
        {"name": "android.permission.WRITE_EXTERNAL_STORAGE", "maxSdkVersion": 28},
        {
            "name": f"{package}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION",
            "maxSdkVersion": None,
        },
        {"name": "android.permission.READ_EXTERNAL_STORAGE", "maxSdkVersion": 28},
    ]
    assert apk_report["permissionsSource"] == "aapt2 dump badging"
    assert apk_report["allowBackup"] is True
    assert apk_report["bytes"] == apk_path.stat().st_size
    assert apk_report["sha256"] == hashlib.sha256(apk_path.read_bytes()).hexdigest()
    assert verify_apk(apk_path).package == package
    assert verify_alignment(apk_path, align=4)
    saved_state = state.load(package)
    assert saved_state["versionCode"] == 1
    assert saved_state["certSha256"] == apk_report["certSha256"]


def test_serve_lan_warns_and_prints_generated_token_url_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path))
    import c2a.web.preview as preview_module
    import c2a.web.server as server_module
    import uvicorn

    class FakePreview:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def start(self) -> None:
            pass

        def close(self) -> None:
            pass

    jobs = SimpleNamespace(storage_root=tmp_path, close=lambda: None)
    app = SimpleNamespace(
        state=SimpleNamespace(token="generated-once", storage_root=tmp_path, jobs=jobs)
    )

    def create_app_stub(*, host: str, port: int, token: str | None, storage_root: Path):
        assert host == "0.0.0.0"
        assert port == 9000
        assert token is None
        assert storage_root == tmp_path / "web" / "jobs"
        return app

    monkeypatch.setattr(server_module, "create_app", create_app_stub)
    monkeypatch.setattr(server_module, "lan_ips", lambda: {"192.168.1.12"})
    monkeypatch.setattr(preview_module, "PreviewServer", FakePreview)
    monkeypatch.setattr(uvicorn, "run", lambda *_args, **_kwargs: None)

    code = main(["serve", "--host", "0.0.0.0", "--port", "9000"])

    output = capsys.readouterr().out
    assert code == 0
    assert output.count("경고(1/3):") == 1
    assert output.count("경고(2/3):") == 1
    assert output.count("경고(3/3):") == 1
    assert output.count("http://192.168.1.12:9000/?t=generated-once") == 1
