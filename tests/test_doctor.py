import json
import shutil
from pathlib import Path

from c2a.doctor import collect_checks, exit_code_for


def test_doctor_reports_template_drift_for_one_byte_mutation(tmp_path, monkeypatch):
    original = Path(__file__).resolve().parents[1] / "template" / "template.apk"
    damaged = tmp_path / "template.apk"
    shutil.copyfile(original, damaged)
    with damaged.open("r+b") as stream:
        stream.seek(0)
        first = stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0] ^ 1]))
    manifest = json.loads((original.parent / "manifest.json").read_text(encoding="utf-8"))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setenv("C2A_TEMPLATE", str(damaged))
    monkeypatch.delenv("C2A_TEMPLATE_MANIFEST", raising=False)

    checks = collect_checks()
    drift = [item for item in checks if item.code == "E0004"]
    assert drift
    assert any("SHA-256 mismatch" in item.detail for item in drift)
    assert exit_code_for(checks) == 2


def test_missing_p1_3_fonts_are_e0302_error(monkeypatch, tmp_path):
    monkeypatch.setattr("c2a.doctor.resource", lambda *parts: tmp_path / "missing-fonts")
    checks = collect_checks(fonts=True)
    font_checks = [item for item in checks if item.name == "Font Manager"]
    assert len(font_checks) == 1
    assert font_checks[0].status == "error"
    assert font_checks[0].code == "E0302"
    assert exit_code_for(font_checks) == 1


def test_doctor_accepts_usable_bundled_fonts_and_licenses():
    checks = collect_checks(fonts=True)
    font_checks = [item for item in checks if item.name == "Font Manager"]
    assert len(font_checks) == 1
    assert font_checks[0].status == "ok"
    assert "NotoColorEmoji.ttf" in font_checks[0].detail
    assert "3 licenses available" in font_checks[0].detail
