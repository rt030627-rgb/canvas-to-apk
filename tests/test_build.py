from __future__ import annotations

import hashlib
import json
import shutil
import struct
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from c2a import build as build_module
from c2a import offline_bundle as offline_bundle_module
from c2a import project as project_module
from c2a import state
from c2a.apk import verify_alignment, verify_apk
from c2a.apk.metadata import parse_badging
from c2a.apk.tools import find_tool
from c2a.apk.verify import _PACKAGE_RE as VERIFY_PACKAGE_RE
from c2a.apk.zipops import rewrite_zip
from c2a.build import (
    BuildOptions,
    _project_asset_entries,
    _project_bootstrap,
    _saved_version_code,
    _validate_final_apk_package,
    _version_code,
    package_for_name,
)
from c2a.cli import _parser, main
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "02-react-jsx-babel.html"


def _refresh_template_manifest(apk_path: Path, manifest_path: Path) -> None:
    with zipfile.ZipFile(apk_path) as archive:
        entries = [
            {
                "name": info.filename,
                "method": "stored" if info.compress_type == zipfile.ZIP_STORED else "deflate",
                "size": info.file_size,
                "csize": info.compress_size,
            }
            for info in archive.infolist()
        ]
    manifest = json.loads((ROOT / "template" / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(
        sha256=hashlib.sha256(apk_path.read_bytes()).hexdigest(),
        bytes=apk_path.stat().st_size,
        entries=entries,
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def _point_template_at(apk_path: Path, manifest_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build_module, "template_apk", lambda: apk_path)
    monkeypatch.setattr(build_module, "template_manifest", lambda: manifest_path)


def test_package_name_derivation_is_stable_and_salt_changes_it() -> None:
    package = package_for_name("실기 테스트 앱")

    assert package == package_for_name("실기 테스트 앱")
    assert package.startswith("app.c2a.")
    assert len(package) == 18
    assert package_for_name("실기 테스트 앱", salt="1a2b") != package


@pytest.mark.parametrize(
    ("react_mode", "importmap_mode", "expected"),
    [
        ("none", "none", ["viewport upserted", "c2a-base injected", "c2a-prelude injected"]),
        (
            "inject",
            "created",
            [
                "viewport upserted",
                "c2a-base injected",
                "c2a-prelude injected",
                "react umd injected",
                "importmap created",
            ],
        ),
        (
            "none",
            "merged",
            [
                "viewport upserted",
                "c2a-base injected",
                "c2a-prelude injected",
                "importmap merged",
            ],
        ),
    ],
)
def test_report_patches_keeps_stable_patch_summary(react_mode, importmap_mode, expected) -> None:
    result = SimpleNamespace(
        report={
            "transform": {
                "react": {"mode": react_mode},
                "importmap": {"mode": importmap_mode},
            }
        }
    )

    assert build_module._report_patches(result) == expected


def test_build_report_facade_preserves_schema_and_patch_summary_seam(monkeypatch) -> None:
    analysis = SimpleNamespace(
        analysis=SimpleNamespace(title="Demo", to_dict=lambda: {"title": "Demo"})
    )
    patched = SimpleNamespace(
        report={
            "transform": {
                "jsx": {"mode": "none"},
                "react": {"mode": "none"},
                "importmap": {"mode": "none"},
                "selectable": {"mode": "default"},
                "viewport": {"content": "width=device-width"},
                "blockHash": "block-hash",
            },
            "offline": {"enabled": False},
            "theme": {"mode": "default"},
        }
    )
    calls = []
    monkeypatch.setattr(
        build_module,
        "_report_patches",
        lambda value: calls.append(value) or ["compatibility summary"],
    )

    report = build_module._build_report(
        build_id="build-id",
        engine=None,
        package="app.c2a.demo",
        package_salt=None,
        started_at="2026-12-20T00:00:00Z",
        timings={"total": 1},
        raw=b"<html></html>",
        input_path="index.html",
        analysis=analysis,
        patched=patched,
        warnings=[],
        icon_info={},
        apk_info=None,
    )

    assert report["schema"] == 2
    assert report["input"]["title"] == "Demo"
    assert report["transform"]["blockHash"] == "block-hash"
    assert report["patches"] == ["compatibility summary"]
    assert calls == [patched]


def test_final_apk_validation_rejects_wrong_package_from_badging() -> None:
    with pytest.raises(C2AError, match="after signing differs from the request"):
        _validate_final_apk_package("app.c2a.expected123", "app.c2a.wrong123", source="badging")


def test_final_apk_validation_rejects_wrong_package_from_binary_manifest() -> None:
    with pytest.raises(C2AError, match="final APK manifest value"):
        _validate_final_apk_package("app.c2a.expected123", "app.c2a.wrong123", source="manifest")


def test_version_code_is_monotonic() -> None:
    assert _version_code({}, None) == 1
    assert _version_code({"versionCode": 7}, None) == 8
    assert _version_code({"versionCode": 7}, 11) == 11
    with pytest.raises(C2AError, match="versionCode"):
        _version_code({"versionCode": 7}, 7)

    assert _version_code({"versionCode": 7}, 5, allow_downgrade=True) == 5
    assert _saved_version_code({"versionCode": 7}, 5) == 7
    assert _saved_version_code({"versionCode": 7}, 9) == 9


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


def test_badging_version_name_keeps_apostrophe_and_excludes_sdk_suffix() -> None:
    output = (
        "package: name='app.c2a.example123' versionCode='7' "
        "versionName='owner's choice' platformBuildVersionName='16' "
        "platformBuildVersionCode='36' compileSdkVersion='36' "
        "compileSdkVersionCodename='16'"
    )

    assert parse_badging(output)["versionName"] == "owner's choice"
    match = VERIFY_PACKAGE_RE.search(output)
    assert match is not None
    assert match.group(3) == "owner's choice"


@pytest.mark.parametrize("signature_entry", ["META-INF/MANIFEST.MF", "META-INF/CERT.SF", "META-INF/CERT.RSA"])
def test_validate_template_rejects_v1_signature_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, signature_entry: str
) -> None:
    apk_path = tmp_path / "signed-template.apk"
    manifest_path = tmp_path / "manifest.json"
    shutil.copy2(ROOT / "template" / "template.apk", apk_path)
    with zipfile.ZipFile(apk_path, "a") as archive:
        archive.writestr(signature_entry, b"Signature-Version: 1.0\n")
    _refresh_template_manifest(apk_path, manifest_path)
    _point_template_at(apk_path, manifest_path, monkeypatch)

    with pytest.raises(C2AError, match="signature marks"):
        build_module._validate_template()


def test_validate_template_rejects_v2_signature_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apk_path = tmp_path / "v2-signed-template.apk"
    manifest_path = tmp_path / "manifest.json"
    shutil.copy2(ROOT / "template" / "template.apk", apk_path)
    with zipfile.ZipFile(apk_path) as archive:
        central_directory = archive.start_dir
    contents = bytearray(apk_path.read_bytes())
    eocd = contents.rfind(b"PK\x05\x06")
    old_offset = struct.unpack_from("<I", contents, eocd + 16)[0]
    signature_footer = b"\0" * 8 + b"APK Sig Block 42"
    contents[central_directory:central_directory] = signature_footer
    struct.pack_into("<I", contents, eocd + len(signature_footer) + 16, old_offset + len(signature_footer))
    apk_path.write_bytes(contents)
    _refresh_template_manifest(apk_path, manifest_path)
    _point_template_at(apk_path, manifest_path, monkeypatch)

    with pytest.raises(C2AError, match="APK v2/v3 signature block"):
        build_module._validate_template()


def test_build_parser_exposes_canonical_command_and_defaults() -> None:
    args = _parser().parse_args(["build", str(FIXTURE), "--name", "실기 앱"])

    assert args.command == "build"
    assert args.engine == "c"
    assert args.jsx == "auto"
    assert args.react == "auto"
    assert args.out == "./out"
    assert args.offline_bundle is False
    assert args.font_failure_policy == "strict"
    assert _parser().parse_args(["build", str(FIXTURE), "--font-failure-policy", "warn-fallback"]).font_failure_policy == "warn-fallback"
    assert _parser().parse_args(["build", str(FIXTURE), "--offline-bundle"]).offline_bundle is True
    entry_args = _parser().parse_args(["build", str(FIXTURE), "--name", "앱", "--entry", "sub/game.html"])
    assert entry_args.entry == "sub/game.html"
    with pytest.raises(SystemExit):
        _parser().parse_args(["build", str(FIXTURE), "--name", "앱", "--icon", "a.png", "--emoji", "🎨"])


def test_build_default_does_not_call_bundler_and_reports_disabled_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))

    def forbidden(*_args, **_kwargs):
        pytest.fail("offline_bundle=false must not call the network bundler")

    monkeypatch.setattr(offline_bundle_module, "bundle_html", forbidden)
    result = build_module._build_apk_unlocked(
        BuildOptions(
            input_path=str(FIXTURE),
            name="Offline default",
            package=package_for_name("Offline default"),
            dry_run=True,
            out=str(tmp_path / "out"),
        )
    )

    assert result.report["offline"]["enabled"] is False
    assert result.report["offline"]["requests"] == 0
    assert result.report["offline"]["downloads"] == []


