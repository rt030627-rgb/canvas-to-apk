from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from c2a import desktop_export
from c2a.cli import _parser, main


def test_desktop_cli_exports_project_assets_and_forwards_desktop_patch_options(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    project = tmp_path / "project"
    (project / "assets").mkdir(parents=True)
    (project / "index.html").write_text(
        "<html><head><title>CLI Desktop</title></head><body><script src='assets/app.js'></script></body></html>",
        encoding="utf-8",
    )
    (project / "assets" / "app.js").write_text("window.ready=true;", encoding="utf-8")
    calls: list[dict[str, object]] = []

    def fake_export(project_files, entry_path, output_path, **kwargs):
        calls.append(
            {
                "project_files": dict(project_files),
                "entry_path": entry_path,
                "output_path": output_path,
                **kwargs,
            }
        )
        return SimpleNamespace(
            output_path=output_path,
            platform=kwargs["platform"],
            format=kwargs["format"],
            executable_sha256="a" * 64,
        )

    monkeypatch.setattr(desktop_export, "export_desktop", fake_export)
    exit_code = main(
        [
            "desktop",
            str(project),
            "--platform",
            "windows",
            "--format",
            "zip",
            "--desktop-id",
            "demo-app",
            "--out",
            str(tmp_path / "demo.zip"),
            "--jsx",
            "off",
            "--transpiler",
            "none",
            "--react",
            "off",
            "--offline-bundle",
            "--transparent",
            "--always-on-top",
            "--frameless",
        ]
    )

    assert exit_code == 0
    assert len(calls) == 1
    call = calls[0]
    assert call["entry_path"] == "index.html"
    assert call["project_files"]["assets/app.js"] == b"window.ready=true;"
    assert call["name"] == "CLI Desktop"
    assert call["desktop_id"] == "demo-app"
    assert call["offline_bundle"] is True
    assert call["transparent"] is True
    assert call["always_on_top"] is True
    assert call["frameless"] is True
    assert call["patch_options"] == {
        "encoding": None,
        "jsx": "off",
        "jsx_transpiler": "none",
        "strict_jsx": False,
        "react": "off",
        "react_version": "18.3.1",
    }
    captured = capsys.readouterr()
    assert "Template executable SHA-256:" in captured.out
    assert "Opaque HTML/body backgrounds can hide desktop window transparency." in captured.err


def test_desktop_cli_offline_bundle_defaults_to_false(tmp_path: Path) -> None:
    args = _parser().parse_args(
        [
            "desktop",
            str(tmp_path / "input.html"),
            "--platform",
            "windows",
            "--format",
            "zip",
            "--desktop-id",
            "demo",
            "--out",
            str(tmp_path / "demo.zip"),
        ]
    )
    assert args.offline_bundle is False
    assert args.transparent is False
    assert args.always_on_top is False
    assert args.frameless is False


def test_desktop_cli_explicit_name_overrides_html_title(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "app.html"
    source.write_text("<html><head><title>HTML title</title></head></html>", encoding="utf-8")
    names: list[str] = []

    def fake_export(_files, _entry, _output, **kwargs):
        names.append(kwargs["name"])
        return SimpleNamespace(
            output_path=_output,
            platform=kwargs["platform"],
            format=kwargs["format"],
            executable_sha256="b" * 64,
        )

    monkeypatch.setattr(desktop_export, "export_desktop", fake_export)
    assert main(
        [
            "desktop",
            str(source),
            "--platform",
            "linux",
            "--format",
            "tar.gz",
            "--desktop-id",
            "demo",
            "--name",
            "Chosen name",
            "--out",
            str(tmp_path / "demo.tar.gz"),
        ]
    ) == 0
    assert names == ["Chosen name"]
