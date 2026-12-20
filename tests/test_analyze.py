import json
from pathlib import Path
from types import SimpleNamespace

import c2a.analyze as analyze_module
import pytest
from c2a.analyze import (
    MAX_INPUT_BYTES,
    _Document,
    _Script,
    _srcset_urls,
    analyze_bytes,
    analyze_file,
)
from c2a.analyze_document import _Document as document_module_Document
from c2a.analyze_document import _Script as document_module_Script
from c2a.analyze_document import _srcset_urls as document_module_srcset_urls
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


def test_project_mode_resolves_nested_entry_resources_and_imports():
    html = b"""<!doctype html><html><head>
    <link rel="stylesheet" href="../css/site.css">
    <style>.hero { background: url('../img/bg.png?cache=1#top') }</style>
    </head><body><img src="../img/logo.png" srcset="../img/small.png 1x, ../img/large.png 2x">
    <script src="../js/app.js"></script><script type="module">import './chunk.js'; fetch('../data.json');</script>
    </body></html>"""
    project_files = {
        "pages/home.html": html,
        "css/site.css": b"",
        "img/bg.png": b"",
        "img/logo.png": b"",
        "img/small.png": b"",
        "img/large.png": b"",
        "js/app.js": b"",
        "pages/chunk.js": b"",
        "data.json": b"",
    }
    result = analyze_bytes(
        html,
        project_files=project_files,
        entry_path="pages/home.html",
    )
    assert not [warning for warning in result.warnings if warning.code == "MULTI_FILE"]


def test_project_mode_warns_for_missing_and_out_of_root_references_without_e0106():
    html = b"""<html><head><style>.x{background:url('./missing.png')}</style></head><body>
    <img src="../../outside.png"><script src="./missing.js"></script>
    <script>fetch('..\\outside.json'); new Worker('/root.js'); import('./missing-module.js')</script>
    </body></html>"""
    result = analyze_bytes(
        html,
        project_files={"nested/index.html": html},
        entry_path="nested/index.html",
    )
    multi = [warning for warning in result.warnings if warning.code == "MULTI_FILE"]
    assert len(multi) == 6
    assert all(warning.severity == "warn" for warning in multi)
    assert {warning.params["reason"] for warning in multi} == {"missing", "outside", "unsafe"}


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


def test_parser_models_are_reexported_with_legacy_identity_and_behavior():
    assert analyze_module._Script is document_module_Script
    assert analyze_module._Document is document_module_Document
    assert analyze_module._srcset_urls is document_module_srcset_urls
    assert _Script is document_module_Script
    assert _Document is document_module_Document
    assert _srcset_urls is document_module_srcset_urls

    document = _Document()
    document.feed(
        '<html><head><title>One &amp; Two</title><style>.x{color:red}</style>'
        '</head><body><img srcset="one.png 1x, data:image/svg+xml,a,b 2x">'
        '<script type="text/JSX">const value = "<Tag />";</script>'
        '<p>Visible</p></body></html>'
    )
    document.close()

    assert document.scripts[0].type == "text/jsx"
    assert document.scripts[0].text == 'const value = "<Tag />";'
    assert document.title_chunks == ["One & Two"]
    assert document.styles == [".x{color:red}"]
    assert document.visible_text == ["Visible"]
    assert document.srcset_refs == ["one.png", "data:image/svg+xml,a,b"]


def test_autoplay_suggestion_only_detects_real_audio_video_elements():
    detected = analyze_bytes(
        b"<html><body><audio autoplay></audio><video autoplay='true'></video></body></html>"
    )
    assert [warning.code for warning in detected.warnings if warning.code == "MEDIA_AUTOPLAY"] == ["MEDIA_AUTOPLAY"]
    assert detected.warnings[-1].params["suggestion"] == "media_autoplay"

    false_positive = analyze_bytes(
        b"<html><body><!-- <video autoplay> --><script>const x='<audio autoplay>';</script></body></html>"
    )
    assert not any(warning.code == "MEDIA_AUTOPLAY" for warning in false_positive.warnings)


