import json
from pathlib import Path

import pytest
from c2a.analyze import MAX_INPUT_BYTES, analyze_bytes, analyze_file
from c2a.cli import main
from c2a.errors import C2AError
from c2a.patch import PatchOptions, patch_html

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("number", ["01", "02", "03", "04", "05", "06"])
def test_fixture_analysis_matches_frozen_snapshot(number):
    source = next((ROOT / "fixtures").glob(f"{number}-*.html"))
    relative = source.relative_to(ROOT).as_posix()
    actual = analyze_file(relative).to_dict()
    expected = json.loads((ROOT / "fixtures" / "expected" / f"{number}.analysis.json").read_text(encoding="utf-8"))
    assert actual == expected


@pytest.mark.parametrize(
    ("fixture", "expected_code"),
    [
        ("01-no-html.html", "E0104"),
        ("02-multifile.html", "E0106"),
        ("03-huge.html", "E0105"),
        ("04-mojibake.html", "E0102"),
    ],
)
def test_bad_fixtures_fail_with_distinct_input_codes(fixture, expected_code, tmp_path):
    source = ROOT / "fixtures" / "bad" / fixture
    if fixture == "03-huge.html":
        source = tmp_path / fixture
        target_size = 31 * 1024 * 1024
        prefix = b"<!doctype html><html><body>"
        suffix = b"</body></html>"
        source.write_bytes(prefix + b"x" * (target_size - len(prefix) - len(suffix)) + suffix)
        assert source.stat().st_size == target_size

    with pytest.raises(C2AError) as caught:
        analyze_file(source)
    assert caught.value.code == expected_code
    assert caught.value.exit_code == 1


def test_analyzer_accepts_exactly_30mb_and_rejects_anything_larger():
    assert MAX_INPUT_BYTES == 30 * 1024 * 1024
    prefix = b"<html><body>"
    suffix = b"</body></html>"
    raw = prefix + b"x" * (MAX_INPUT_BYTES - len(prefix) - len(suffix)) + suffix

    result = analyze_bytes(raw)
    assert result.analysis.bytes == MAX_INPUT_BYTES

    with pytest.raises(C2AError) as caught:
        analyze_bytes(raw + b"x")
    assert caught.value.code == "E0105"
    assert "30 MB" in caught.value.msg


def test_inspect_json_exposes_jsx_and_react_script_state(capsys):
    assert main(["inspect", "fixtures/02-react-jsx-babel.html", "--json"]) == 0
    jsx_report = json.loads(capsys.readouterr().out)
    assert jsx_report["analysis"]["jsx"] == {
        "found": True,
        "confidence": "high",
        "blocks": 1,
        "babelCdn": True,
    }
    assert jsx_report["analysis"]["react"]["bareImport"] is False

    assert main(["inspect", "fixtures/06-react-global-no-runtime.html", "--json"]) == 0
    react_report = json.loads(capsys.readouterr().out)
    assert react_report["analysis"]["react"]["global"] is True
    assert react_report["analysis"]["react"]["scriptPresent"] is False


@pytest.mark.parametrize("number", ["01", "02", "03", "04", "05", "06"])
def test_inspect_json_reports_stable_default_patch_block_hash(number, capsys):
    source = next((ROOT / "fixtures").glob(f"{number}-*.html"))
    relative = source.relative_to(ROOT).as_posix()
    expected = patch_html(source.read_bytes(), PatchOptions(), input_path=relative).report["transform"]["blockHash"]
    observed = []
    for _ in range(2):
        assert main(["inspect", relative, "--json"]) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["schema"] == 2
        assert report["transform"]["blockHash"] == expected
        observed.append(report["transform"]["blockHash"])
    assert observed[0] == observed[1]


