from __future__ import annotations

import hashlib
import io
import json
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest
from c2a.desktop_export import export_desktop
from c2a.errors import C2AError
from PIL import Image


def _template(tmp_path: Path, *, platform: str = "linux", arch: str = "x86_64", altered: bool = False) -> tuple[Path, bytes]:
    root = tmp_path / "template"
    root.mkdir(parents=True)
    binary = b"native-launcher-v1" if not altered else b"tampered"
    executable = "desktop.exe" if platform == "windows" else "app/desktop"
    path = root / executable
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(binary)
    digest = hashlib.sha256(binary).hexdigest()
    (root / "manifest.json").write_text(
        json.dumps({"platform": platform, "arch": arch, "executable": executable, "files": [{"path": executable, "sha256": digest, "executable": True}]}),
        encoding="utf-8",
    )
    return root, binary


def _files() -> dict[str, bytes]:
    return {"index.html": b"<html><head><title>Demo</title></head><body>Hi</body></html>", "assets/data.txt": b"asset"}


def test_linux_tar_validates_manifest_preserves_binary_and_packages_everything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template, binary = _template(tmp_path)
    class Result:
        html_bytes = b"<html>patched</html>"

    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: Result())
    output = tmp_path / "demo.tar.gz"
    result = export_desktop(_files(), "index.html", output, platform="linux", format="tar.gz", desktop_id="com.example.demo", name="Demo", template_root=template)
    assert result.executable_sha256 == hashlib.sha256(binary).hexdigest()
    with tarfile.open(output, "r:gz") as archive:
        members = {item.name: item for item in archive.getmembers()}
        assert members["app/desktop"].size == len(binary)
        assert members["run-linux.sh"].mode & 0o777 == 0o755
        assert {"app/desktop.json", "app/icon.png", "app/www/index.html", "app/www/assets/data.txt", "THIRD_PARTY_NOTICES"} <= members.keys()
        config = json.loads(archive.extractfile("app/desktop.json").read())
        assert config == {"id": "com.example.demo", "name": "Demo", "entry": "index.html"}


def test_windows_zip_calls_desktop_patch_and_reencodes_icon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template, _ = _template(tmp_path, platform="windows")
    calls: list[object] = []

    class Result:
        html_bytes = b"<html>patched</html>"

    def fake_patch(source: bytes, options: object, **kwargs: object) -> Result:
        calls.append(options)
        return Result()

    monkeypatch.setattr("c2a.desktop_export.patch_html", fake_patch)
    source = io.BytesIO()
    Image.new("RGB", (2, 3), "red").save(source, format="JPEG")
    output = tmp_path / "demo.zip"
    export_desktop(_files(), "index.html", output, platform="windows", format="zip", desktop_id="demo", name="Demo", icon_bytes=source.getvalue(), template_root=template)
    assert calls
    with zipfile.ZipFile(output) as archive:
        assert archive.read("desktop.exe") == b"native-launcher-v1"
        assert archive.read("app/www/index.html") == b"<html>patched</html>"
        assert archive.read("app/www/assets/data.txt") == b"asset"
        assert archive.read("app/desktop.json") == b'{"entry":"index.html","id":"demo","name":"Demo"}\n'
        assert archive.read("app/icon.png").startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"platform": "freebsd", "format": "tar.gz"},
        {"platform": "windows", "format": "tar.gz"},
    ],
)
def test_unsupported_combinations_fail_closed(tmp_path: Path, kwargs: dict[str, str]) -> None:
    template, _ = _template(tmp_path)
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", tmp_path / "out", desktop_id="ok", name="Ok", template_root=template, **kwargs)


def test_missing_or_bad_manifest_binary_is_rejected_before_patch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template, _ = _template(tmp_path)
    (template / "app/desktop").unlink()
    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: pytest.fail("patch must not run"))
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", tmp_path / "out.tar.gz", platform="linux", format="tar.gz", desktop_id="ok", name="Ok", template_root=template)
    template, _ = _template(tmp_path / "other", platform="linux", arch="arm64")
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", tmp_path / "out2.tar.gz", platform="linux", format="tar.gz", desktop_id="ok", name="Ok", template_root=template)


def test_template_hash_mismatch_and_reserved_ids_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template, _ = _template(tmp_path)
    (template / "app/desktop").write_bytes(b"tampered after manifest creation")
    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: pytest.fail("patch must not run"))
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", tmp_path / "bad.tar.gz", platform="linux", format="tar.gz", desktop_id="ok", name="Ok", template_root=template)
    for invalid in ("../bad", "CON", "con.app", "a..b", "x" * 65):
        with pytest.raises(C2AError):
            export_desktop(_files(), "index.html", tmp_path / f"{len(invalid)}.tar.gz", platform="linux", format="tar.gz", desktop_id=invalid, name="Ok", template_root=template)