def test_module_static_relative_import_is_recorded_as_warning_not_e0106():
    result = analyze_bytes(
        b"<!doctype html><html><head></head><body><script type='module'>import './module.js';</script></body></html>"
    )
    assert result.analysis.module_script is True
    assert result.analysis.relative_refs == ["./module.js"]
    assert [(warning.code, warning.severity) for warning in result.warnings] == [("MULTI_FILE", "warn")]


def test_importmap_imports_exact_and_prefix_mappings_are_not_local_file_warnings():
    result = analyze_bytes(
        b'''<!doctype html><html><head>
        <script type="importmap">{"imports":{"react":"https://esm.sh/react@18.3.1","react/":"https://esm.sh/react@18.3.1/"}}</script>
        </head><body><script type="module">
        import React from "react";
        import { jsx } from "react/jsx-runtime";
        import "./local.js";
        </script></body></html>'''
    )

    assert result.analysis.relative_refs == ["./local.js"]
    multi = [warning for warning in result.warnings if warning.code == "MULTI_FILE"]
    assert len(multi) == 1
    assert multi[0].params["kind"] == "module-import"


def test_importmap_scoped_prefix_mapping_is_not_a_local_file_warning():
    result = analyze_bytes(
        b'''<!doctype html><html><head>
        <script type="importmap">{"scopes":{"https://example.test/app/":{"react/":"https://esm.sh/react@18.3.1/"}}}</script>
        </head><body><script type="module">import { jsx } from "react/jsx-runtime";</script></body></html>'''
    )

    assert result.analysis.relative_refs == []
    assert not any(warning.code == "MULTI_FILE" for warning in result.warnings)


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


@pytest.mark.parametrize(
    ("code", "positive", "negative"),
    [
        (
            "KEYBOARD_ONLY",
            '<html><body><canvas></canvas><script>addEventListener("keydown",e=>move(e.key))</script></body></html>',
            '<html><body><canvas></canvas><script>addEventListener("keydown",e=>move(e.key));addEventListener("pointerdown",e=>movePointer(e))</script></body></html>',
        ),
        (
            "API_KEY_PLACEHOLDER",
            '<html><body><script>const apiKey="YOUR_OPENAI_API_KEY_HERE";</script></body></html>',
            '<html><body><script>const apiKey=process.env.OPENAI_API_KEY;</script></body></html>',
        ),
        (
            "API_KEY_EMBEDDED",
            '<html><body><script>const apiKey="sk-proj-1234567890abcdefghijklmnopqrst";fetch("https://api.openai.com/v1")</script></body></html>',
            '<html><body><script>const apiKey=process.env.OPENAI_API_KEY;</script></body></html>',
        ),
        (
            "API_KEY_PROMPT",
            '<html><body><script>const key=prompt("Enter your OpenAI API key");</script></body></html>',
            '<html><body><script>const name=prompt("What is your name?");</script></body></html>',
        ),
        (
            "MULTI_FILE",
            '<html><body><img src="./image.png"></body></html>',
            '<html><body><p>All content is inline.</p></body></html>',
        ),
        (
            "CDN_DEPENDENCE",
            '<html><head><script src="https://cdn.jsdelivr.net/npm/example"></script></head><body></body></html>',
            '<html><head><script src="https://example.com/app.js"></script></head><body></body></html>',
        ),
        (
            "WIDE_LAYOUT",
            '<html><head><style>.container{max-width:1200px}</style></head><body><div class="container"></div></body></html>',
            '<html><head><meta name="viewport" content="width=device-width, initial-scale=1"><style>.container{max-width:1200px}@media(max-width:600px){.container{width:100%}}</style></head><body><div class="container"></div></body></html>',
        ),
    ],
)
def test_extended_warnings_have_positive_and_counter_signal_pairs(code, positive, negative):
    positive_result = analyze_bytes(positive.encode(), allow_multifile=True)
    negative_result = analyze_bytes(negative.encode(), allow_multifile=True)
    positives = [warning for warning in positive_result.warnings if warning.code == code]
    negatives = [warning for warning in negative_result.warnings if warning.code == code]
    assert positives, code
    if code == "WIDE_LAYOUT":
        assert len(negatives) == 1 and negatives[0].severity == "info"
        assert "viewport-and-responsive-css" in negatives[0].params["counter_signals"]
    else:
        assert not negatives, code
    assert all(warning.confidence in {"high", "medium", "low"} for warning in positives)
    if code == "KEYBOARD_ONLY":
        assert positives[0].confidence == "medium"
    assert all(isinstance(warning.params.get("counter_signals"), list) for warning in positives)