def test_m8_collects_relative_refs_without_extension_filter_and_allow_flag_downgrades(capsys):
    html = b"""<!doctype html><html><head>
    <style>.hero { background-image: url(./bg.png) }</style>
    </head><body>
    <img src='./logo.png' srcset='./small.webp 1x, ./large.avif 2x'>
    <script>fetch('./data.json')</script>
    </body></html>"""
    with pytest.raises(C2AError) as caught:
        analyze_bytes(html)
    assert caught.value.code == "E0106"
    assert "./logo.png" in caught.value.msg

    assert main(["inspect", "fixtures/bad/02-multifile.html", "--allow-multifile", "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["analysis"]["relative_refs"] == ["./app.js"]
    multi = [warning for warning in output["warnings"] if warning["code"] == "MULTI_FILE"]
    assert len(multi) == 1
    assert multi[0]["severity"] == "warn"

    result = analyze_bytes(html, allow_multifile=True)
    refs = result.analysis.relative_refs
    assert set(refs) == {"./logo.png", "./small.webp", "./large.avif", "./bg.png", "./data.json"}
    assert all(warning.severity == "warn" for warning in result.warnings if warning.code == "MULTI_FILE")


def test_m8_does_not_warn_for_plain_max_width_1200px_card_layout():
    result = analyze_bytes(
        b"<!doctype html><html><head><style>.card{max-width:1200px;margin:auto}</style></head><body><article class='card'>Card</article></body></html>"
    )
    assert result.analysis.fixed_width == []
    assert not any(warning.code == "WIDE_LAYOUT" for warning in result.warnings)


def test_container_max_width_threshold_and_actual_fixed_widths_are_detected():
    result = analyze_bytes(
        b"<!doctype html><html><head><style>.container{max-width:1200px}.small{max-width:900px}.pane{min-width:1100px}</style></head><body><div class='w-[1300px]'></div></body></html>"
    )
    assert result.analysis.fixed_width == ["1300px", "1200px", "1100px"]
    assert any(warning.code == "WIDE_LAYOUT" for warning in result.warnings)


def test_media_query_width_is_not_reported_and_real_fixed_width_fixture_still_is():
    artifact = analyze_file(ROOT / "fixtures" / "07-claude-artifact-expense.html")
    assert artifact.analysis.fixed_width == []
    assert not any(warning.code == "WIDE_LAYOUT" for warning in artifact.warnings)

    fixed_layout = analyze_file(ROOT / "fixtures" / "01-tailwind-static.html")
    assert fixed_layout.analysis.fixed_width
    assert any(warning.code == "WIDE_LAYOUT" for warning in fixed_layout.warnings)


@pytest.mark.parametrize(("width", "detected"), [(100, False), (512, False), (999, False), (1023, False), (1024, True)])
def test_container_max_width_is_detected_only_at_or_above_1024(width, detected):
    html = (
        "<!doctype html><html><head><style>"
        f".container{{max-width:{width}px}}"
        "</style></head><body><div class='container'>Card</div></body></html>"
    ).encode()
    result = analyze_bytes(html)

    assert bool(result.analysis.fixed_width) is detected
    assert any(warning.code == "WIDE_LAYOUT" for warning in result.warnings) is detected
    assert result.analysis.fixed_width == ([f"{width}px"] if detected else [])


def test_htmlparser_keeps_markup_like_script_text_out_of_tag_signals():
    result = analyze_bytes(
        b"<!doctype html><html><head><script>const demo = '<video style=\\\"width:1200px\\\">';</script></head><body></body></html>"
    )
    assert result.analysis.media is False
    assert result.analysis.fixed_width == []


def test_module_static_relative_import_is_recorded_as_warning_not_e0106():
    result = analyze_bytes(
        b"<!doctype html><html><head></head><body><script type='module'>import './module.js';</script></body></html>"
    )
    assert result.analysis.module_script is True
    assert result.analysis.relative_refs == ["./module.js"]
    assert [(warning.code, warning.severity) for warning in result.warnings] == [("MULTI_FILE", "warn")]


def test_reference_scheme_exclusions_and_host_cleartext_signals():
    result = analyze_bytes(
        b"<!doctype html><html><head><script src='http://cdn.example/app.js'></script></head><body><a href='#section'>x</a><img src='data:image/png;base64,AA=='><script>fetch('//cdn.example/x');</script></body></html>"
    )
    assert result.analysis.relative_refs == []
    assert result.analysis.hosts == ["cdn.example"]
    assert result.analysis.cleartext == ["http://cdn.example/app.js"]
    assert [warning.code for warning in result.warnings] == ["CLEARTEXT_CDN"]


def test_empty_nul_and_missing_inputs_have_documented_codes(tmp_path):
    with pytest.raises(C2AError) as empty:
        analyze_bytes(b"")
    assert empty.value.code == "E0103"

    with pytest.raises(C2AError) as binary:
        analyze_bytes(b"<!doctype html><html>\x00</html>")
    assert binary.value.code == "E0107"

    with pytest.raises(C2AError) as missing:
        analyze_file(tmp_path / "missing.html")
    assert missing.value.code == "E0101"


def test_bad_charset_can_be_overridden_explicitly():
    source = ROOT / "fixtures" / "bad" / "04-mojibake.html"
    with pytest.raises(C2AError) as default:
        analyze_file(source)
    assert default.value.code == "E0102"

    result = analyze_file(source, encoding="cp949")
    assert result.analysis.has_html and result.analysis.has_body
