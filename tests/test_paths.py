import json

from c2a import paths


def test_template_manifest_prefers_apk_sibling(tmp_path, monkeypatch):
    apk_dir = tmp_path / "external-template"
    apk_dir.mkdir()
    apk = apk_dir / "custom.apk"
    apk.write_bytes(b"apk")
    sibling = apk_dir / "manifest.json"
    sibling.write_text(json.dumps({"schema": 1, "contract": {"source": "sibling"}}), encoding="utf-8")

    packaged = paths.resource("templates", "manifest.json")
    packaged.parent.mkdir(parents=True, exist_ok=True)
    original_package_manifest = packaged.read_bytes() if packaged.exists() else None
    try:
        packaged.write_text(json.dumps({"schema": 1, "contract": {"source": "package"}}), encoding="utf-8")
        monkeypatch.setenv("C2A_TEMPLATE", str(apk))
        monkeypatch.delenv("C2A_TEMPLATE_MANIFEST", raising=False)
        assert paths.template_apk() == apk.resolve()
        assert paths.template_manifest() == sibling.resolve()
    finally:
        if original_package_manifest is not None:
            packaged.write_bytes(original_package_manifest)
        elif packaged.exists():
            packaged.unlink()


def test_paths_are_independent_of_current_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    repo_root = paths.repo_root()
    assert (repo_root / "pyproject.toml").is_file()
    assert (repo_root / "template").is_dir()
    assert paths.pkg_root().name == "c2a"
    assert paths.resource("missing", "asset").parent == paths.pkg_root() / "missing"