def test_canvas_only_api_warning_has_direct_positive_and_negative_assertions():
    positive = analyze_bytes(b"<html><body><script>window.gemini.generateContent()</script></body></html>")
    negative = analyze_bytes(b"<html><body><script>window.canvasApp.render()</script></body></html>")

    assert any(warning.code == "CANVAS_ONLY_API" for warning in positive.warnings)
    assert not any(warning.code == "CANVAS_ONLY_API" for warning in negative.warnings)


def test_media_no_seek_warning_has_direct_positive_and_negative_assertions():
    positive = analyze_bytes(b'<html><body><audio src="sound.mp3"></audio></body></html>', allow_multifile=True)
    negative = analyze_bytes(b"<html><body><p>audio controls are documented here</p></body></html>")

    assert any(warning.code == "MEDIA_NO_SEEK" for warning in positive.warnings)
    assert not any(warning.code == "MEDIA_NO_SEEK" for warning in negative.warnings)


def test_service_worker_warning_has_direct_positive_and_negative_assertions():
    positive = analyze_bytes(
        b'<html><body><script>navigator.serviceWorker.register("sw.js")</script></body></html>',
        allow_multifile=True,
    )
    negative = analyze_bytes(b"<html><body><script>navigator.userAgent</script></body></html>")

    assert any(warning.code == "SERVICE_WORKER" for warning in positive.warnings)
    assert not any(warning.code == "SERVICE_WORKER" for warning in negative.warnings)


def test_big_data_uri_warning_has_direct_positive_and_negative_assertions():
    positive_uri = "data:image/png;base64," + "A" * 100_000
    negative_uri = "data:image/png;base64," + "A" * (99_999 - len("image/png;base64,"))
    positive = analyze_bytes(f'<html><body><img src="{positive_uri}"></body></html>'.encode())
    negative = analyze_bytes(f'<html><body><img src="{negative_uri}"></body></html>'.encode())

    assert any(warning.code == "BIG_DATA_URI" for warning in positive.warnings)
    assert not any(warning.code == "BIG_DATA_URI" for warning in negative.warnings)


def test_react_19_api_warning_has_direct_positive_and_negative_assertions():
    positive = analyze_bytes(b"<html><body><script>React.useOptimistic()</script></body></html>")
    negative = analyze_bytes(b"<html><body><script>React.createElement('div')</script></body></html>")

    assert any(warning.code == "REACT_19_API_ON_18" for warning in positive.warnings)
    assert not any(warning.code == "REACT_19_API_ON_18" for warning in negative.warnings)


