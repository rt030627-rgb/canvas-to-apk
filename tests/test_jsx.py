import pytest
from c2a.errors import C2AError
from c2a.patch.jsx import transpile_jsx


def test_jsx_block_is_transformed_with_iife_and_preserves_source_structure():
    source = '''<!doctype html><html><head><script type="text/babel" data-presets="react" data-plugins="x">const App = () => <main>안녕</main>; document.body.appendChild(App());</script></head><body></body></html>'''
    output, info, warnings = transpile_jsx(source)
    assert info["mode"] == "pre"
    assert info["blocks"] == 1
    assert not warnings
    assert "type=\"text/babel\"" not in output
    assert "data-presets" not in output and "data-plugins" not in output
    assert 'id="c2a-jsx-1"' in output
    assert "React.createElement" in output
    assert r"\uC548\uB155" in output


def test_module_imports_use_esm_format():
    source = '''<html><head></head><body><script type="text/babel" data-type="module">import React from "react"; export const App = () => <main />;</script></body></html>'''
    output, info, warnings = transpile_jsx(source)
    assert info["mode"] == "pre"
    assert not warnings
    assert '<script id="c2a-jsx-1" type="module">' in output
    assert 'import React from "react"' in output
    assert "data-type" not in output


def test_each_jsx_block_is_transformed_independently():
    source = '''<html><head></head><body><script type="text/jsx">const A=()=> <p>A</p>; console.log(A());</script><script type="text/babel">const B=()=> <p>B</p>; console.log(B());</script></body></html>'''
    output, info, warnings = transpile_jsx(source)
    assert info["blocks"] == 2
    assert output.count("React.createElement") == 2
    assert 'id="c2a-jsx-1"' in output and 'id="c2a-jsx-2"' in output
    assert "text/jsx" not in output and "text/babel" not in output
    assert not warnings


def test_missing_esbuild_falls_back_to_original_runtime(monkeypatch):
    import c2a.patch.jsx as jsx_module

    monkeypatch.setattr(jsx_module.shutil, "which", lambda _command: None)
    source = '<html><head><script src="https://cdnjs.cloudflare.com/ajax/libs/babel-standalone/7/babel.min.js"></script></head><body><script type="text/babel">const App=()=> <p>hello</p>;</script></body></html>'
    output, info, warnings = transpile_jsx(source)
    assert output == source
    assert info["mode"] == "runtime"
    assert any(item["code"] == "E0202" for item in warnings)
    assert any(item["code"] == "JSX_RUNTIME_REQUIRED" for item in warnings)


def test_missing_esbuild_with_strict_mode_errors(monkeypatch):
    import c2a.patch.jsx as jsx_module

    monkeypatch.setattr(jsx_module.shutil, "which", lambda _command: None)
    with pytest.raises(C2AError) as caught:
        transpile_jsx('<html><body><script type="text/babel">const A=()=> <p/>;</script></body></html>', strict=True)
    assert caught.value.code == "E0201"


def test_partial_syntax_failure_discards_all_transformed_blocks():
    source = '''<html><head></head><body>
<script src="https://cdnjs.cloudflare.com/ajax/libs/babel-standalone/7/babel.min.js"></script>
<script type="text/babel">const Good=()=> <p>good</p>;</script>
<script type="text/babel">function Broken( { return <div>; }</script>
</body></html>'''
    output, info, warnings = transpile_jsx(source)
    assert output == source
    assert info["mode"] == "runtime"
    assert info["failures"] and info["failures"][0]["block"] == "2"
    assert any(item["code"] == "JSX_TRANSPILE_PARTIAL" for item in warnings)
    assert "id=\"c2a-jsx-1\"" not in output


def test_partial_syntax_failure_strict_errors_without_runtime_fallback():
    source = '<html><body><script type="text/babel">function Broken( { return <div>; }</script></body></html>'
    with pytest.raises(C2AError) as caught:
        transpile_jsx(source, strict=True)
    assert caught.value.code == "E0201"