def test_template_declared_size_mismatch_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template, _ = _template(tmp_path)
    manifest_path = template / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["size"] = 999
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: pytest.fail("patch must not run"))

    with pytest.raises(C2AError, match="size does not match"):
        export_desktop(
            _files(),
            "index.html",
            tmp_path / "size-mismatch.tar.gz",
            platform="linux",
            format="tar.gz",
            desktop_id="ok",
            name="Ok",
            template_root=template,
        )


def test_entry_path_overwrite_and_unsafe_id_are_rejected(tmp_path: Path) -> None:
    template, _ = _template(tmp_path)
    with pytest.raises(C2AError):
        export_desktop(_files(), "missing.html", tmp_path / "x.tar.gz", platform="linux", format="tar.gz", desktop_id="ok", name="Ok", template_root=template)
    output = tmp_path / "exists.tar.gz"
    output.write_bytes(b"existing")
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", output, platform="linux", format="tar.gz", desktop_id="ok", name="Ok", template_root=template)
    with pytest.raises(C2AError):
        export_desktop(_files(), "index.html", tmp_path / "unsafe.tar.gz", platform="linux", format="tar.gz", desktop_id="../bad", name="Ok", template_root=template)


@pytest.mark.parametrize(("platform", "output_format"), [("windows", "folder"), ("windows", "zip"), ("linux", "tar.gz")])
def test_shipped_product_templates_are_hash_pinned_and_exportable(
    platform: str, output_format: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template = Path(__file__).resolve().parents[1] / "cli" / "c2a" / "desktop_templates" / f"{platform}-x86_64"
    manifest = json.loads((template / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["platform"] == platform
    assert manifest["architecture"] == "x86_64"
    assert manifest["schema_version"] == 1
    executable = template / manifest["executable"]
    digest = hashlib.sha256(executable.read_bytes()).hexdigest()
    assert len(manifest["files"]) == 1
    assert manifest["files"][0] == {
        "path": executable.name,
        "sha256": digest,
        "executable": True,
        **({"size": executable.stat().st_size} if platform == "windows" else {}),
    }

    class Result:
        html_bytes = b"<html>patched</html>"

    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: Result())
    suffix = "folder" if output_format == "folder" else output_format
    output = tmp_path / f"{platform}-{suffix}"
    result = export_desktop(
        _files(),
        "index.html",
        output,
        platform=platform,
        format=output_format,
        desktop_id="demo",
        name="Demo",
        template_root=template,
    )
    assert result.executable_sha256 == digest
    if output_format == "folder":
        assert (output / manifest["executable"]).read_bytes() == executable.read_bytes()
        assert (output / "THIRD_PARTY_NOTICES").is_file()
    elif output_format == "zip":
        with zipfile.ZipFile(output) as archive:
            assert archive.read(manifest["executable"]) == executable.read_bytes()
            assert "THIRD_PARTY_NOTICES" in archive.namelist()
    else:
        with tarfile.open(output, "r:gz") as archive:
            members = {item.name: item for item in archive.getmembers()}
            assert archive.extractfile(manifest["executable"]).read() == executable.read_bytes()
            assert members["run-linux.sh"].mode & 0o777 == 0o755
            assert "THIRD_PARTY_NOTICES" in members


def test_windows_folder_and_zip_exports_share_identical_prebuilt_executable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template = Path(__file__).resolve().parents[1] / "cli" / "c2a" / "desktop_templates" / "windows-x86_64"
    manifest = json.loads((template / "manifest.json").read_text(encoding="utf-8"))
    executable = manifest["executable"]

    class Result:
        html_bytes = b"<html>patched</html>"

    monkeypatch.setattr("c2a.desktop_export.patch_html", lambda *_args, **_kwargs: Result())
    folder = tmp_path / "windows-folder"
    archive = tmp_path / "windows.zip"
    export_desktop(_files(), "index.html", folder, platform="windows", format="folder", desktop_id="demo", name="Demo", template_root=template)
    export_desktop(_files(), "index.html", archive, platform="windows", format="zip", desktop_id="demo", name="Demo", template_root=template)
    folder_bytes = (folder / executable).read_bytes()
    with zipfile.ZipFile(archive) as package:
        zip_bytes = package.read(executable)
    assert folder_bytes == zip_bytes == (template / executable).read_bytes()
    assert hashlib.sha256(folder_bytes).hexdigest() == manifest["files"][0]["sha256"]


def test_desktop_binary_manifests_and_common_assets_are_in_wheel_package_data() -> None:
    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["c2a"]
    for pattern in (
        "desktop_templates/windows-x86_64/*",
        "desktop_templates/linux-x86_64/*",
        "desktop_templates/common/*",
    ):
        assert pattern in patterns
    for relative in (
        "cli/c2a/desktop_templates/windows-x86_64/manifest.json",
        "cli/c2a/desktop_templates/linux-x86_64/manifest.json",
        "cli/c2a/desktop_templates/common/run-linux.sh",
        "cli/c2a/desktop_templates/common/THIRD_PARTY_NOTICES",
    ):
        assert (root / relative).is_file()