def test_dom_keyboard_only_detection_defaults_medium_and_explicit_guidance_is_high():
    source = (
        '<html><body><div id="game" tabindex="0"></div><script>'
        'document.getElementById("game");addEventListener("keydown",e=>{game.textContent=e.key})'
        "</script></body></html>"
    )
    result = analyze_bytes(source.encode())
    warning = next(item for item in result.warnings if item.code == "KEYBOARD_ONLY")
    assert warning.confidence == "medium"

    guided = analyze_bytes(
        ("<html><body><p>Keyboard only: use arrow keys to move.</p>" + source.split("<body>", 1)[1]).encode()
    )
    guided_warning = next(item for item in guided.warnings if item.code == "KEYBOARD_ONLY")
    assert guided_warning.confidence == "high"

    korean_guidance = "\ud0a4\ubcf4\ub4dc\ub9cc \uc0ac\uc6a9\ud558\uc138\uc694."
    guided_korean = analyze_bytes(
        ("<html><body><p>" + korean_guidance + "</p>" + source.split("<body>", 1)[1]).encode()
    )
    korean_warning = next(item for item in guided_korean.warnings if item.code == "KEYBOARD_ONLY")
    assert korean_warning.confidence == "high"


@pytest.mark.parametrize(
    "source",
    [
        '<html><body><div id="game"></div><script>game.addEventListener("touchstart", play)</script></body></html>',
        '<html><body><div id="game"></div><script>game.ontouchmove = play; game.ontouchcancel = stop</script></body></html>',
    ],
)
def test_touch_only_detection_warns_for_touch_listeners_and_properties(source):
    result = analyze_bytes(source.encode())
    warning = next(item for item in result.warnings if item.code == "TOUCH_ONLY")
    assert warning.severity == "warn"
    assert warning.params == {"source": "touch-events", "counter_signals": []}


@pytest.mark.parametrize(
    "source",
    [
        '<html><body><div id="game"></div><script>addEventListener("keydown", play); addEventListener("touchstart", tap)</script></body></html>',
        '<html><body><div id="game"></div><script>addEventListener("click", play); addEventListener("touchend", tap)</script></body></html>',
        '<html><body><div id="game"></div><script>addEventListener("mousedown", play); addEventListener("touchmove", tap)</script></body></html>',
        '<html><body><div id="game"></div><script>addEventListener("pointerdown", play); addEventListener("touchcancel", tap)</script></body></html>',
        '<html><body><p>Tap the screen</p></body></html>',
    ],
)
def test_touch_only_requires_no_keyboard_or_desktop_input_signal(source):
    result = analyze_bytes(source.encode())
    assert not any(item.code == "TOUCH_ONLY" for item in result.warnings)


def test_api_key_values_are_redacted_from_warning_params_cleartext_and_json_report():
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    html = (
        '<html><head><script src="http://cdn.example/app.js?api_key=' + secret
        + '"></script></head><body><script>const apiKey="' + secret
        + '";fetch("https://api.openai.com/v1");</script></body></html>'
    ).encode()
    result = analyze_bytes(html, allow_multifile=True)
    report = json.dumps(result.to_dict(), ensure_ascii=False)
    assert secret not in report
    embedded = next(warning for warning in result.warnings if warning.code == "API_KEY_EMBEDDED")
    assert secret not in embedded.detail
    assert secret not in json.dumps(embedded.params)
    assert embedded.params["value_redacted"] is True
    assert "[redacted]" in json.dumps(result.analysis.cleartext)
    from c2a.build import _merge_warnings

    merged = _merge_warnings(result.warnings)
    merged_embedded = next(warning for warning in merged if warning["code"] == "API_KEY_EMBEDDED")
    assert merged_embedded["confidence"] == embedded.confidence
    assert merged_embedded["params"] == embedded.params


def test_api_key_embedded_scans_mixed_providers_headers_and_url_queries():
    google_key = "AIza" + "G" * 32
    openai_key = "sk-proj-" + "O" * 28
    html = (
        '<html><head><script>const provider="OpenAI";'
        f'fetch("/endpoint",{{headers:{{"x-api-key":"{google_key}"}}}});'
        f'</script></head><body><img src="./loader.js?api_key={openai_key}"></body></html>'
    ).encode()
    result = analyze_bytes(html, allow_multifile=True)
    embedded = [warning for warning in result.warnings if warning.code == "API_KEY_EMBEDDED"]

    assert {warning.params["provider"] for warning in embedded} == {"google", "openai"}
    assert "./loader.js?api_key=[redacted]" in result.analysis.relative_refs
    report = json.dumps(result.to_dict(), ensure_ascii=False)
    assert google_key not in report
    assert openai_key not in report


