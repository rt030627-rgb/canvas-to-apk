from __future__ import annotations

import base64
import importlib
from pathlib import Path

import pytest
from c2a import offline_bundle as bundler

offline_fetch = importlib.import_module("c2a.offline_fetch")
offline_fonts = importlib.import_module("c2a.offline_fonts")
offline_policy = importlib.import_module("c2a.offline_policy")
offline_report_module = importlib.import_module("c2a.offline_report")
offline_resources = importlib.import_module("c2a.offline_resources")
offline_rewrite = importlib.import_module("c2a.offline_rewrite")
offline_types = importlib.import_module("c2a.offline_types")
policy = offline_policy


def response(body: bytes, *, status: int = 200, headers: dict[str, str] | None = None):
    return bundler.ClientResponse(status, headers or {"Content-Type": "application/octet-stream"}, body)


def html_for(
    url: str, *, integrity: str | None = None, crossorigin: str | None = None
) -> str:
    integrity_attr = f' integrity="{integrity}"' if integrity is not None else ""
    crossorigin_attr = f' crossorigin="{crossorigin}"' if crossorigin is not None else ""
    return f'<script src="{url}"{integrity_attr}{crossorigin_attr}></script>'


def offline_report(result):
    report = result.report["offline"]
    assert isinstance(report, dict)
    return report


def test_offline_bundle_reexports_security_policy_objects() -> None:
    assert bundler.ALLOWED_HOSTS is policy.ALLOWED_HOSTS
    assert bundler.MODULE_HOSTS is policy.MODULE_HOSTS
    assert bundler.NetworkPolicyError is policy.NetworkPolicyError
    assert bundler.SecurityPolicyError is policy.SecurityPolicyError
    assert bundler._header is policy._header
    assert bundler._public_ip is policy._public_ip
    assert bundler.validate_url is policy.validate_url
    assert bundler.resolve_public_ips is policy.resolve_public_ips
    assert bundler.hashlib.sha256(b"c2a").digest()


def test_offline_bundle_keeps_legacy_facade_aliases_after_responsibility_splits() -> None:
    assert bundler.Limits is offline_types.Limits
    assert bundler.ClientResponse is offline_types.ClientResponse
    assert bundler.RequestClient is offline_types.RequestClient
    assert bundler.ResourceLimitError is offline_types.ResourceLimitError
    assert bundler.FontBudgetExceeded is offline_types.FontBudgetExceeded
    assert bundler.BundleResult is offline_report_module.BundleResult
    assert bundler.BundleFailure is offline_report_module.BundleFailure
    assert bundler.disabled_report is offline_report_module.disabled_report
    assert bundler.require_complete is offline_report_module.require_complete
    assert bundler.write_result is offline_report_module.write_result
    assert bundler.PinnedHTTPSClient is offline_fetch.PinnedHTTPSClient
    assert bundler._Resource is offline_resources._Resource
    assert bundler._HTMLRewriter is offline_rewrite._HTMLRewriter
    assert bundler._is_google_fonts_hint_url is offline_fonts.is_google_fonts_hint_url


def test_require_complete_summarizes_failures_and_preserves_offline_report() -> None:
    unresolved = [
        {"url": f"https://cdn.example/resource-{index}.js", "reason": f"failure {index}"}
        for index in range(1, 7)
    ]
    offline = {
        "enabled": True,
        "unresolved": unresolved,
        "warnings": [{"code": "OFFLINE_TEST", "detail": "kept"}],
        "limit_exceeded": "max_total_bytes exceeded: 20 MiB",
    }
    result = bundler.BundleResult("", {}, {"offline": offline})

    with pytest.raises(bundler.C2AError) as caught:
        bundler.require_complete(result)

    error = caught.value
    assert error.code == "E0201"
    assert all(f"resource-{index}.js" in error.msg for index in range(1, 6))
    assert all(f"failure {index}" in error.msg for index in range(1, 6))
    assert "resource-6.js" not in error.msg
    assert "max_total_bytes exceeded: 20 MiB" in error.msg
    assert error.hint
    assert error.offline_report is offline
    assert error.offline_report["unresolved"] == unresolved
    assert error.offline_report["warnings"] == offline["warnings"]