def test_offline_bundle_failure_stops_build_before_any_apk_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    out = tmp_path / "out"

    def unresolved(html: str, **_kwargs):
        return offline_bundle_module.BundleResult(
            html,
            {"c2a-offline-assets/partial.js": b"partial"},
            {
                "schema": 1,
                "offline": {
                    "enabled": True,
                    "user_agent": offline_bundle_module.CHROME_USER_AGENT,
                    "unresolved": [{"url": "https://cdnjs.cloudflare.com/app.js", "reason": "mock failure"}],
                    "warnings": [],
                    "downloads": [],
                    "removed_sri": [],
                    "removed_attributes": [],
                    "total_bytes": 0,
                    "requests": 1,
                    "limit_exceeded": "mock failure",
                },
            },
        )

    monkeypatch.setattr(offline_bundle_module, "bundle_html", unresolved)
    with pytest.raises(C2AError, match="Offline CDN bundling") as caught:
        build_module._build_apk_unlocked(
            BuildOptions(
                input_path=str(FIXTURE),
                name="Offline failure",
                package=package_for_name("Offline failure"),
                offline_bundle=True,
                out=str(out),
            )
        )

    assert caught.value.offline_report["unresolved"][0]["reason"] == "mock failure"
    assert not out.exists()
    assert not list(tmp_path.rglob("*.apk"))


