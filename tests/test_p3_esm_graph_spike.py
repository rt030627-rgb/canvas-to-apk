from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.spikes.esm_graph.graph_spike import (
    SpikeError,
    assert_singleton,
    audit_lexed_edges,
    extract_module_scripts,
    module_identity_key,
    parse_import_map,
    resolve_relative_specifier,
    resolve_specifier,
    strongly_connected_components,
)

ROOT = Path(__file__).resolve().parents[1]


def test_html_discovers_inline_importmap_before_module_script() -> None:
    records = extract_module_scripts(
        """
        <script type="importmap">{"imports":{"react":"https://cdn.example/react.js"}}</script>
        <script type="module" src="/app.mjs"></script>
        """
    )
    assert [record.script_type for record in records] == ["importmap", "module"]
    assert records[0].src is None
    assert '"react"' in records[0].text
    assert records[1].src == "/app.mjs"


def test_external_late_or_multiple_importmaps_fail_closed() -> None:
    with pytest.raises(SpikeError, match="external import maps"):
        extract_module_scripts('<script type="importmap" src="/map.json"></script>')
    with pytest.raises(SpikeError, match="after the first module"):
        extract_module_scripts(
            '<script type="module">import "x"</script>'
            '<script type="importmap">{"imports":{}}</script>'
        )
    with pytest.raises(SpikeError, match="multiple import maps"):
        extract_module_scripts(
            '<script type="importmap">{"imports":{}}</script>'
            '<script type="importmap">{"imports":{}}</script>'
        )


def test_importmap_longest_prefix_and_scope_override() -> None:
    import_map = parse_import_map(
        json.dumps(
            {
                "imports": {
                    "react": "https://cdn.example/react@18/index.js",
                    "react-dom/": "https://cdn.example/react-dom@18/",
                    "react-dom/client": "https://cdn.example/react-dom@18/client.mjs",
                },
                "scopes": {
                    "https://app.example/features/": {
                        "react": "https://cdn.example/react@17/index.js"
                    }
                },
            }
        ),
        "https://app.example/index.html",
    )
    assert (
        resolve_specifier("react-dom/client", "https://app.example/main.mjs", import_map)
        == "https://cdn.example/react-dom@18/client.mjs"
    )
    assert (
        resolve_specifier("react-dom/server", "https://app.example/main.mjs", import_map)
        == "https://cdn.example/react-dom@18/server"
    )
    assert (
        resolve_specifier(
            "react", "https://app.example/features/widget.mjs", import_map
        )
        == "https://cdn.example/react@17/index.js"
    )
    assert (
        resolve_specifier("react", "https://app.example/main.mjs", import_map)
        == "https://cdn.example/react@18/index.js"
    )


def test_importmap_rejects_duplicates_bad_prefix_and_escape() -> None:
    with pytest.raises(SpikeError, match="duplicate JSON key"):
        parse_import_map('{"imports":{"react":"https://a/react.js","react":"https://b/react.js"}}', "https://app.example/")
    with pytest.raises(SpikeError, match="both end in"):
        parse_import_map(
            '{"imports":{"pkg/":"https://cdn.example/pkg"}}',
            "https://app.example/",
        )
    import_map = parse_import_map(
        '{"imports":{"pkg/":"https://cdn.example/pkg/"}}',
        "https://app.example/",
    )
    with pytest.raises(SpikeError, match="escape"):
        resolve_specifier("pkg/%2e%2e/secret.js", "https://app.example/main.mjs", import_map)
    with pytest.raises(SpikeError, match="unmapped bare"):
        resolve_specifier("unmapped-package", "https://app.example/main.mjs", import_map)


def test_redirected_relative_import_uses_final_response_url() -> None:
    response_url = "https://esm.sh/lodash-es@4.18.1/map.js?raw"
    assert (
        resolve_relative_specifier("./_arrayMap.js", response_url)
        == "https://esm.sh/lodash-es@4.18.1/_arrayMap.js"
    )
    assert (
        resolve_relative_specifier("../shared.js", "https://cdn.example/v2/sub/entry.js")
        == "https://cdn.example/v2/shared.js"
    )


def test_module_identity_is_url_and_module_type_not_package_name() -> None:
    assert module_identity_key("https://cdn.example/react.js") == (
        "https://cdn.example/react.js",
        "javascript",
    )
    assert module_identity_key("https://cdn.example/react.js?dev") != module_identity_key(
        "https://cdn.example/react.js?prod"
    )
    assert module_identity_key("file:///app/data.json", "json") != module_identity_key(
        "file:///app/data.json", "javascript"
    )
    assert_singleton(
        "react",
        ["https://cdn.example/react@18/index.js"] * 2,
    )
    with pytest.raises(SpikeError, match="multiple module URLs"):
        assert_singleton(
            "react",
            ["https://cdn.example/react@18/index.js", "https://cdn.example/react@17/index.js"],
        )


def test_scc_reports_cycle_without_flattening_it() -> None:
    components = strongly_connected_components(
        {"a.mjs": ["b.mjs"], "b.mjs": ["a.mjs"], "entry.mjs": ["a.mjs"]}
    )
    assert ["a.mjs", "b.mjs"] in components
    assert ["entry.mjs"] in components


def test_unresolved_runtime_imports_and_assets_fail_closed() -> None:
    audit_lexed_edges(
        [
            {"kind": "static-import", "specifier": "react", "source": "app.mjs"},
            {
                "kind": "dynamic-import-literal",
                "specifier": "./panel.mjs",
                "source": "app.mjs",
            },
            {
                "kind": "asset-url-literal",
                "specifier": "./model.wasm",
                "source": "app.mjs",
            },
        ]
    )
    with pytest.raises(SpikeError, match="dynamic-import-expression"):
        audit_lexed_edges(
            [{"kind": "dynamic-import-expression", "source": "app.mjs:4:1"}]
        )
    with pytest.raises(SpikeError, match="asset-url-expression"):
        audit_lexed_edges(
            [{"kind": "asset-url-expression", "source": "app.mjs:8:5"}]
        )


def test_node_runtime_probe_redirect_cycle_and_url_identity() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the isolated runtime probe")
    script = ROOT / "tools" / "spikes" / "esm_graph" / "runtime_probe.mjs"
    result = subprocess.run(
        [node, str(script)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    report = json.loads(result.stdout)
    redirect = report["redirect_relative_import"]
    assert redirect["final_response_url"].endswith("/cdn/v2/entry.mjs")
    assert redirect["resolved_against_final_response"].endswith("/cdn/v2/dep.mjs")
    assert redirect["final_base_status"] == 200
    assert redirect["initial_base_status"] == 404
    assert report["module_cycles"]["live_binding_from_a_to_b"] == "B"
    assert report["module_cycles"]["live_binding_from_b_to_a"] == "A"
    assert report["module_url_identity"]["same_dependency_url_is_shared"] is True
    assert report["module_url_identity"]["same_file_with_distinct_query_is_distinct"] is True