def test_allowlist_is_exact_https_and_rejects_lookalikes_and_nondefault_ports() -> None:
    expected = {
        "cdnjs.cloudflare.com",
        "cdn.jsdelivr.net",
        "esm.sh",
        "unpkg.com",
        "ajax.googleapis.com",
        "cdn.tailwindcss.com",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
    }
    assert bundler.ALLOWED_HOSTS == expected
    for host in expected - {"fonts.googleapis.com", "fonts.gstatic.com"}:
        assert bundler.validate_url(f"https://{host}/file.js")[0] == host
    assert bundler.validate_url("https://fonts.googleapis.com/css2?family=Inter")[0] == "fonts.googleapis.com"
    assert bundler.validate_url("https://fonts.gstatic.com/s/font.woff2")[0] == "fonts.gstatic.com"
    for url in (
        "http://cdnjs.cloudflare.com/file.js",
        "https://cdnjs.cloudflare.com.evil.example/file.js",
        "https://evilcdnjs.cloudflare.com/file.js",
        "https://cdnjs.cloudflare.com./file.js",
        "https://user@cdnjs.cloudflare.com/file.js",
        "https://cdnjs.cloudflare.com:8443/file.js",
        "https://cdnjs.cloudflare.com:0/file.js",
        "https://127.0.0.1/file.js",
        "https://[::1]/file.js",
        "https://fonts.googleapis.com/other?family=Inter",
        "https://fonts.gstatic.com/s/font.ttf",
    ):
        with pytest.raises(bundler.NetworkPolicyError):
            bundler.validate_url(url)


def test_default_limits_and_fixed_chrome_user_agent_match_spec() -> None:
    assert bundler.Limits() == bundler.Limits(
        max_resource_bytes=5 * 1024 * 1024,
        max_total_bytes=20 * 1024 * 1024,
        max_requests=150,
        max_seconds=60.0,
        max_redirects=10,
        max_html_bytes=5 * 1024 * 1024,
        max_font_resource_bytes=10 * 1024 * 1024,
        max_font_total_bytes=100 * 1024 * 1024,
        max_font_requests=512,
        max_module_depth=64,
        max_module_requests=150,
        max_module_resource_bytes=5 * 1024 * 1024,
        max_module_total_bytes=20 * 1024 * 1024,
    )
    assert "Chrome/131.0.0.0" in bundler.CHROME_USER_AGENT
    result = bundler.bundle_html("<p>no external references</p>")
    assert result.successful
    assert offline_report(result)["user_agent"] == bundler.CHROME_USER_AGENT


def test_esm_detector_ignores_literals_and_comments_but_rejects_module_syntax() -> None:
    classic_script = b'''function probe(){return name === "import";} // export default\n'''
    assert not bundler._looks_like_esm(classic_script)
    assert bundler._looks_like_esm(b"import('/module.js');")
    assert bundler._looks_like_esm(b"const x = 1; export default x;")


def test_tailwind_query_is_preserved_and_user_agent_is_fixed() -> None:
    url = "https://cdn.tailwindcss.com?plugins=forms,typography"
    client = bundler.MockResponseClient({url: response(b"window.tailwindProbe=true;")})
    result = bundler.bundle_html(html_for(url), client=client)
    assert result.successful
    assert client.requests[0][0] == url
    assert client.requests[0][1]["User-Agent"] == bundler.CHROME_USER_AGENT
    assert "assets/" in result.html
    assert "tailwindcss.com" not in result.html
    assert offline_report(result)["tailwind_play_cdn_dev_only"] is True
    record = offline_report(result)["downloads"][0]
    assert record["url"] == url
    assert record["content_sha256"] == bundler.hashlib.sha256(b"window.tailwindProbe=true;").hexdigest()


def test_stylesheet_relative_css_url_query_and_local_rewrite() -> None:
    stylesheet = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/main.css?theme=dark"
    image = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/images/bg.svg?color=blue"
    css = b".hero{background-image:url(./images/bg.svg?color=blue)}"
    client = bundler.MockResponseClient(
        {
            stylesheet: response(css, headers={"Content-Type": "text/css"}),
            image: response(b"<svg></svg>", headers={"Content-Type": "image/svg+xml"}),
        }
    )
    html = f'<link rel="stylesheet" href="{stylesheet}">'
    result = bundler.bundle_html(html, client=client)
    assert result.successful
    assert [request[0] for request in client.requests] == [stylesheet, image]
    rewritten_css = next(data.decode() for path, data in result.assets.items() if path.endswith("main.css"))
    assert "url(\"" in rewritten_css
    assert "c2a-offline-assets/" not in rewritten_css
    assert "url(\"./" not in rewritten_css
    assert "color=blue" not in rewritten_css
    assert len(result.assets) == 2