def test_cli_dry_run_accepts_folder_and_zip_with_explicit_nested_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    folder = tmp_path / "project"
    files = {
        "index.html": b"<html><title>Shell</title></html>",
        "sub/game.html": b"<html><title>Selected Game</title></html>",
        "sub/js/app.js": b"console.log('game')",
    }
    for relative, payload in files.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    archive_path = tmp_path / "project.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, payload in files.items():
            archive.writestr(relative, payload)

    for label, input_path in (("folder", folder), ("zip", archive_path)):
        out = tmp_path / f"out-{label}"
        assert main(
            [
                "build",
                str(input_path),
                "--name",
                "Nested Project",
                "--entry",
                "sub/game.html",
                "--fresh-package",
                "--package-salt",
                "1a2b",
                "--dry-run",
                "--out",
                str(out),
            ]
        ) == 0
        capsys.readouterr()
        report_path = next(out.glob("*.report.json"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report["input"]["path"] == str(input_path)
        assert report["input"]["title"] == "Selected Game"


def test_nested_folder_and_zip_projects_keep_identical_apk_asset_paths(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    contents = {
        "index.html": b"<html><title>Shell</title></html>",
        "sub/game.html": b'<html><link rel="stylesheet" href="css/style.css"><img src="../images/pixel.png"><script src="js/app.js"></script></html>',
        "sub/css/style.css": b"body{color:#123456}",
        "sub/js/app.js": b"console.log('game')",
        "images/pixel.png": b"image-data",
    }
    for relative, payload in contents.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    archive_path = tmp_path / "project.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, payload in contents.items():
            archive.writestr(relative, payload)

    folder_project = project_module.load_project(folder, entry="sub/game.html")
    zip_project = project_module.load_project(archive_path, entry="sub/game.html")
    assert folder_project.files == zip_project.files == contents
    assert folder_project.entry_path == zip_project.entry_path == "sub/game.html"

    expected_paths = {f"assets/app/{relative}" for relative in contents}
    for label, project in (("folder", folder_project), ("zip", zip_project)):
        output = tmp_path / f"{label}.apk"
        additions = _project_asset_entries(project.files, project.entry_path, project.files[project.entry_path])
        shell = _project_bootstrap(project.entry_path)
        rewrite_zip(
            ROOT / "template" / "template.apk",
            output,
            {"assets/index.html": (shell, "deflate")},
            additions=additions,
        )
        with zipfile.ZipFile(output) as apk:
            assert shell == apk.read("assets/index.html")
            assert expected_paths <= set(apk.namelist())
            assert {name: apk.read(name) for name in expected_paths} == {
                f"assets/app/{relative}": payload for relative, payload in contents.items()
            }
            assert b"url=/assets/app/sub/game.html" in apk.read("assets/index.html")


def _local_asset_project_files(*, missing_style: bool = False) -> dict[str, bytes]:
    style_path = "assets/missing.css" if missing_style else "assets/style.css"
    return {
        "index.html": (
            "<!doctype html><html><head><title>Local assets</title>"
            f'<link rel="stylesheet" href="{style_path}"></head><body>'
            '<img src="assets/logo.svg"><script src="assets/app.js"></script>'
            "</body></html>"
        ).encode(),
        "assets/style.css": b"body{color:#123456}",
        "assets/app.js": b"window.assetReady = true;",
        "assets/logo.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>',
    }


def _write_project_input(tmp_path: Path, kind: str, contents: dict[str, bytes]) -> Path:
    if kind == "folder":
        project_path = tmp_path / "project"
        for relative, payload in contents.items():
            path = project_path / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        return project_path
    project_path = tmp_path / "project.zip"
    with zipfile.ZipFile(project_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, payload in contents.items():
            archive.writestr(relative, payload)
    return project_path


@pytest.mark.parametrize("project_kind", ["folder", "zip"])
def test_cli_dry_run_accepts_bundled_project_assets_with_default_multifile_setting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_kind: str,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    project_path = _write_project_input(tmp_path, project_kind, _local_asset_project_files())
    out = tmp_path / "out"

    code = main(
        [
            "build",
            str(project_path),
            "--name",
            f"Local Assets {project_kind}",
            "--fresh-package",
            "--package-salt",
            "1a2b",
            "--dry-run",
            "--out",
            str(out),
        ]
    )

    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err
    report = json.loads(next(out.glob("*.report.json")).read_text(encoding="utf-8"))
    assert not any(warning["code"] == "MULTI_FILE" for warning in report["warnings"])


@pytest.mark.parametrize("project_kind", ["folder", "zip"])
def test_cli_builds_project_assets_with_default_multifile_setting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_kind: str,
) -> None:
    for tool in ("zipalign", "apksigner", "aapt2"):
        try:
            find_tool(tool)
        except C2AError as exc:
            pytest.skip(str(exc))

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    contents = _local_asset_project_files()
    project_path = _write_project_input(tmp_path, project_kind, contents)
    name = f"Local Assets {project_kind}"
    package = package_for_name(name, salt="1a2b")
    out = tmp_path / "out"

    code = main(
        [
            "build",
            str(project_path),
            "--name",
            name,
            "--fresh-package",
            "--package-salt",
            "1a2b",
            "--out",
            str(out),
        ]
    )

    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err
    apk_path = out / f"{package}-v1.apk"
    assert apk_path.is_file()
    report = json.loads((out / f"{package}-v1.report.json").read_text(encoding="utf-8"))
    assert not any(warning["code"] == "MULTI_FILE" for warning in report["warnings"])
    with zipfile.ZipFile(apk_path) as apk:
        entry = apk.read("assets/app/index.html")
        assert b'href="assets/style.css"' in entry
        assert b'src="assets/app.js"' in entry
        assert b'src="assets/logo.svg"' in entry
        for relative in ("assets/style.css", "assets/app.js", "assets/logo.svg"):
            assert apk.read(f"assets/app/{relative}") == contents[relative]


@pytest.mark.parametrize("input_kind", ["single_html", "folder_project", "zip_project"])
def test_cli_builds_offline_cdn_assets_for_html_and_project_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    input_kind: str,
) -> None:
    for tool in ("zipalign", "apksigner", "aapt2"):
        try:
            find_tool(tool)
        except C2AError as exc:
            pytest.skip(str(exc))

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    url = "https://cdn.tailwindcss.com?plugins=forms"
    body = b"window.c2aOfflineFixture = true;"
    client = offline_bundle_module.MockResponseClient(
        {
            url: offline_bundle_module.ClientResponse(
                200,
                {"Content-Type": "text/javascript"},
                body,
            )
        }
    )
    original_bundle = offline_bundle_module.bundle_html
    monkeypatch.setattr(
        offline_bundle_module,
        "bundle_html",
        lambda html, **kwargs: original_bundle(html, client=client, **kwargs),
    )

    if input_kind == "single_html":
        input_path = ROOT / "fixtures" / "tailwind-play-cdn.html"
        expected_html_entry = "assets/index.html"
    else:
        project_kind = "folder" if input_kind == "folder_project" else "zip"
        project_html = (
            "<!doctype html><html><head><title>Offline project</title>"
            f'<script src="{url}"></script></head><body>Project</body></html>'
        ).encode()
        input_path = _write_project_input(tmp_path, project_kind, {"index.html": project_html})
        expected_html_entry = "assets/app/index.html"

    name = f"Offline Bundle {input_kind}"
    package = package_for_name(name, salt="1a2b")
    out = tmp_path / "out"
    code = main(
        [
            "build",
            str(input_path),
            "--name",
            name,
            "--fresh-package",
            "--package-salt",
            "1a2b",
            "--offline-bundle",
            "--out",
            str(out),
        ]
    )

    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err
    assert [request[0] for request in client.requests] == [url]
    apk_path = out / f"{package}-v1.apk"
    assert apk_path.is_file()
    report = json.loads((out / f"{package}-v1.report.json").read_text(encoding="utf-8"))
    assert report["offline"]["enabled"] is True
    download = report["offline"]["downloads"][0]
    assert download["original_url"] == url
    assert download["content_sha256"] == hashlib.sha256(body).hexdigest()
    local_path = download["local_path"]
    apk_asset_path = f"assets/{local_path}" if input_kind == "single_html" else f"assets/app/{local_path}"

    with zipfile.ZipFile(apk_path) as apk:
        assert apk.testzip() is None
        assert apk.read(apk_asset_path) == body
        bundled_html = apk.read(expected_html_entry).decode("utf-8")
        assert url not in bundled_html
        assert local_path in bundled_html


@pytest.mark.parametrize("project_kind", ["folder", "zip"])
@pytest.mark.parametrize("strict", [False, True])
def test_missing_project_asset_keeps_warning_and_strict_blocking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_kind: str,
    strict: bool,
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    project_path = _write_project_input(
        tmp_path,
        project_kind,
        _local_asset_project_files(missing_style=True),
    )
    name = f"Missing Project Asset {project_kind}"
    out = tmp_path / "out"
    command = [
        "build",
        str(project_path),
        "--name",
        name,
        "--fresh-package",
        "--package-salt",
        "1a2b",
        "--dry-run",
        "--out",
        str(out),
    ]
    if strict:
        command.append("--strict")

    code = main(command)
    captured = capsys.readouterr()
    if strict:
        assert code != 0
        assert "E0201" in captured.out + captured.err
        assert "MULTI_FILE" in captured.out + captured.err
        return

    assert code == 0, captured.out + captured.err
    report = json.loads(next(out.glob("*.report.json")).read_text(encoding="utf-8"))
    warning = next(item for item in report["warnings"] if item["code"] == "MULTI_FILE")
    assert warning["severity"] == "warn"
    assert warning["detail"] == "The page references a project resource that is missing or outside the project root."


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


def test_dry_run_report_includes_explicit_slug_change_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    out = tmp_path / "out"
    source = tmp_path / "slug.html"
    source.write_text("<!doctype html><html><head></head><body>Slug test</body></html>", encoding="utf-8")

    assert main(
        [
            "build", str(source), "--name", "Slug Name", "--slug", "separate-package",
            "--strict", "--dry-run", "--out", str(out),
        ]
    ) == 0

    report = json.loads(next(out.glob("*.report.json")).read_text(encoding="utf-8"))
    warning = next(item for item in report["warnings"] if item["code"] == "PACKAGE_SLUG_CHANGED")
    assert warning["severity"] == "info"
    assert "separatepackage" in warning["detail"]


def test_publish_transaction_restores_existing_artifacts_when_state_save_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    package = "app.c2a.publish123"
    state_path = state_dir / f"{package}.json"
    state_backup = state_dir / f"{package}.json.bak"
    output = tmp_path / "out"
    output.mkdir()
    apk_path = output / "app.apk"
    latest_path = output / "latest.apk"
    report_path = output / "app.report.json"
    previous = {
        state_path: b"old-state",
        state_backup: b"old-backup",
        apk_path: b"old-apk",
        latest_path: b"old-latest",
        report_path: b"old-report",
    }
    for path, content in previous.items():
        path.write_bytes(content)
    signed_apk = tmp_path / "signed.apk"
    signed_apk.write_bytes(b"new-apk")
    monkeypatch.setattr(build_module.state, "state_dir", lambda: state_dir)

    def fail_after_partial_save(_package: str, _saved_state: dict[str, object]) -> None:
        state_path.write_bytes(b"partial-new-state")
        raise OSError("simulated state save failure")

    monkeypatch.setattr(build_module.state, "save", fail_after_partial_save)
    with pytest.raises(OSError, match="simulated state save failure"):
        build_module._publish_transaction(
            package=package,
            saved_state={"versionCode": 2},
            signed_apk=signed_apk,
            apk_path=apk_path,
            latest_path=latest_path,
            report_path=report_path,
            report={"build": {"versionCode": 2}},
        )

    assert {path: path.read_bytes() for path in previous} == previous


def test_zipalign_failure_removes_partial_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "unsigned.apk"
    target = tmp_path / "aligned.apk"
    source.write_bytes(b"unsigned")
    monkeypatch.setattr(build_module, "find_tool", lambda _name: "zipalign")

    def fail_after_partial_output(_command: list[str], *, timeout: int = 120):
        target.write_bytes(b"partial alignment")
        return SimpleNamespace(returncode=1, stdout="", stderr="simulated failure")

    monkeypatch.setattr(build_module, "run_tool", fail_after_partial_output)
    with pytest.raises(C2AError, match="zipalign -p -f 4 failed"):
        build_module._run_zipalign(source, target)

    assert not target.exists()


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
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    project_html = input_dir / FIXTURE.name
    shutil.copy2(FIXTURE, project_html)

    code = main(["build", str(project_html), "--name", name, "--out", str(out)])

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


def test_serve_rejects_wildcard_host_for_ui_and_preview(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = tmp_path
    code = main(["serve", "--host", "0.0.0.0", "--port", "9000"])
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code != 0
    assert "loopback" in output.lower()


def test_dry_run_preserves_build_step_order_after_transform_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "c2a-home"))
    emitted = []
    result = build_module._build_apk_unlocked(
        BuildOptions(
            input_path=str(FIXTURE),
            name="Transform order",
            package=package_for_name("Transform order"),
            dry_run=True,
            out=str(tmp_path / "out"),
        ),
        on_step=emitted.append,
    )

    expected = ["analyze", "patch", "icon", "report"]
    assert [step.name for step in emitted] == expected
    assert [step.name for step in result.steps] == expected
