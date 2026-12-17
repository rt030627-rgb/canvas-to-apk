import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from c2a.errors import C2AError
from c2a.patch import PatchOptions, patch_html
from c2a.patch.html import scan_html

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
FIXED = {"build_id": "b_gate", "built_at": "2026-12-12T20:00:00+09:00"}


def patch_fixture(number: str, **kwargs):
    source = next(FIXTURES.glob(f"{number}-*.html")).read_bytes()
    return patch_html(source, PatchOptions(**FIXED, **kwargs))


def _id_count(html: str, element_id: str) -> int:
    return sum(node.attrs.get("id") == element_id for node in scan_html(html).elements)


def test_fixture_02_pretranspiles_jsx_and_removes_babel_cdn_idempotently():
    result = patch_fixture("02")
    assert result.report["transform"]["jsx"]["mode"] == "pre"
    assert 'type="text/babel"' not in result.html
    assert "babel.min.js" not in result.html
    assert "React.createElement" in result.html
    assert "c2a-jsx-1" in result.html
    assert result.report["transform"]["react"]["mode"] == "present"

    repatched = patch_html(result.html, PatchOptions(**FIXED))
    assert repatched.html_bytes == result.html_bytes
    assert repatched.report["transform"]["blockHash"] == result.report["transform"]["blockHash"]


def test_fixture_06_react_umd_is_inserted_after_charset_and_before_inline_script():
    result = patch_fixture("06")
    html = result.html
    assert _id_count(html, "c2a-react") == 1
    assert _id_count(html, "c2a-react-dom") == 1
    charset_end = html.index(">", html.index("<meta charset")) + 1
    assert html[charset_end:].startswith('<script id="c2a-react"')
    assert html.index("id=\"c2a-react-dom\"") < html.index("const App =")
    assert 'integrity="sha384-DGyLxAyjq0f9SPpVevD6IgztCFlnMF6oW/XQGmfe+IsZ8TqEiDrcHkMLKI6fiB/Z"' in html
    assert 'integrity="sha384-gTGxhz21lVGYNMcdJOyq01Edg0jhn/c22nsx0kyqP0TxaV5WVdsSH1fSDUf5YJj1"' in html
    assert html.count('crossorigin="anonymous"') >= 2
    assert result.report["transform"]["react"]["mode"] == "inject"
    assert result.report["offline"]["needed"] is True

    repatched = patch_html(html, PatchOptions(**FIXED))
    assert repatched.html_bytes == result.html_bytes
    assert _id_count(repatched.html, "c2a-react") == 1
    assert _id_count(repatched.html, "c2a-react-dom") == 1


def test_react_off_warns_and_strict_runtime_fails_closed():
    result = patch_fixture("06", react="off")
    assert _id_count(result.html, "c2a-react") == 0
    assert _id_count(result.html, "c2a-react-dom") == 0
    assert any(warning["code"] == "NEEDS_RUNTIME" and warning["severity"] == "warn" for warning in result.report["warnings"])
    with pytest.raises(C2AError) as caught:
        patch_fixture("06", react="off", strict_runtime=True)
    assert caught.value.code == "E0205"


def test_react_version_gate_accepts_18_and_rejects_19():
    result = patch_fixture("06", react_version="18.2.0")
    assert "react@18.2.0/umd/react.production.min.js" in result.html
    with pytest.raises(C2AError) as caught:
        patch_fixture("06", react_version="19.0.0")
    assert caught.value.code == "E0207"


def test_existing_importmap_merges_user_keys_once_before_module_and_user_wins():
    html = '''<!doctype html><html><head>
<script type="importmap">{"imports":{"react":"/vendor/react.js","custom":"/custom.js"}}</script>
<script type="module">import React from "react"; import custom from "custom"; import {Icon} from "lucide-react";</script>
</head><body></body></html>'''
    result = patch_html(html, PatchOptions(**FIXED))
    document = scan_html(result.html)
    maps = [node for node in document.by_tag("script") if node.attrs.get("type") == "importmap"]
    modules = [node for node in document.by_tag("script") if node.attrs.get("type") == "module"]
    assert len(maps) == 1
    assert maps[0].attrs.get("id") == "c2a-importmap"
    assert maps[0].start < modules[0].start
    mapping = json.loads(result.html[maps[0].content_start:maps[0].content_end(len(result.html))])
    assert mapping["imports"]["react"] == "/vendor/react.js"
    assert mapping["imports"]["custom"] == "/custom.js"
    assert "lucide-react" in mapping["imports"]