def test_css_two_level_walk_and_third_stylesheet_is_unresolved() -> None:
    first = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/base.css"
    second = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/theme.css"
    third = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/deep.css"
    first_body = f".a{{background:url({second})}}".encode()
    second_body = f".b{{background:url({third})}}".encode()
    client = bundler.MockResponseClient(
        {
            first: response(first_body, headers={"Content-Type": "text/css"}),
            second: response(second_body, headers={"Content-Type": "text/css"}),
        }
    )
    result = bundler.bundle_html(f'<link rel="stylesheet" href="{first}">', client=client)
    assert not result.successful
    assert [request[0] for request in client.requests] == [first, second]
    unresolved = offline_report(result)["unresolved"]
    assert any(item["url"] == third and "two-level" in item["reason"] for item in unresolved)

    # A nested CSS URL (not @import) is allowed at level two, but not at level three.
    one = "https://cdnjs.cloudflare.com/ajax/libs/demo/2/one.css"
    two = "https://cdnjs.cloudflare.com/ajax/libs/demo/2/two.css"
    three = "https://cdnjs.cloudflare.com/ajax/libs/demo/2/three.css"
    nested_client = bundler.MockResponseClient(
        {
            one: response(f".x{{background:url({two})}}".encode(), headers={"Content-Type": "text/css"}),
            two: response(f".y{{background:url({three})}}".encode(), headers={"Content-Type": "text/css"}),
        }
    )
    nested_result = bundler.bundle_html(
        f'<link rel="stylesheet" href="{one}">', client=nested_client
    )
    assert not nested_result.successful
    assert [request[0] for request in nested_client.requests] == [one, two]


def test_sri_sha384_passes_before_local_rewrite_and_is_reported() -> None:
    url = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/library.min.js"
    body = b"window.libraryReady=true;"
    digest = base64.b64encode(bundler.hashlib.sha384(body).digest()).decode()
    integrity = f"sha384-{digest}"
    client = bundler.MockResponseClient({url: response(body)})
    result = bundler.bundle_html(
        html_for(url, integrity=integrity, crossorigin="anonymous"), client=client
    )
    assert result.successful
    assert "integrity=" not in result.html
    assert "crossorigin=" not in result.html
    assert "assets/" in result.html
    record = offline_report(result)["downloads"][0]
    assert record["url"] == url
    assert record["content_sha256"] == bundler.hashlib.sha256(body).hexdigest()
    assert record["removed_sri"] == [integrity]
    assert record["removed_attributes"] == ["crossorigin"]
    assert record["sri_verified"] is True


def test_crossorigin_is_preserved_when_resource_has_no_sri() -> None:
    script_url = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/library.js"
    style_url = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/library.css"
    cases = (
        (script_url, html_for(script_url, crossorigin="anonymous"), b"window.ok=true;"),
        (style_url, f'<link rel="stylesheet" href="{style_url}" crossorigin="anonymous">', b".ok{color:green}"),
    )
    for url, html, body in cases:
        client = bundler.MockResponseClient({url: response(body)})
        result = bundler.bundle_html(html, client=client)
        assert result.successful
        assert 'crossorigin="anonymous"' in result.html
        assert offline_report(result)["removed_attributes"] == []
        assert offline_report(result)["removed_sri"] == []