def test_api_key_detection_requires_a_local_key_field_and_matching_provider_context():
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    unrelated = [
        f"<html><body><p>Example value: {secret}</p></body></html>",
        f'<html><body><script>const sample="{secret}";</script></body></html>',
    ]
    for html in unrelated:
        result = analyze_bytes(html.encode(), allow_multifile=True)
        assert not any(warning.code == "API_KEY_EMBEDDED" for warning in result.warnings)
        assert secret not in json.dumps(result.to_dict())

    separate_script_context = analyze_bytes(
        (
            '<html><body><script>const provider="OpenAI";</script>'
            f'<script>const apiKey="{secret}";</script></body></html>'
        ).encode()
    )
    separate_warning = next(
        warning for warning in separate_script_context.warnings if warning.code == "API_KEY_EMBEDDED"
    )
    assert separate_warning.severity == "info"

    relevant = analyze_bytes(
        f'<html><body><script>const apiKey="{secret}";new OpenAI()</script></body></html>'.encode()
    )
    embedded = [warning for warning in relevant.warnings if warning.code == "API_KEY_EMBEDDED"]
    assert len(embedded) == 1
    assert embedded[0].severity == "warn"
    assert secret not in json.dumps(relevant.to_dict())


def test_api_key_provider_context_does_not_cross_promote_keys_or_placeholders():
    openai_key = "sk-proj-" + "O" * 28
    anthropic_key = "sk-ant-" + "A" * 24
    cases = (
        (
            (
                "<html><body><script>"
                f'const apiKey="{openai_key}";const token="{anthropic_key}";'
                "</script></body></html>"
            ),
            {"openai", "anthropic"},
        ),
        (
            (
                "<html><body><script>"
                f'const apiKey="{openai_key}";'
                'const fontStylesheet="https://fonts.googleapis.com/css2?family=Example";'
                "</script></body></html>"
            ),
            {"openai"},
        ),
        (
            (
                "<html><body><script>"
                f'const apiKey="{anthropic_key}";'
                'const example="YOUR_ANTHROPIC_API_KEY";'
                "</script></body></html>"
            ),
            {"anthropic"},
        ),
    )

    for html, expected_providers in cases:
        result = analyze_bytes(html.encode(), allow_multifile=True)
        embedded = [warning for warning in result.warnings if warning.code == "API_KEY_EMBEDDED"]
        assert {warning.params["provider"] for warning in embedded} == expected_providers
        assert all(warning.severity == "info" for warning in embedded)
        assert all(warning.confidence == "medium" for warning in embedded)
        report = json.dumps(result.to_dict(), ensure_ascii=False)
        assert openai_key not in report
        assert anthropic_key not in report


def test_bare_api_key_assignment_is_info_and_secret_never_reaches_output(tmp_path, capsys, caplog):
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    source = tmp_path / "bare-key.html"
    source.write_text(
        f'<html><body><script>const apiKey="{secret}";</script></body></html>',
        encoding="utf-8",
    )

    result = analyze_file(source)
    embedded = [warning for warning in result.warnings if warning.code == "API_KEY_EMBEDDED"]
    assert len(embedded) == 1
    assert embedded[0].severity == "info"
    assert embedded[0].params["provider"] == "openai"
    assert secret not in json.dumps(result.to_dict())

    assert main(["inspect", str(source)]) == 0
    assert secret not in capsys.readouterr().out
    assert main(["inspect", str(source), "--json"]) == 0
    assert secret not in capsys.readouterr().out
    assert secret not in caplog.text


