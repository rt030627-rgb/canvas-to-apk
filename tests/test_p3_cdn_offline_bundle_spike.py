from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SPIKE_PATH = Path(__file__).resolve().parents[1] / "spikes" / "p3-cdn-offline-bundle" / "bundler.py"
SPEC = importlib.util.spec_from_file_location("c2a_p3_spike_bundler", SPIKE_PATH)
assert SPEC is not None and SPEC.loader is not None
spike = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = spike
SPEC.loader.exec_module(spike)


def test_spike_external_css_url_is_relative_to_css_asset_directory() -> None:
    stylesheet = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/css/main.css"
    image = "https://cdn.jsdelivr.net/npm/demo@1.0.0/dist/css/images/bg.svg"
    css_body = b".hero{background:url(images/bg.svg)}"
    client = spike.MockResponseClient(
        {
            stylesheet: spike.ClientResponse(200, {"Content-Type": "text/css"}, css_body),
            image: spike.ClientResponse(200, {"Content-Type": "image/svg+xml"}, b"<svg/>"),
        }
    )

    html = (
        f'<link rel="stylesheet" href="{stylesheet}">'
        f'<style>.inline{{background:url("{image}")}}</style>'
        f'<div style="background:url({image})"></div>'
    )
    result = spike.bundle_html(html, client=client)

    assert result.successful
    css_path = next(path for path in result.assets if path.endswith("main.css"))
    image_path = next(path for path in result.assets if path.endswith("bg.svg"))
    rewritten_css = result.assets[css_path].decode()
    assert f'url("{Path(image_path).name}")' in rewritten_css
    assert "c2a-offline-assets/" not in rewritten_css
    html_asset_reference = f'url("assets/{Path(image_path).name}")'
    assert result.html.count(html_asset_reference) == 1
    assert f'url(&#34;assets/{Path(image_path).name}&#34;)' in result.html
    assert "assets/assets/" not in result.html
    assert len(result.assets) == 2


def test_spike_keeps_crossorigin_when_sri_is_absent() -> None:
    url = "https://cdnjs.cloudflare.com/ajax/libs/demo/1/library.js"
    html = f'<script src="{url}" crossorigin="anonymous"></script>'
    client = spike.MockResponseClient(
        {url: spike.ClientResponse(200, {"Content-Type": "text/javascript"}, b"window.ok=true;")}
    )

    result = spike.bundle_html(html, client=client)

    assert result.successful
    assert 'crossorigin="anonymous"' in result.html
    offline = result.report["offline"]
    assert offline["downloads"][0]["removed_attributes"] == []