def test_invalid_importmap_is_preserved_without_adding_a_second_map():
    html = '''<!doctype html><html><head><script type="importmap">{bad json}</script>
<script type="module">import x from "unknown-package";</script></head><body></body></html>'''
    result = patch_html(html, PatchOptions(**FIXED))
    assert "<script type=\"importmap\">{bad json}</script>" in result.html
    assert result.html.count("type=\"importmap\"") == 1
    assert result.report["transform"]["importmap"]["mode"] == "skipped_invalid"
    assert any(item["code"] == "IMPORTMAP_INVALID" for item in result.report["warnings"])
    with pytest.raises(C2AError) as caught:
        patch_html(html, PatchOptions(**FIXED, strict_imports=True))
    assert caught.value.code == "E0206"


def test_late_importmap_is_moved_and_warned():
    html = '''<!doctype html><html><head><script type="module">import x from "lucide-react";</script>
<script type="importmap">{"imports":{"custom":"/custom.js"}}</script></head><body></body></html>'''
    result = patch_html(html, PatchOptions(**FIXED))
    assert result.html.index('type="importmap"') < result.html.index('type="module"')
    assert any(item["code"] == "E0204" and item["severity"] == "info" for item in result.report["warnings"])


def test_react_esm_adds_importmap_before_module_shim():
    result = patch_fixture("06", react="esm")
    assert result.report["transform"]["react"]["mode"] == "esm"
    assert result.html.index('type="importmap"') < result.html.index('id="c2a-react"')
    assert _id_count(result.html, "c2a-importmap") == 1
    assert result.html.count('rel="modulepreload"') == 4
    assert 'href="https://esm.sh/react@19.0.0"' in result.html
    assert 'integrity="sha384-KVkvYdXusBE7M2O6SNeQf3c8g/IGbtcfLq7uO6kY/ZU8BTUXmvRQyhSlJKaNkKln"' in result.html

    repatched = patch_html(result.html, PatchOptions(**FIXED, react="esm"))
    assert repatched.html.count('rel="modulepreload"') == 4


def test_react_esm_user_importmap_override_skips_preload_for_overridden_react():
    html = '''<!doctype html><html><head>
<script type="importmap">{"imports":{"react":"/vendor/react.js"}}</script>
</head><body></body></html>'''
    result = patch_html(html, PatchOptions(**FIXED, react="esm"))
    assert '"react":"/vendor/react.js"' in result.html
    assert 'href="https://esm.sh/react@19.0.0"' not in result.html


def test_viewport_and_selectable_options_are_exact_and_idempotent():
    source = b'<!doctype html><html><head><meta name="viewport" content="old"><meta name="viewport" content="again"></head><body></body></html>'
    pad = patch_html(source, PatchOptions(**FIXED))
    pad_metas = [node for node in scan_html(pad.html).by_tag("meta") if node.attrs.get("name") == "viewport"]
    assert len(pad_metas) == 1
    assert pad_metas[0].attrs["content"] == "width=device-width, initial-scale=1"
    assert "maximum-scale" not in pad.html
    assert "viewport-fit=cover" not in pad.html
    assert _id_count(pad.html, "c2a-select") == 0

    immersive = patch_html(source, PatchOptions(**FIXED, safe="immersive", zoom="lock", selectable="all"))
    assert 'viewport-fit=cover' in immersive.html
    assert 'maximum-scale=1, user-scalable=no' in immersive.html
    assert _id_count(immersive.html, "c2a-select") == 1
    assert "body,body *{-webkit-user-select:text;user-select:text}" in immersive.html

    none = patch_html(source, PatchOptions(**FIXED, selectable="none", select_scope=(".result-card", "#output")))
    assert 'html,body{-webkit-user-select:none;user-select:none}' in none.html
    assert ':is(.result-card,#output){-webkit-user-select:text;user-select:text}' in none.html


def test_missing_head_is_synthesized_and_reported():
    result = patch_html("<!doctype html><html><body>내용</body></html>", PatchOptions(**FIXED))
    assert "<head>" in result.html
    assert any(item["code"] == "E0203" and item["severity"] == "info" for item in result.report["warnings"])