def test_api_key_embedded_warn_wins_once_per_provider_over_bare_assignment():
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    html = (
        "<html><body>"
        f'<script>const apiKey="{secret}";new OpenAI();</script>'
        f'<script>const apiKey="{secret}";</script>'
        "</body></html>"
    )
    result = analyze_bytes(html.encode())
    embedded = [warning for warning in result.warnings if warning.code == "API_KEY_EMBEDDED"]

    assert len(embedded) == 1
    assert embedded[0].params["provider"] == "openai"
    assert embedded[0].severity == "warn"
    assert secret not in json.dumps(result.to_dict())


def test_api_key_prompt_ignores_provider_context_in_an_unrelated_script():
    html = (
        '<html><head><script>const provider="OpenAI";</script></head><body>'
        '<script>prompt("Enter your API key");</script></body></html>'
    )
    result = analyze_bytes(html.encode())

    assert not any(warning.code == "API_KEY_PROMPT" for warning in result.warnings)


def test_relative_refs_and_url_redaction_cover_sensitive_fragments_and_userinfo():
    from c2a.analyze import _redact_url

    url = "https://alice:query-pass@example.test/path?keep=visible&access_token=query-secret#access_token=fragment-secret&state=ok"
    redacted = _redact_url(url)
    assert redacted == (
        "https://[redacted]@example.test/path?keep=visible&access_token=[redacted]"
        "#access_token=[redacted]&state=ok"
    )

    relative = analyze_bytes(
        b'<html><body><script src="./loader.js?token=query-secret#secret=fragment-secret"></script></body></html>',
        allow_multifile=True,
    )
    assert relative.analysis.relative_refs == ["./loader.js?token=[redacted]#secret=[redacted]"]
    assert "query-secret" not in json.dumps(relative.to_dict())
    assert "fragment-secret" not in json.dumps(relative.to_dict())


def test_strict_promotes_extended_inspect_warnings_to_errors():
    from c2a.build import _ensure_valid_warnings

    result = analyze_bytes(
        b'<html><body><script>const apiKey="YOUR_OPENAI_API_KEY_HERE";</script></body></html>'
    )
    warning = next(item for item in result.warnings if item.code == "API_KEY_PLACEHOLDER")
    assert warning.severity == "warn"
    with pytest.raises(C2AError) as caught:
        _ensure_valid_warnings([warning.to_dict()], strict=True)
    assert caught.value.code == "E0201"


def test_strict_does_not_promote_informational_wide_layout_note():
    from c2a.build import _ensure_valid_warnings

    result = analyze_bytes(
        b'<html><head><meta name="viewport" content="width=device-width">'
        b"<style>.container{max-width:1200px}@media(max-width:600px){.container{width:100%}}</style>"
        b"</head><body><div class='container'></div></body></html>"
    )
    warning = next(item for item in result.warnings if item.code == "WIDE_LAYOUT")
    assert warning.severity == "info"
    _ensure_valid_warnings([warning.to_dict()], strict=True)


def test_javascript_comments_and_string_literals_do_not_create_key_or_keyboard_warnings():
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    html = (
        "<html><body><canvas></canvas><script>"
        f'const example = "const apiKey=\\\"{secret}\\\"; prompt(\\\'Enter OpenAI API key\\\'); addEventListener(\\\'keydown\\\')";'
        f'// const apiKey="{secret}"; prompt("Enter OpenAI API key"); addEventListener("keydown");'
        "</script></body></html>"
    ).encode()
    result = analyze_bytes(html)
    assert not {
        "API_KEY_EMBEDDED",
        "API_KEY_PLACEHOLDER",
        "API_KEY_PROMPT",
        "KEYBOARD_ONLY",
    } & {warning.code for warning in result.warnings}
    assert secret not in json.dumps(result.to_dict())


