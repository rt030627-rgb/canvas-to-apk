from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PROBE = ROOT / "spikes" / "p2-tauri-template" / "scripts" / "package_probe.py"
SPEC = importlib.util.spec_from_file_location("p2_tauri_package_probe", PACKAGE_PROBE)
assert SPEC is not None and SPEC.loader is not None
package_probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package_probe)


def write_app(app_dir: Path, app_id: str, page: str) -> None:
    (app_dir / "www").mkdir(parents=True)
    (app_dir / "desktop.json").write_text(
        '{"id":"' + app_id + '"}\n', encoding="utf-8"
    )
    (app_dir / "icon.png").write_bytes(b"icon-" + app_id.encode())
    (app_dir / "www" / "index.html").write_text(page, encoding="utf-8")


def test_replacing_sidecar_app_does_not_change_template_executable_sha256(tmp_path: Path) -> None:
    template = tmp_path / "c2a-template"
    template.write_bytes(b"immutable native template bytes\x00\x01")
    template.chmod(0o755)
    app_a = tmp_path / "app-a"
    app_b = tmp_path / "app-b"
    write_app(app_a, "spike-a", "<h1>A</h1>")
    write_app(app_b, "spike-b", "<h1>B</h1>")

    bundle = tmp_path / "bundle"
    before = package_probe.sha256_file(template)
    assert package_probe.create_bundle(template, app_a, bundle) == before
    first_id = (bundle / "app" / "desktop.json").read_text(encoding="utf-8")
    assert "spike-a" in first_id

    after = package_probe.replace_app_only(bundle, app_b)
    assert after == before
    assert package_probe.sha256_file(bundle / template.name) == before
    second_id = (bundle / "app" / "desktop.json").read_text(encoding="utf-8")
    assert "spike-b" in second_id
    assert "spike-a" not in second_id
