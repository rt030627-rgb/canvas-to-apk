from __future__ import annotations

import base64

import pytest
from c2a import offline_bundle as bundler
from c2a.esm_graph import (
    find_import_edges,
    parse_import_map,
    resolve_specifier,
)


def response(
    body: bytes,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> bundler.ClientResponse:
    return bundler.ClientResponse(
        status,
        headers or {"Content-Type": "application/javascript; charset=utf-8"},
        body,
    )


def report(result):
    value = result.report["offline"]
    assert isinstance(value, dict)
    return value


def module_tag(url: str, *, integrity: str | None = None) -> str:
    integrity_attr = f' integrity="{integrity}" crossorigin="anonymous"' if integrity else ""
    return f'<script type="module" src="{url}"{integrity_attr}></script>'


def test_js_lexer_collects_static_export_and_literal_dynamic_edges_only() -> None:
    source = '''
    // import "./comment.js";
    const text = "import('./string.js')";
    const template = `ignore import("./template-text.js") ${import("./dynamic.js")}`;
    import value from "./static.js";
    export { value as other } from './reexport.js';
    '''

    edges = find_import_edges(source)

    assert [(edge.kind, edge.specifier) for edge in edges] == [
        ("dynamic-import-literal", "./dynamic.js"),
        ("static-import", "./static.js"),
        ("static-export", "./reexport.js"),
    ]


@pytest.mark.parametrize(
    "expression",
    [
        'import.meta.resolve("./feature.js")',
        "const resolve = import.meta.resolve;",
        'import.meta["resolve"]("./feature.js")',
    ],
)
def test_import_meta_resolve_access_fails_closed(expression: str) -> None:
    result = bundler.bundle_html(
        f'<script type="module">{expression}</script>',
        font_failure_policy="warn-fallback",
    )

    assert not result.successful
    assert result.assets == {}
    assert "import.meta.resolve" in report(result)["unresolved"][0]["reason"]
    assert report(result)["warnings"] == []


def test_import_meta_url_remains_metadata_without_becoming_an_import_edge() -> None:
    assert find_import_edges("const sourceUrl = import.meta.url;") == []


def test_importmap_prefix_query_scope_and_longest_prefix_resolution() -> None:
    mapping = parse_import_map(
        '''{
          "imports": {
            "pkg/": "https://esm.sh/pkg@1.0.0/?bundle&target=es2022",
            "pkg/addons/": "https://esm.sh/pkg@1.0.0/addons/"
          },
          "scopes": {
            "https://esm.sh/app@1.0.0/": {
              "pkg/": "https://esm.sh/pkg@2.0.0/",
              "pkg/addons/": "https://esm.sh/pkg@2.1.0/addons/"
            }
          }
        }''',
        "https://example.test/index.html",
    )

    assert resolve_specifier(
        "pkg/core.js", "https://example.test/index.html", mapping
    ) == "https://esm.sh/pkg@1.0.0/core.js?bundle&target=es2022"
    assert resolve_specifier(
        "pkg/addons/controls.js", "https://example.test/index.html", mapping
    ) == "https://esm.sh/pkg@1.0.0/addons/controls.js"
    assert resolve_specifier(
        "pkg/addons/controls.js", "https://esm.sh/app@1.0.0/main.mjs", mapping
    ) == "https://esm.sh/pkg@2.1.0/addons/controls.js"


def test_relative_import_uses_final_redirect_url_and_keeps_query() -> None:
    requested = "https://esm.sh/pkg@1.0.0/entry.mjs?dev"
    final = "https://esm.sh/pkg@1.0.0/es2022/entry.mjs?target=es2022&dev"
    dependency = "https://esm.sh/pkg@1.0.0/es2022/dep.mjs?bundle"
    client = bundler.MockResponseClient(
        {
            requested: response(b"", status=302, headers={"Location": final}),
            final: response(b'import "./dep.mjs?bundle"; export const ready = true;'),
            dependency: response(b"export const dep = true;"),
        }
    )

    result = bundler.bundle_html(module_tag(requested), client=client)

    assert result.successful
    assert [url for url, _ in client.requests] == [requested, final, dependency]
    modules = report(result)["modules"]
    assert modules[0]["url"] == requested
    assert modules[0]["final_url"] == final
    entry_asset = next(data.decode() for path, data in result.assets.items() if "entry" in path)
    assert dependency.rsplit("/", 1)[-1] not in entry_asset
    assert "./" in entry_asset
    assert any(record.get("final_url") == final for record in report(result)["downloads"])


def test_query_variants_remain_distinct_in_cache_and_local_assets() -> None:
    first = "https://esm.sh/pkg@1.0.0?target=es2022"
    second = "https://esm.sh/pkg@1.0.0?dev"
    html = (
        '<script type="importmap">'
        '{"imports":{"pkg":"' + first + '","pkg?dev":"' + second + '"}}'
        "</script>"
        '<script type="module">import "pkg"; import "pkg?dev";</script>'
    )
    client = bundler.MockResponseClient(
        {
            first: response(b"export const mode = 'target';"),
            second: response(b"export const mode = 'dev';"),
        }
    )

    result = bundler.bundle_html(html, client=client)

    assert result.successful
    assert [url for url, _ in client.requests] == [first, second]
    assert first in {module["url"] for module in report(result)["modules"]}
    assert second in {module["url"] for module in report(result)["modules"]}
    assert len({module["local_path"] for module in report(result)["modules"]}) == 2
    assert "esm.sh" not in result.html


def test_react_query_variants_fail_when_they_would_create_two_instances() -> None:
    first = "https://esm.sh/react@19.0.0?target=es2022"
    second = "https://esm.sh/react@19.0.0?dev"
    html = (
        '<script type="importmap">'
        '{"imports":{"react":"' + first + '","react?dev":"' + second + '"}}'
        "</script>"
        '<script type="module">import "react"; import "react?dev";</script>'
    )
    client = bundler.MockResponseClient(
        {
            first: response(b"export const React = {};"),
            second: response(b"export const React = {};"),
        }
    )

    result = bundler.bundle_html(html, client=client)

    assert not result.successful
    assert result.assets == {}
    assert "duplicate React module instances" in report(result)["unresolved"][0]["reason"]
    assert [url for url, _ in client.requests] == [first, second]


@pytest.mark.parametrize(
    "starred",
    [
        "https://esm.sh/*react?target=es2022",
        "https://esm.sh/*react@18.3.1/esnext/react.mjs?external=react",
        "https://esm.sh/*react@18.3.1/es2019/react.development.mjs?target=es2019",
    ],
)
def test_starred_react_external_segments_fail_duplicate_instance_check(starred: str) -> None:
    first = "https://esm.sh/react@18.3.1/es2022/react.mjs?target=es2022"
    html = (
        '<script type="importmap">'
        '{"imports":{"react":"' + first + '","react-star":"' + starred + '"}}'
        "</script>"
        '<script type="module">import "react"; import "react-star";</script>'
    )
    client = bundler.MockResponseClient(
        {
            first: response(b"export const React = {};"),
            starred: response(b"export const React = {};"),
        }
    )

    result = bundler.bundle_html(html, client=client)

    assert not result.successful
    assert result.assets == {}
    assert "duplicate React module instances" in report(result)["unresolved"][0]["reason"]
    assert [url for url, _ in client.requests] == [first, starred]


def test_prefix_imports_bundle_react_and_three_subpaths_under_scopes() -> None:
    app = "https://esm.sh/app@1.0.0/main.mjs"
    react_runtime = "https://esm.sh/react@19.0.0/jsx-runtime"
    three_addon = "https://esm.sh/three@0.181.0/addons/controls/OrbitControls.js"
    html = (
        '<script type="importmap">'
        '{"imports":{"react/":"https://esm.sh/react@19.0.0/",'
        '"three/addons/":"https://esm.sh/three@0.180.0/addons/"},'
        '"scopes":{"https://esm.sh/app@1.0.0/":{"three/":"https://esm.sh/three@0.181.0/"}}}'
        "</script>"
        + f'<link rel="modulepreload" href="{app}">'
        + module_tag(app)
    )
    client = bundler.MockResponseClient(
        {
            app: response(b'import "react/jsx-runtime"; import "three/addons/controls/OrbitControls.js";'),
            react_runtime: response(b"export const jsx = () => null;"),
            three_addon: response(b"export const OrbitControls = {};"),
        }
    )

    result = bundler.bundle_html(html, client=client)

    assert result.successful
    assert [url for url, _ in client.requests] == [app, react_runtime, three_addon]
    rewritten_modules = [data.decode() for path, data in result.assets.items() if path.endswith(".mjs")]
    assert all("esm.sh" not in source for source in rewritten_modules)
    assert "c2a-offline-assets/" in result.html


def test_local_module_graph_rewrites_relative_and_literal_dynamic_imports() -> None:
    html = (
        '<script type="module">'
        'import { value } from "./src/main.js";'
        'import("./src/lazy.js").then(() => value);'
        "</script>"
    )
    files = {
        "index.html": html.encode(),
        "src/main.js": b'import { helper } from "../lib/helper.js"; export const value = helper;',
        "src/lazy.js": b"export const loaded = true;",
        "lib/helper.js": b"export const helper = 7;",
    }

    result = bundler.bundle_html(
        html,
        local_files=files,
        entry_path="index.html",
    )

    assert result.successful
    assert "./c2a-offline-assets/" in result.html
    module_sources = [data.decode() for path, data in result.assets.items() if path.endswith(".mjs")]
    assert len(module_sources) == 3
    assert all("../lib/helper.js" not in source for source in module_sources)
    assert report(result)["module_requests"] == 0


def test_nested_project_entry_references_module_assets_from_its_package_directory() -> None:
    html = '<script type="module" src="./src/main.js"></script>'
    result = bundler.bundle_html(
        html,
        local_files={
            "pages/index.html": html.encode(),
            "pages/src/main.js": b'import "../lib/helper.js"; export const ready = true;',
            "pages/lib/helper.js": b"export const helper = true;",
        },
        entry_path="pages/index.html",
    )

    assert result.successful
    assert 'src="./c2a-offline-assets/' in result.html
    assert 'src="../c2a-offline-assets/' not in result.html
    assert all(path.startswith("c2a-offline-assets/") for path in result.assets)
    module_sources = [data.decode() for data in result.assets.values()]
    assert len(module_sources) == 2
    assert all("../lib/helper.js" not in source for source in module_sources)


def test_esm_cycles_are_preserved_and_reported_as_scc() -> None:
    a = "https://cdn.jsdelivr.net/npm/demo@1.0.0/a.mjs"
    b = "https://cdn.jsdelivr.net/npm/demo@1.0.0/b.mjs"
    client = bundler.MockResponseClient(
        {
            a: response(b'import { b } from "./b.mjs"; export const a = b;'),
            b: response(b'import { a } from "./a.mjs"; export const b = a;'),
        }
    )

    result = bundler.bundle_html(module_tag(a), client=client)

    assert result.successful
    assert [url for url, _ in client.requests] == [a, b]
    cycles = report(result)["module_cycles"]
    assert len(cycles) == 1
    assert set(cycles[0]) == {a, b}
    assert len(result.assets) == 2


@pytest.mark.parametrize(
    "source, expected",
    [
        ("import('./' + name + '.js')", "computed or non-literal dynamic import"),
        ("import(name)", "computed or non-literal dynamic import"),
        ("new URL('./module.wasm', import.meta.url)", "WASM asset references"),
        ("new URL('./asset.js', import.meta.url)", "new URL asset/reference construction"),
        ("new URL('./asset.js', location.href)", "new URL asset/reference construction"),
        ("new URL('https://cdn.jsdelivr.net/module.js')", "new URL asset/reference construction"),
        ("new URL(assetPath)", "new URL asset/reference construction"),
        ("new Worker(new URL('./worker.js', import.meta.url))", "Worker assets are not bundled"),
        ("new SharedWorker('./worker.js')", "Worker assets are not bundled"),
        ("new window.Worker('./worker.js')", "Worker assets are not bundled"),
        ("new globalThis.SharedWorker('./worker.js')", "Worker assets are not bundled"),
        ("new (window.Worker)('./worker.js')", "Worker assets are not bundled"),
        ("new window['Worker']('./worker.js')", "Worker assets are not bundled"),
        ("const WorkerCtor = globalThis.Worker;", "Worker assets are not bundled"),
        ("const WorkerCtor = Worker;", "Worker assets are not bundled"),
    ],
)
def test_untracked_module_expressions_fail_closed(source: str, expected: str) -> None:
    result = bundler.bundle_html(
        f'<script type="module">{source}</script>',
        font_failure_policy="warn-fallback",
    )

    assert not result.successful
    assert result.assets == {}
    assert expected in report(result)["unresolved"][0]["reason"]


def test_unmapped_bare_specifier_and_forbidden_host_fail_without_fallback() -> None:
    unknown = bundler.bundle_html(
        '<script type="module">import "unmapped-package";</script>',
        font_failure_policy="warn-fallback",
        client=bundler.MockResponseClient({}),
    )
    assert not unknown.successful
    assert "unmapped bare module specifier" in report(unknown)["unresolved"][0]["reason"]
    assert report(unknown)["warnings"] == []

    html = (
        '<script type="importmap">'
        '{"imports":{"pkg":"https://evil.example/pkg.mjs"}}'
        "</script>"
        '<script type="module">import "pkg";</script>'
    )
    forbidden_client = bundler.MockResponseClient({})
    forbidden = bundler.bundle_html(
        html,
        font_failure_policy="warn-fallback",
        client=forbidden_client,
    )
    assert not forbidden.successful
    assert forbidden_client.requests == []
    assert "host is not allowlisted" in report(forbidden)["unresolved"][0]["reason"]
    assert report(forbidden)["warnings"] == []


def test_module_sri_mismatch_fails_closed() -> None:
    url = "https://cdn.jsdelivr.net/npm/demo@1.0.0/main.mjs"
    body = b"export const ready = true;"
    wrong = "sha384-" + base64.b64encode(b"x" * 48).decode()
    result = bundler.bundle_html(
        module_tag(url, integrity=wrong),
        client=bundler.MockResponseClient({url: response(body)}),
    )

    assert not result.successful
    assert result.assets == {}
    assert "SRI mismatch" in report(result)["unresolved"][0]["reason"]
    assert report(result)["warnings"] == []


def test_module_depth_request_and_byte_budgets_stop_graph() -> None:
    root = "https://esm.sh/demo@1.0.0/root.mjs"
    child = "https://esm.sh/demo@1.0.0/child.mjs"
    grandchild = "https://esm.sh/demo@1.0.0/grandchild.mjs"
    responses = {
        root: response(b'import "./child.mjs";'),
        child: response(b'import "./grandchild.mjs";'),
        grandchild: response(b"export const deep = true;"),
    }
    depth = bundler.bundle_html(
        module_tag(root),
        client=bundler.MockResponseClient(responses),
        limits=bundler.Limits(max_module_depth=1),
    )
    assert not depth.successful
    assert "depth limit exceeded" in report(depth)["limit_exceeded"]
    assert report(depth)["module_requests"] == 2

    request_client = bundler.MockResponseClient(responses)
    request_limit = bundler.bundle_html(
        module_tag(root),
        client=request_client,
        limits=bundler.Limits(max_module_requests=1),
    )
    assert not request_limit.successful
    assert len(request_client.requests) == 1
    assert "module request limit" in report(request_limit)["limit_exceeded"]

    byte_client = bundler.MockResponseClient({root: response(b"export const tooLarge = true;")})
    byte_limit = bundler.bundle_html(
        module_tag(root),
        client=byte_client,
        limits=bundler.Limits(max_module_resource_bytes=4),
    )
    assert not byte_limit.successful
    assert "module single-resource byte limit" in report(byte_limit)["limit_exceeded"]
    assert byte_limit.assets == {}


def test_google_fonts_css_and_local_project_css_import_scopes_are_explicit() -> None:
    parent = "https://cdn.jsdelivr.net/npm/demo@1.0.0/css/main.css"
    imported = "https://cdn.jsdelivr.net/npm/demo@1.0.0/css/theme.css"
    client = bundler.MockResponseClient(
        {
            parent: response(b'@import url("./theme.css") screen; .app{color:red}', headers={"Content-Type": "text/css"}),
            imported: response(b".theme{color:blue}", headers={"Content-Type": "text/css"}),
        }
    )
    result = bundler.bundle_html(
        '<link rel="stylesheet" href="' + parent + '">',
        client=client,
    )
    assert result.successful
    assert [url for url, _ in client.requests] == [parent, imported]
    rewritten_css = next(data.decode() for data in result.assets.values() if b".app" in data)
    assert "@import url(\"" in rewritten_css
    assert 'url("./theme.css")' not in rewritten_css
    assert "-theme.css" in rewritten_css
    assert "c2a-offline-assets/" not in rewritten_css

    html = '<style>@import url("./styles/theme.css");</style>'
    local = bundler.bundle_html(
        html,
        local_files={"index.html": html.encode(), "styles/theme.css": b".theme{color:blue}"},
        entry_path="index.html",
    )
    assert local.successful
    assert "./styles/theme.css" in local.html
    assert local.assets == {}