def test_sri_mismatch_or_unsupported_algorithm_fails_closed_without_rewrite() -> None:
    url = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/library.js"
    body = b"window.libraryReady=true;"
    for integrity, reason in (
        ("sha384-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "SRI mismatch"),
        ("md5-eA==", "no supported sha256/sha384/sha512"),
    ):
        client = bundler.MockResponseClient({url: response(body)})
        original = html_for(url, integrity=integrity)
        result = bundler.bundle_html(original, client=client)
        assert not result.successful
        assert result.html == original
        unresolved = offline_report(result)["unresolved"]
        assert any(item["url"] == url and reason in item["reason"] for item in unresolved)
        record = offline_report(result)["downloads"][0]
        assert record["removed_sri"] == []
        assert "sri_verified" not in record


def test_each_redirect_hop_is_revalidated_and_private_or_http_target_is_not_requested() -> None:
    origin = "https://cdnjs.cloudflare.com/start.js"
    allowed_redirect = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/a.js"
    client = bundler.MockResponseClient(
        {
            origin: response(b"", status=302, headers={"Location": allowed_redirect}),
            allowed_redirect: response(b"window.ok=true;"),
        }
    )
    result = bundler.bundle_html(html_for(origin), client=client)
    assert result.successful
    assert [url for url, _ in client.requests] == [origin, allowed_redirect]

    for location in (
        "http://cdn.jsdelivr.net/npm/demo.js",
        "https://127.0.0.1/private.js",
        "https://169.254.169.254/latest/meta-data/",
        "https://cdn.jsdelivr.net.evil.example/asset.js",
    ):
        isolated_client = bundler.MockResponseClient(
            {origin: response(b"", status=302, headers={"Location": location})}
        )
        failed = bundler.bundle_html(html_for(origin), client=isolated_client)
        assert not failed.successful
        assert [url for url, _ in isolated_client.requests] == [origin]
        assert offline_report(failed)["unresolved"]


def test_dns_private_answer_and_dns_rebinding_peer_are_blocked() -> None:
    opened: list[object] = []

    def no_socket(address, *, timeout):
        opened.append(address)
        raise AssertionError("a private DNS result must be rejected before connect")

    private_dns = bundler.PinnedHTTPSClient(
        resolver=lambda _host, _port: ["10.0.0.8"], socket_factory=no_socket
    )
    with pytest.raises(bundler.NetworkPolicyError, match="non-public"):
        private_dns.request_once(
            "https://cdnjs.cloudflare.com/x.js",
            headers={},
            timeout=1,
            max_bytes=100,
            check_deadline=lambda: None,
        )
    assert opened == []

    class FakeSocket:
        def getpeername(self):
            return ("169.254.169.254", 443)

        def close(self):
            pass

    peer_rebind = bundler.PinnedHTTPSClient(
        resolver=lambda _host, _port: ["8.8.8.8"],
        socket_factory=lambda _address, *, timeout: FakeSocket(),
    )
    with pytest.raises(bundler.NetworkPolicyError, match="non-public"):
        peer_rebind.request_once(
            "https://cdnjs.cloudflare.com/x.js",
            headers={},
            timeout=1,
            max_bytes=100,
            check_deadline=lambda: None,
        )


def test_metadata_private_and_loopback_addresses_are_rejected() -> None:
    for address in ("169.254.169.254", "127.0.0.1", "::1", "fe80::1", "10.0.0.1"):
        with pytest.raises(bundler.NetworkPolicyError):
            bundler._public_ip(address)


def test_single_resource_and_total_byte_limits_abort_entire_bundle() -> None:
    url = "https://cdnjs.cloudflare.com/a.js"
    resource_client = bundler.MockResponseClient({url: response(b"12345")})
    resource_result = bundler.bundle_html(
        html_for(url),
        client=resource_client,
        limits=bundler.Limits(max_resource_bytes=4, max_total_bytes=10, max_requests=10),
    )
    assert not resource_result.successful
    assert "limit_exceeded" in offline_report(resource_result)
    assert offline_report(resource_result)["unresolved"][0]["url"] == url

    first = "https://cdnjs.cloudflare.com/a.js"
    second = "https://cdnjs.cloudflare.com/b.js"
    total_client = bundler.MockResponseClient(
        {first: response(b"123"), second: response(b"456")}
    )
    total_result = bundler.bundle_html(
        f'<script src="{first}"></script><script src="{second}"></script>',
        client=total_client,
        limits=bundler.Limits(max_resource_bytes=4, max_total_bytes=5, max_requests=10),
    )
    assert not total_result.successful
    assert "byte budget" in offline_report(total_result)["limit_exceeded"]
    assert offline_report(total_result)["unresolved"][0]["url"] == second


def test_request_count_limit_includes_redirect_hops() -> None:
    origin = "https://cdnjs.cloudflare.com/a.js"
    redirect = "https://cdn.jsdelivr.net/b.js"
    client = bundler.MockResponseClient(
        {origin: response(b"", status=302, headers={"Location": redirect}), redirect: response(b"ok")}
    )
    result = bundler.bundle_html(
        html_for(origin),
        client=client,
        limits=bundler.Limits(max_requests=1),
    )
    assert not result.successful
    assert len(client.requests) == 1
    assert offline_report(result)["requests"] == 1
    assert "request limit" in offline_report(result)["limit_exceeded"]


def test_overall_time_limit_stops_even_when_transport_returns() -> None:
    class Clock:
        value = 0.0

        def __call__(self):
            return self.value

    clock = Clock()

    class SlowMock(bundler.MockResponseClient):
        def request_once(self, *args, **kwargs):
            result = super().request_once(*args, **kwargs)
            clock.value = 61.0
            return result

    url = "https://cdnjs.cloudflare.com/a.js"
    client = SlowMock({url: response(b"ok")})
    result = bundler.bundle_html(html_for(url), client=client, clock=clock)
    assert not result.successful
    assert "time limit" in offline_report(result)["limit_exceeded"]
    assert result.assets == {}


def test_legacy_esm_classic_scripts_remain_unresolved_without_requests() -> None:
    html = """
    <script src="https://esm.sh/react@18"></script>
    <script src="https://cdn.jsdelivr.net/npm/pkg/+esm"></script>
    <script src="https://cdn.jsdelivr.net/npm/pkg/module.js?module"></script>
    <script src="https://skypack.dev/pkg"></script>
    <script type="importmap">{"imports":{"react":"https://esm.sh/react"}}</script>
    """
    client = bundler.MockResponseClient({})
    result = bundler.bundle_html(html, client=client)
    assert not result.successful
    assert client.requests == []
    assert len(offline_report(result)["unresolved"]) == 4
    assert not any(item["url"] == "inline:importmap" for item in offline_report(result)["unresolved"])
    assert "type=\"importmap\"" not in result.html
    assert result.html



def test_google_fonts_preconnect_and_dns_prefetch_are_removed_but_css_is_bundled() -> None:
    css_url = "https://fonts.googleapis.com/css2?family=Inter"
    html = (
        '<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="DNS-PREFETCH" href="//fonts.gstatic.com">'
        '<link rel="preconnect" href="https://cdnjs.cloudflare.com">'
        f'<link rel="stylesheet" href="{css_url}">'
    )
    client = bundler.MockResponseClient(
        {css_url: response(b".font{font-family:Inter}", headers={"Content-Type": "text/css"})}
    )

    result = bundler.bundle_html(html, client=client)

    assert result.successful
    assert [url for url, _ in client.requests] == [css_url]
    assert '<link rel="preconnect" href="https://fonts.googleapis.com">' not in result.html
    assert '<link rel="DNS-PREFETCH" href="//fonts.gstatic.com">' not in result.html
    assert '<link rel="preconnect" href="https://cdnjs.cloudflare.com">' in result.html
    assert "rel=\"stylesheet\"" in result.html
    assert css_url not in result.html


def test_google_fonts_css_api_and_woff2_are_rewritten_with_chrome_user_agent() -> None:
    css_url = "https://fonts.googleapis.com/css2?family=Inter:wght@400&display=swap"
    font_url = "https://fonts.gstatic.com/s/inter/v18/font.woff2"
    css = f"@font-face{{font-family:Inter;src:url({font_url}) format('woff2')}}".encode()
    font = b"\x00wOF2-font-data"
    client = bundler.MockResponseClient(
        {
            css_url: response(css, headers={"Content-Type": "text/css"}),
            font_url: response(font, headers={"Content-Type": "font/woff2"}),
        }
    )
    result = bundler.bundle_html(f'<link rel="stylesheet" href="{css_url}">', client=client)
    assert result.successful
    assert [url for url, _ in client.requests] == [css_url, font_url]
    assert all(headers["User-Agent"] == bundler.CHROME_USER_AGENT for _, headers in client.requests)
    assert all("Chrome/131.0.0.0" in headers["User-Agent"] for _, headers in client.requests)
    assert css_url not in result.html and font_url not in str(result.assets)
    report = offline_report(result)
    assert report["font_failure_policy"] == "strict"
    assert report["base_requests"] == 0 and report["base_bytes"] == 0
    assert report["font_requests"] == 2 and report["font_bytes"] == len(css) + len(font)
    assert "woff2" in next(data.decode() for data in result.assets.values() if b"@font-face" in data)


def test_google_fonts_inline_import_is_resolved_and_keeps_media_condition() -> None:
    parent = "https://cdnjs.cloudflare.com/css/app.css"
    css_url = "https://fonts.googleapis.com/css2?family=Inter"
    font_url = "https://fonts.gstatic.com/s/inter/regular.woff2"
    parent_body = f"@import url('{css_url}') screen and (min-width: 1px);".encode()
    imported_body = f"@font-face{{font-family:Inter;src:url({font_url}) format('woff2')}}".encode()
    client = bundler.MockResponseClient(
        {
            parent: response(parent_body, headers={"Content-Type": "text/css"}),
            css_url: response(imported_body, headers={"Content-Type": "text/css"}),
            font_url: response(b"font"),
        }
    )
    result = bundler.bundle_html(f'<link rel="stylesheet" href="{parent}">', client=client)
    assert result.successful
    assert [url for url, _ in client.requests] == [parent, css_url, font_url]
    rewritten = next(data.decode() for data in result.assets.values() if b"@import" not in data)
    assert "@media screen and (min-width: 1px)" in rewritten
    assert "@font-face" in rewritten
    assert css_url not in rewritten and font_url not in rewritten


def test_google_fonts_shards_use_separate_request_and_byte_budgets() -> None:
    css_url = "https://fonts.googleapis.com/css2?family=Noto+Sans+KR"
    shard_urls = [f"https://fonts.gstatic.com/s/notosanskr/v1/part-{index}.woff2" for index in range(120)]
    css = "".join(
        f"@font-face{{font-family:Noto Sans KR;src:url({url}) format('woff2')}}"
        for url in shard_urls
    ).encode()
    js_urls = [f"https://cdnjs.cloudflare.com/js/{index}.js" for index in range(150)]
    responses = {css_url: response(css, headers={"Content-Type": "text/css"})}
    responses.update({url: response(b"x") for url in shard_urls})
    responses.update({url: response(b"j") for url in js_urls})
    client = bundler.MockResponseClient(responses)
    html = f'<link rel="stylesheet" href="{css_url}">' + "".join(
        f'<script src="{url}"></script>' for url in js_urls
    )
    limits = bundler.Limits(
        max_resource_bytes=16, max_total_bytes=150, max_requests=150,
        max_font_resource_bytes=1024 * 1024, max_font_total_bytes=1024 * 1024,
        max_font_requests=512,
    )
    result = bundler.bundle_html(html, client=client, limits=limits)
    assert result.successful
    report = offline_report(result)
    assert report["base_requests"] == 150 and report["base_bytes"] == 150
    assert report["font_requests"] == 121
    assert report["font_bytes"] == len(css) + 120
    assert len(client.requests) == 271


def test_font_budget_failure_policy_is_explicit_and_warning_fallback_is_reported() -> None:
    css_url = "https://fonts.googleapis.com/css2?family=Inter"
    font_url = "https://fonts.gstatic.com/s/inter/regular.woff2"
    css = f"@font-face{{font-family:Inter;src:url({font_url}) format('woff2')}}".encode()
    responses = {
        css_url: response(css, headers={"Content-Type": "text/css"}),
        font_url: response(b"font"),
    }
    limits = bundler.Limits(max_font_requests=1)
    strict = bundler.bundle_html(
        f'<link rel="stylesheet" href="{css_url}">',
        client=bundler.MockResponseClient(responses), limits=limits,
    )
    assert not strict.successful
    assert "Google Fonts request limit" in offline_report(strict)["limit_exceeded"]
    assert offline_report(strict)["font_failure_policy"] == "strict"

    warning_client = bundler.MockResponseClient(responses)
    warning = bundler.bundle_html(
        f'<link rel="stylesheet" href="{css_url}">',
        client=warning_client, limits=limits, font_failure_policy="warn-fallback",
    )
    assert warning.successful
    report = offline_report(warning)
    assert report["font_failure_policy"] == "warn-fallback"
    assert report["unresolved"] == []
    assert any(item["code"] == "GOOGLE_FONTS_FALLBACK" for item in report["warnings"])
    assert "data:font/woff2;base64," in next(data.decode() for data in warning.assets.values() if b"@font-face" in data)


def test_font_warning_fallback_never_suppresses_unsafe_redirect() -> None:
    css_url = "https://fonts.googleapis.com/css2?family=Inter"
    unsafe = "https://127.0.0.1/private.woff2"
    client = bundler.MockResponseClient(
        {css_url: response(b"", status=302, headers={"Location": unsafe})}
    )
    result = bundler.bundle_html(
        f'<link rel="stylesheet" href="{css_url}">',
        client=client, font_failure_policy="warn-fallback",
    )
    assert not result.successful
    assert [url for url, _ in client.requests] == [css_url]
    assert offline_report(result)["warnings"] == []
    assert "host is not allowlisted" in offline_report(result)["unresolved"][0]["reason"]

def test_unresolved_bundle_cannot_be_written_as_a_partial_success(tmp_path: Path) -> None:
    url = "https://cdn.tailwindcss.com/"
    result = bundler.bundle_html(html_for(url), client=bundler.MockResponseClient({}))
    assert not result.successful
    destination = tmp_path / "partial"
    with pytest.raises(bundler.BundleFailure, match="partial or unresolved"):
        bundler.write_result(result, destination)
    assert not destination.exists()


def test_default_report_is_disabled_without_network_or_html_rewrite(monkeypatch) -> None:
    original = html_for("https://cdnjs.cloudflare.com/app.js")
    called = False

    def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("disabled mode must not bundle or connect")

    monkeypatch.setattr(bundler, "bundle_html", forbidden)
    report = bundler.disabled_report()
    assert report["enabled"] is False
    assert report["downloads"] == []
    assert report["unresolved"] == []
    assert report["requests"] == 0
    assert original == html_for("https://cdnjs.cloudflare.com/app.js")
    assert called is False


def test_external_css_paths_are_relative_to_css_but_html_styles_use_html_asset_paths() -> None:
    stylesheet = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/css/main.css"
    css_image = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/css/images/bg.svg"
    inline_image = "https://cdnjs.cloudflare.com/assets/inline.svg"
    css_body = b".hero{background:url(images/bg.svg)}"
    client = bundler.MockResponseClient(
        {
            stylesheet: response(css_body, headers={"Content-Type": "text/css"}),
            css_image: response(b"<svg id='css'></svg>"),
            inline_image: response(b"<svg id='html'></svg>"),
        }
    )
    html = (
        f'<link rel="stylesheet" href="{stylesheet}">'
        f'<style>.inline{{background:url("{inline_image}")}}</style>'
        f'<div style="background:url({inline_image})"></div>'
    )
    result = bundler.bundle_html(html, client=client)
    assert result.successful
    css_path = next(path for path in result.assets if path.endswith("main.css"))
    rewritten_css = result.assets[css_path].decode()
    css_image_path = next(path for path in result.assets if path.endswith("bg.svg"))
    assert f'url("{Path(css_image_path).name}")' in rewritten_css
    assert "c2a-offline-assets/c2a-offline-assets/" not in rewritten_css
    assert "c2a-offline-assets/" in result.html
    assert "c2a-offline-assets/c2a-offline-assets/" not in result.html
    assert len(result.assets) == 3


def test_external_media_are_warnings_not_unresolved_failures() -> None:
    html = (
        '<img src="https://images.example.test/image.png">'
        '<iframe src="https://video.example.test/embed/1"></iframe>'
        '<video poster="https://images.example.test/poster.jpg">'
        '<source src="https://media.example.test/movie.mp4">'
        '<audio src="https://media.example.test/audio.mp3"></audio>'
    )
    result = bundler.bundle_html(html, client=bundler.MockResponseClient({}))
    report = offline_report(result)
    assert result.successful
    assert report["unresolved"] == []
    assert len(report["warnings"]) == 5
    assert all("may not work offline" in item["detail"] for item in report["warnings"])