def test_utf8_korean_and_config_are_bom_free_compact_and_under_4kb():
    source = "\ufeff<!doctype html><html><head></head><body>습관 기록 앱</body></html>"
    result = patch_html(source, PatchOptions(**FIXED, name="습관 트래커"))
    assert not result.html_bytes.startswith(b"\xef\xbb\xbf")
    assert "습관 기록 앱" in result.html
    assert not result.config_bytes.startswith(b"\xef\xbb\xbf")
    assert len(result.config_bytes) <= 4096
    config = json.loads(result.config_bytes)
    assert config["name"] == "습관 트래커"
    assert config["schema"] == 2 and config["builtAt"] == FIXED["built_at"]
    assert config["keepScreenOn"] is False
    assert config["mediaAutoplay"] is False


def test_theme_color_precedence_and_css_color_normalization():
    source = '''<!doctype html><html><head><meta name="theme-color" content="rgb(16 32 48)">
<style>body { background: oklch(0.7 0.1 180); }</style></head><body style="background:#fff"></body></html>'''
    default = patch_html(source, PatchOptions(**FIXED))
    assert default.config["theme"] == {"color": "#102030", "scheme": "dark", "source": "meta[name=theme-color]"}
    override = patch_html(source, PatchOptions(**FIXED, bg="#fefefe"))
    assert override.config["theme"]["color"] == "#FEFEFE"
    assert override.config["theme"]["source"] == "cli"


def test_fixture_05_detached_blob_anchor_click_reaches_download_interceptor():
    node_executable = shutil.which("node")
    if node_executable is None:
        pytest.skip("Node.js is required to execute the injected download interceptor")

    fixture = (FIXTURES / "05-localstorage-csv.html").read_text(encoding="utf-8")
    assert "link.href = URL.createObjectURL(blob)" in fixture
    assert "link.download = 'tasks.csv'; link.click()" in fixture
    assert "appendChild(link)" not in fixture

    result = patch_fixture("05")
    prelude_node = next(
        item for item in scan_html(result.html).by_tag("script")
        if item.attrs.get("id") == "c2a-prelude"
    )
    script = result.html[prelude_node.content_start:prelude_node.content_end(len(result.html))]
    harness = r"""
const listeners = [];
class FakeAnchor {
  constructor() {
    this.href = 'blob:fixture-csv';
    this.isConnected = false;
    this.attrs = new Map([['download', 'tasks.csv']]);
  }
  hasAttribute(name) { return this.attrs.has(name); }
  getAttribute(name) { return this.attrs.get(name) ?? null; }
  click() {
    if (!this.isConnected) return;
    const event = { target: this, preventDefault() {} };
    listeners.forEach((listener) => listener(event));
  }
}
global.HTMLAnchorElement = FakeAnchor;
global.document = {
  documentElement: { classList: { add() {} } },
  addEventListener(type, listener) { if (type === 'click') listeners.push(listener); }
};
global.window = {};
eval(process.env.C2A_PRELUDE);
const calls = [];
window.__c2a.saveUrl = (url, name) => calls.push([url, name]);
new HTMLAnchorElement().click();
process.stdout.write(JSON.stringify(calls));
"""
    completed = subprocess.run(
        [node_executable, "-e", harness],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "C2A_PRELUDE": script},
    )
    assert json.loads(completed.stdout) == [["blob:fixture-csv", "tasks.csv"]]


def test_desktop_prelude_selects_desktop_and_excludes_android_bridge_and_virtual_dpad():
    result = patch_fixture("01", platform="desktop", virtual_dpad=True)
    assert "platform: 'desktop'" in result.html
    assert "window.C2A" not in result.html
    assert "saveChunk" not in result.html
    assert result.config["virtualDpad"] is False
    assert "user-select:none" not in result.html
    repatched = patch_html(result.html, PatchOptions(**FIXED, platform="desktop"))
    assert repatched.html_bytes == result.html_bytes


def test_patch_rejects_unknown_platform():
    with pytest.raises(ValueError, match="Unsupported patch platform"):
        patch_html("<html><head></head><body></body></html>", PatchOptions(platform="server"))