def test_cdn_warning_covers_stylesheets_modules_and_script_preloads_but_not_images():
    result = analyze_bytes(
        b'<!doctype html><html><head>'
        b'<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/site.css">'
        b'<link rel="modulepreload" href="https://unpkg.com/mod.js">'
        b'<link rel="preload" as="script" href="https://cdnjs.cloudflare.com/app.js">'
        b'<link rel="preload" as="image" href="https://cdn.jsdelivr.net/photo.png">'
        b"</head><body></body></html>"
    )
    warning = next(item for item in result.warnings if item.code == "CDN_DEPENDENCE")
    assert warning.severity == "warn"
    assert warning.confidence == "high"
    assert warning.params["resource_types"] == ["stylesheet", "module", "script"]
    assert set(warning.params["hosts"]) == {
        "cdn.jsdelivr.net",
        "unpkg.com",
        "cdnjs.cloudflare.com",
    }

    stylesheet_only = analyze_bytes(
        b'<html><head><link rel="stylesheet" href="https://fonts.googleapis.com/css"></head><body></body></html>'
    )
    style_warning = next(item for item in stylesheet_only.warnings if item.code == "CDN_DEPENDENCE")
    assert style_warning.severity == "warn"
    assert style_warning.confidence == "medium"


def test_cli_prints_inspect_preflight_before_invoking_build(tmp_path, monkeypatch, capsys):
    source = tmp_path / "cdn.html"
    source.write_text(
        '<html><head><script src="https://cdn.jsdelivr.net/npm/example"></script></head><body></body></html>',
        encoding="utf-8",
    )

    def fake_build(options):
        assert "CDN_DEPENDENCE" in capsys.readouterr().out
        return SimpleNamespace(
            report_path=tmp_path / "report.json",
            report={"warnings": []},
            fresh_salt=None,
            apk_path=None,
            duration_ms=0,
            notices=(),
            steps=(),
        )

    monkeypatch.setattr("c2a.cli.build_module.build_apk", fake_build)
    assert main(["build", str(source), "--name", "Preflight", "--dry-run"]) == 0


def test_cli_preflight_localizes_severity_and_confidence_in_korean(tmp_path, monkeypatch, capsys):
    source = tmp_path / "cdn.html"
    source.write_text(
        '<html><head><script src="https://cdn.jsdelivr.net/npm/example"></script></head><body></body></html>',
        encoding="utf-8",
    )
    observed = []

    def fake_build(options):
        observed.append(capsys.readouterr().out)
        return SimpleNamespace(
            report_path=tmp_path / "report.json",
            report={"warnings": []},
            fresh_salt=None,
            apk_path=None,
            duration_ms=0,
            notices=(),
            steps=(),
        )

    monkeypatch.setattr("c2a.cli.build_module.build_apk", fake_build)
    assert main(["--lang", "ko", "build", str(source), "--name", "Preflight", "--dry-run"]) == 0
    assert "[경고 · 높음] CDN_DEPENDENCE" in observed[0]


def test_api_key_detector_extraction_preserves_analyzer_compatibility_seam(monkeypatch):
    secret = "sk-proj-1234567890abcdefghijklmnopqrst"
    calls = []
    original = analyze_module._api_key_local_context

    def wrapped(script_text, current_match):
        calls.append(current_match.group("field"))
        return original(script_text, current_match)

    monkeypatch.setattr(analyze_module, "_api_key_local_context", wrapped)
    result = analyze_module.analyze_bytes(
        f'<html><body><script>const apiKey="{secret}";new OpenAI()</script></body></html>'.encode()
    )

    assert calls == ["apiKey"]
    warning = next(item for item in result.warnings if item.code == "API_KEY_EMBEDDED")
    assert warning.severity == "warn"
    assert secret not in json.dumps(result.to_dict())


def test_analysis_data_models_remain_reexported_from_analyze():
    import importlib

    models = importlib.import_module("c2a.analyze_models")
    assert analyze_module.Analysis is models.Analysis
    assert analyze_module.AnalysisWarning is models.AnalysisWarning
    assert analyze_module.AnalysisResult is models.AnalysisResult
    assert analyze_module.JsxInfo is models.JsxInfo
    assert analyze_module.ReactInfo is models.ReactInfo
